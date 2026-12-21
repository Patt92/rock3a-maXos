/* Mali-G52 milestone M9 image generator (host tool): WindowServer's own shaders on the GPU.
 *
 * SkyLight's SimpleVertex and SimpleTextureFragment (AIR from build/mfcpu/air/skylight) go through air2nir,
 * the IO lowering of mfcpu_prepare (attribute n at base n), mfmali_lower_buffers and Mesa's Bifrost compiler,
 * and draw the scene of tests/mfcpu/mfcpu_render_test.c: an indexed quad (4 vertices, 6 u16 indices) from a
 * vertex buffer (float2 position, float2 texture coordinate, stride 16), a float4x4 transform in buffer 1, a
 * 2x1 BGRA8 texture (red, green) sampled nearest, cleared blue, 64x48 BGRA8 target. The expected image is what
 * the CPU back end (mfcpu, through mfrp_* as the plug-in calls it) renders for the same pipeline and draw on
 * the host. Over mali_m8_texture.c: vertex attributes (ATTRIBUTE + ATTRIBUTE_BUFFER over the vertex buffer, as
 * panfrost_emit_vertex_data), an index buffer, uniforms through the push address table, and Metal's viewport
 * (y down: scale (W/2, -H/2, 1), offset (W/2, H/2, 0)). Image format: mali_image.h. */
#define PAN_ARCH 7
#include "genxml/gen_macros.h"

#include "air2nir.h"
#include "compiler/glsl_types.h"
#include "compiler/nir/nir_builder.h"
#include "compiler/pan_compiler.h"
#include "lib/pan_encoder.h"
#include "lib/pan_format.h"
#include "lib/pan_shader.h"
#include "lib/pan_util.h"
#include "lib/wrap.h"
#include "mali_image.h"
#include "mfcpu_mem.h"
#include "mfcs.h"
#include "mfmali_frag.h"
#include "mfmali_nir.h"
#include "util/format/u_format.h"
#include "util/u_dynarray.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

enum {
    kPage = 4096,
    kArch = 7,
    kW = 64,
    kH = 48,
    kStride = kW * 4,
    kVertices = 4,
    kIndices = 6,
    kOffVertexJob = 0x000, /* 192 */
    kOffTilerJob = 0x100,  /* 256 */
    kOffFragJob = 0x200,   /* 64 */
    kOffFbd = 0x240,       /* 192 */
    kOffVsRsd = 0x300,     /* 64 */
    kOffFsRsd = 0x340,     /* 64 + blend 16 */
    kOffTls = 0x3c0,       /* 32 */
    kOffViewport = 0x400,  /* 32 */
    kOffVsVaryings = 0x440, /* 2 ATTRIBUTE */
    kOffFsVaryings = 0x460, /* 1 ATTRIBUTE */
    kOffVaryBufs = 0x480,   /* 3 ATTRIBUTE_BUFFER */
    kOffTilerHeap = 0x4c0,  /* 32 */
    kOffTilerCtx = 0x500,   /* 192 */
    kOffTexture = 0x5c0,    /* 32 */
    kOffSurface = 0x5e0,    /* 16 */
    kOffSampler = 0x600,    /* 32 */
    kOffAttribs = 0x620,    /* 2 ATTRIBUTE */
    kOffAttrBufs = 0x640,   /* 2 ATTRIBUTE_BUFFER: vertex buffer, terminator */
    kOffPush = 0x680,       /* 16 buffer addresses */
    kOffMatrix = 0x700,     /* float4x4 */
    kOffIndices = 0x740,    /* 6 x u16 */
    kOffVbuf = 0x780,       /* 4 x 16 bytes, 64-byte aligned */
    kOffPositions = 0x800,  /* 4 x vec4 */
    kOffGeneric = 0x840,    /* 4 x generic varyings */
    kOffTex = 0x900,        /* 2x1 BGRA8, row stride 64 */
    kOffShaders = 1 * kPage,
    kOffSamples = 2 * kPage,
    kOffRt = 3 * kPage,
    kPages = (kOffRt + kH * kStride) / kPage, /* the tiler heap follows as zero pages */
};
static const uint64_t kGpuVa = 0x01000000ull;
static const uint64_t kGpuId = 0x74021000ull;
static const uint32_t kHeapBytes = 2u << 20;
static const unsigned kHierarchyMask = 0x82; /* TILER_FEATURES 0x209: 2 levels */

/* The scene of mfcpu_render_test.c's textured(). */
static const float kVerts[16] = {-0.5f, 0.5f, 0, 0, 0.5f, 0.5f, 1, 0, 0.5f, -0.5f, 1, 1, -0.5f, -0.5f, 0, 1};
static const float kMatrix[16] = {1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1};
static const uint16_t kIdx[kIndices] = {0, 1, 2, 0, 2, 3};
static const uint8_t kTexels[8] = {0, 0, 255, 255, 0, 255, 0, 255}; /* BGRA: red, green */

static void *slurp(const char *dir, const char *name, size_t *size) {
    char path[1024];
    snprintf(path, sizeof(path), "%s/%s.bc", dir, name);
    FILE *f = fopen(path, "rb");
    if (!f) return NULL;
    fseek(f, 0, SEEK_END);
    *size = (size_t)ftell(f);
    fseek(f, 0, SEEK_SET);
    void *p = malloc(*size);
    if (p && fread(p, 1, *size, f) != *size) p = NULL;
    fclose(f);
    return p;
}

/* CPU reference through mfrp, exactly as mfcpu_render_test.c's textured() draws it. */
static int cpu_reference(const char *dir, uint8_t *img) {
    char err[256] = "";
    size_t vs_size = 0, fs_size = 0;
    void *vs = slurp(dir, "SimpleVertex", &vs_size), *fs = slurp(dir, "SimpleTextureFragment", &fs_size);
    if (!vs || !fs) return 0;
    struct mfrp_pipeline_desc d;
    memset(&d, 0, sizeof(d));
    d.vs_bitcode = vs;
    d.vs_size = vs_size;
    d.vs_name = "SimpleVertex";
    d.fs_bitcode = fs;
    d.fs_size = fs_size;
    d.fs_name = "SimpleTextureFragment";
    d.rasterization_enabled = 1;
    d.has_vertex_desc = 1;
    d.attr[0] = (struct mfrp_vertex_attr){.format = 29, .buffer = 0, .offset = 0}; /* float2 */
    d.attr[1] = (struct mfrp_vertex_attr){.format = 29, .buffer = 0, .offset = 8};
    d.layout[0] = (struct mfrp_vertex_layout){.stride = 16, .step_function = 1, .step_rate = 1};
    d.color[0] = (struct mfrp_color_desc){.pixel_format = 80, .write_mask = 15};
    struct mfrp_pipeline *pl = mfrp_pipeline_create(&d, err, sizeof(err));
    if (!pl) {
        fprintf(stderr, "M9: CPU pipeline: %s\n", err);
        return 0;
    }
    static uint8_t texels[8];
    static float vbuf[16], m[16];
    memcpy(texels, kTexels, sizeof(texels));
    memcpy(vbuf, kVerts, sizeof(vbuf));
    memcpy(m, kMatrix, sizeof(m));
    uint32_t va = 0;
    const uint32_t h_img = mfcpu_mem_register(img, kH * kStride, &va), h_tex = mfcpu_mem_register(texels, 8, &va);
    const uint32_t h_vb = mfcpu_mem_register(vbuf, sizeof(vbuf), &va);
    struct mfrp_pass_desc pd;
    memset(&pd, 0, sizeof(pd));
    pd.width = kW;
    pd.height = kH;
    pd.color[0] = (struct mfrp_attachment){.pixel_format = 80, .handle = h_img, .width = kW, .height = kH,
                                           .pitch = kStride, .load = 2, .store = 1, .clear = {0, 0, 1, 1}};
    struct mfrp_pass *pass = mfrp_pass_begin(&pd, err, sizeof(err));
    static struct mfrp_draw_state st;
    memset(&st, 0, sizeof(st));
    st.pipeline = pl;
    st.vs.buffers[0] = (struct mfcs_buffer){.handle = h_vb, .va = va};
    st.vs.buffers[1].bytes = m;
    st.vs.buffers[1].bytes_len = sizeof(m);
    st.fs.textures[0] = (struct mfcs_texture){.handle = h_tex, .width = 2, .height = 1, .pitch = 8, .pixel_format = 80,
                                              .levels = 1};
    st.fs.samplers[0] = (struct mfcs_sampler){.valid = 1, .normalized = 1};
    const double vp[6] = {0, 0, kW, kH, 0, 1};
    memcpy(st.viewport, vp, sizeof(vp));
    st.depth_compare = 7;
    struct mfrp_draw dr = {.primitive = 3, .vertex_count = kIndices, .instance_count = 1, .indexed = 1};
    dr.index.bytes = kIdx;
    dr.index.bytes_len = sizeof(kIdx);
    uint64_t us;
    const int ok = pass && mfrp_draw(pass, &st, &dr, err, sizeof(err)) && mfrp_pass_end(pass, &us, err, sizeof(err));
    if (!ok) fprintf(stderr, "M9: CPU draw: %s\n", err);
    mfrp_pipeline_destroy(pl);
    mfcpu_mem_unregister(h_vb);
    mfcpu_mem_unregister(h_tex);
    mfcpu_mem_unregister(h_img);
    return ok;
}

static unsigned type_size_vec4(const struct glsl_type *type, bool bindless) {
    (void)bindless;
    return glsl_count_attribute_slots(type, false);
}

/* air2nir -> NIR with IO intrinsics, as mfcpu_prepare: [[attribute(n)]] at base n; varyings and colour outputs
 * get their bases from the varying layout below. */
static nir_shader *from_air(const char *dir, const char *name, struct mf_air_info *air) {
    size_t size = 0;
    void *bc = slurp(dir, name, &size);
    char err[512] = "";
    struct mf_air_varyings varyings;
    memset(&varyings, 0, sizeof(varyings));
    memset(air, 0, sizeof(*air));
    nir_shader *s = bc ? mf_air_to_nir(NULL, bc, size, name, NULL, &varyings, air, err, sizeof(err)) : NULL;
    if (!s) {
        fprintf(stderr, "M9: %s: %s\n", name, err);
        return NULL;
    }
    NIR_PASS(_, s, nir_lower_variable_initializers, nir_var_function_temp | nir_var_shader_out);
    NIR_PASS(_, s, nir_lower_returns);
    NIR_PASS(_, s, nir_lower_global_vars_to_local);
    NIR_PASS(_, s, nir_split_var_copies);
    NIR_PASS(_, s, nir_lower_var_copies);
    NIR_PASS(_, s, nir_lower_vars_to_ssa);
    NIR_PASS(_, s, nir_lower_system_values);
    NIR_PASS(_, s, nir_lower_io_array_vars_to_elements_no_indirects, false);
    NIR_PASS(_, s, nir_remove_dead_variables, nir_var_function_temp, NULL);
    /* Vertex attributes by their Metal index; other inputs and outputs numbered in order (distinct bases, which
     * the varying layout and set_varying_bases then remap). */
    unsigned next_in = 0, next_out = 0;
    nir_foreach_variable_with_modes(var, s, nir_var_shader_in | nir_var_shader_out) {
        const int attr = s->info.stage == MESA_SHADER_VERTEX && var->data.mode == nir_var_shader_in;
        var->data.driver_location = attr ? var->data.location - VERT_ATTRIB_GENERIC0
                                    : var->data.mode == nir_var_shader_in ? next_in++ : next_out++;
    }
    NIR_PASS(_, s, nir_lower_io, nir_var_shader_in | nir_var_shader_out, type_size_vec4,
             s->info.stage == MESA_SHADER_FRAGMENT ? nir_lower_io_use_interpolated_input_intrinsics : 0);
    nir_shader_gather_info(s, nir_shader_get_entrypoint(s));
    /* The renderer state's texture and sampler counts come from these; air2nir reports its bindings in the info
     * masks (a count of 0 with a sampled texture ends the fragment job with an address range fault). */
    if (air->inline_sampler_count) {
        fprintf(stderr, "M9: %s uses constexpr samplers, not handled here\n", name);
        return NULL;
    }
    s->info.num_textures = air->texture_mask ? util_last_bit(air->texture_mask) : 0;
    for (unsigned i = 0; i < 32; ++i) {
        if (air->texture_mask & (1u << i)) BITSET_SET(s->info.textures_used, i);
        if (air->sampler_mask & (1u << i)) BITSET_SET(s->info.samplers_used, i);
    }
    return s;
}

/* Vertex varying stores address the vertex layout by slot index. (Fragment inputs keep their own order: on v7 a
 * fragment shader indexes its own ATTRIBUTE array, built below from its own layout.) */
static int set_varying_bases(nir_shader *s, const struct pan_varying_layout *layout) {
    int ok = 1;
    nir_foreach_function_impl(impl, s) {
        nir_foreach_block(block, impl) {
            nir_foreach_instr(instr, block) {
                if (instr->type != nir_instr_type_intrinsic) continue;
                nir_intrinsic_instr *intr = nir_instr_as_intrinsic(instr);
                if (s->info.stage != MESA_SHADER_VERTEX || intr->intrinsic != nir_intrinsic_store_output) continue;
                const unsigned location = nir_intrinsic_io_semantics(intr).location;
                int found = -1;
                for (unsigned i = 0; i < layout->count; ++i)
                    if (pan_varying_layout_slot_at(layout, i) &&
                        pan_varying_layout_slot_at(layout, i)->location == location)
                        found = (int)i;
                if (found < 0) ok = 0;
                else nir_intrinsic_set_base(intr, (unsigned)found);
            }
        }
    }
    return ok;
}

/* Driver sysvals: Metal's viewport (0, 0, W, H, near 0, far 1), a draw from vertex 0, the mask of noperspective
 * varyings (none). */
static void draw_sysvals(nir_shader *s) {
    nir_foreach_function_impl(impl, s) {
        nir_builder b = nir_builder_create(impl);
        nir_foreach_block(block, impl) {
            nir_foreach_instr_safe(instr, block) {
                if (instr->type != nir_instr_type_intrinsic) continue;
                nir_intrinsic_instr *intr = nir_instr_as_intrinsic(instr);
                nir_def *v;
                b.cursor = nir_before_instr(instr);
                if (intr->intrinsic == nir_intrinsic_load_viewport_scale)
                    v = nir_imm_vec3(&b, kW / 2.0f, -kH / 2.0f, 1.0f);
                else if (intr->intrinsic == nir_intrinsic_load_viewport_offset)
                    v = nir_imm_vec3(&b, kW / 2.0f, kH / 2.0f, 0.0f);
                else if (intr->intrinsic == nir_intrinsic_load_raw_vertex_offset ||
                         intr->intrinsic == nir_intrinsic_load_noperspective_varyings_pan)
                    v = nir_imm_int(&b, 0); /* first vertex 0; no noperspective varyings */
                else
                    continue;
                nir_def_rewrite_uses(&intr->def, v);
                nir_instr_remove(instr);
            }
        }
        nir_progress(true, impl, nir_metadata_control_flow);
    }
}

static int compile(nir_shader *s, struct pan_compile_inputs *in, struct pan_shader_info *info,
                   struct util_dynarray *bin) {
    pan_preprocess_nir(s, kArch);
    pan_postprocess_nir(s, in, info);
    draw_sysvals(s);
    pan_shader_compile(s, in, bin, info);
    return bin->size && !info->tls_size && !info->wls_size;
}

static uint32_t hw_format(enum pipe_format f) {
    return GENX(pan_format_from_pipe_format)(f)->hw;
}

int main(int argc, char **argv) {
    if (argc != 3) {
        fprintf(stderr, "usage: %s SKYLIGHT_AIR_DIR OUT.img\n", argv[0]);
        return 2;
    }
    glsl_type_singleton_init_or_ref();
    mfcs_init(0);
    static uint8_t expected[kH * kStride];
    if (!cpu_reference(argv[1], expected)) return 1;

    struct mf_air_info vair, fair;
    nir_shader *vs = from_air(argv[1], "SimpleVertex", &vair), *fs = from_air(argv[1], "SimpleTextureFragment", &fair);
    if (!vs || !fs) return 1;
    char err[512] = "";
    uint32_t vs_buffers = 0, fs_buffers = 0;
    if (!mfmali_lower_buffers(vs, &vs_buffers, err, sizeof(err)) || !mfmali_lower_buffers(fs, &fs_buffers, err, sizeof(err))) {
        fprintf(stderr, "M9: %s\n", err);
        return 1;
    }
    struct pan_varying_layout layout;
    memset(&layout, 0, sizeof(layout));
    pan_varying_collect_formats(&layout, vs, kArch);
    pan_build_varying_layout_compact(&layout, vs, kArch);
    const struct pan_varying_slot *uv_slot = pan_varying_layout_find_slot(&layout, VARYING_SLOT_VAR0);
    if (layout.count != 2 || !pan_varying_layout_find_slot(&layout, VARYING_SLOT_POS) || !uv_slot ||
        !set_varying_bases(vs, &layout) || vs_buffers != 2u || fs_buffers) {
        fprintf(stderr, "M9: unexpected interface: %u varyings, VS buffers 0x%x, FS buffers 0x%x\n", layout.count,
                vs_buffers, fs_buffers);
        return 1;
    }
    struct pan_compile_inputs vin = {.arch = kArch, .no_idvs = true, .varying_layout = &layout,
                                     .fau.reserved = 2 * MFMALI_MAX_BUFFERS};
    struct pan_compile_inputs fin = {.arch = kArch, .varying_layout = &layout};
    struct pan_shader_info vinfo = {0}, finfo = {0};
    struct util_dynarray vbin = UTIL_DYNARRAY_INIT, fbin = UTIL_DYNARRAY_INIT;
    if (!compile(vs, &vin, &vinfo, &vbin) || !compile(fs, &fin, &finfo, &fbin) ||
        ALIGN_POT(vbin.size, 128) + fbin.size > kPage) {
        fprintf(stderr, "M9: shaders %u/%u bytes or TLS/WLS not supported\n", vbin.size, fbin.size);
        return 1;
    }
    if (finfo.bifrost.blend[0].type != nir_type_float32 && finfo.bifrost.blend[0].type != nir_type_float16) {
        fprintf(stderr, "M9: fragment output type 0x%x\n", finfo.bifrost.blend[0].type);
        return 1;
    }
    const unsigned generic = layout.generic_size_B;

    static uint8_t pool[kPages * kPage];
    const uint64_t vs_va = kGpuVa + kOffShaders, fs_va = vs_va + ALIGN_POT(vbin.size, 128);
    memcpy(pool + kOffShaders, vbin.data, vbin.size);
    memcpy(pool + (fs_va - kGpuVa), fbin.data, fbin.size);
    memset(pool + kOffRt, 0xa5, kH * kStride);
    memcpy(pool + kOffVbuf, kVerts, sizeof(kVerts));
    memcpy(pool + kOffMatrix, kMatrix, sizeof(kMatrix));
    memcpy(pool + kOffIndices, kIdx, sizeof(kIdx));
    memcpy(pool + kOffTex, kTexels, sizeof(kTexels));
    const uint64_t matrix_va = kGpuVa + kOffMatrix;
    memcpy(pool + kOffPush + 8, &matrix_va, 8); /* buffer 1; buffer 0 is the vertex buffer (attributes) */

    const enum pipe_format format = PIPE_FORMAT_B8G8R8A8_UNORM;
    pan_cast_and_pack(pool + kOffVsRsd, RENDERER_STATE, cfg) {
        pan_shader_prepare_rsd(&vinfo, vs_va, &cfg);
    }
    pan_cast_and_pack(pool + kOffFsRsd, RENDERER_STATE, cfg) {
        pan_shader_prepare_rsd(&finfo, fs_va, &cfg);
        cfg.properties.pixel_kill_operation = MALI_PIXEL_KILL_FORCE_EARLY;
        cfg.properties.zs_update_operation = MALI_PIXEL_KILL_FORCE_EARLY;
        cfg.properties.allow_forward_pixel_to_kill = true;
        cfg.properties.allow_forward_pixel_to_be_killed = true;
        cfg.multisample_misc.sample_mask = 0xffff;
        cfg.multisample_misc.depth_function = MALI_FUNC_ALWAYS;
        cfg.stencil_mask_misc.stencil_mask_front = 0xff;
        cfg.stencil_mask_misc.stencil_mask_back = 0xff;
        cfg.stencil_front.compare_function = MALI_FUNC_ALWAYS;
        cfg.stencil_back.compare_function = MALI_FUNC_ALWAYS;
    }
    pan_cast_and_pack(pool + kOffFsRsd + pan_size(RENDERER_STATE), BLEND, cfg) {
        cfg.round_to_fb_precision = true;
        cfg.equation.rgb.a = MALI_BLEND_OPERAND_A_SRC;
        cfg.equation.rgb.b = MALI_BLEND_OPERAND_B_SRC;
        cfg.equation.rgb.c = MALI_BLEND_OPERAND_C_ZERO;
        cfg.equation.alpha.a = MALI_BLEND_OPERAND_A_SRC;
        cfg.equation.alpha.b = MALI_BLEND_OPERAND_B_SRC;
        cfg.equation.alpha.c = MALI_BLEND_OPERAND_C_ZERO;
        cfg.equation.color_mask = 0xf;
        cfg.internal.mode = MALI_BLEND_MODE_OPAQUE;
        cfg.internal.fixed_function.num_comps = 4;
        cfg.internal.fixed_function.conversion.memory_format = GENX(pan_dithered_format_from_pipe_format)(format, false);
        cfg.internal.fixed_function.conversion.register_format =
            finfo.bifrost.blend[0].type == nir_type_float16 ? MALI_REGISTER_FILE_FORMAT_F16
                                                            : MALI_REGISTER_FILE_FORMAT_F32;
        cfg.internal.fixed_function.rt = 0;
    }
    pan_cast_and_pack(pool + kOffTls, LOCAL_STORAGE, cfg) {
        cfg.wls_instances = MALI_LOCAL_STORAGE_NO_WORKGROUP_MEM;
    }
    pan_cast_and_pack(pool + kOffViewport, VIEWPORT, cfg) {
        cfg.scissor_maximum_x = kW - 1;
        cfg.scissor_maximum_y = kH - 1;
    }

    /* Vertex attributes 0 and 1: float2 at offsets 0 and 8 of vertex buffer 0 (stride 16). */
    for (unsigned i = 0; i < 2; ++i)
        pan_cast_and_pack(pool + kOffAttribs + i * pan_size(ATTRIBUTE), ATTRIBUTE, cfg) {
            cfg.buffer_index = 0;
            cfg.format = hw_format(PIPE_FORMAT_R32G32_FLOAT);
            cfg.offset = i * 8;
        }
    pan_cast_and_pack(pool + kOffAttrBufs, ATTRIBUTE_BUFFER, cfg) {
        cfg.pointer = kGpuVa + kOffVbuf;
        cfg.stride = 16;
        cfg.size = 16 * kVertices;
    }
    memset(pool + kOffAttrBufs + pan_size(ATTRIBUTE_BUFFER), 0, pan_size(ATTRIBUTE_BUFFER));

    /* Varyings: buffer 0 general (texture coordinate), buffer 1 position. */
    const uint32_t uv_format = hw_format(pan_varying_format(nir_type_float32, uv_slot->ncomps));
    for (unsigned i = 0; i < 2; ++i) {
        const struct pan_varying_slot *slot = pan_varying_layout_slot_at(&layout, i);
        const int is_pos = slot->location == VARYING_SLOT_POS;
        pan_cast_and_pack(pool + kOffVsVaryings + i * pan_size(ATTRIBUTE), ATTRIBUTE, cfg) {
            cfg.buffer_index = is_pos ? 1 : 0;
            cfg.offset_enable = false;
            cfg.format = is_pos ? (MALI_SNAP_4 << 12) : uv_format;
            cfg.offset = is_pos ? 0 : slot->offset;
        }
    }
    /* Fragment inputs by the fragment layout's order, offsets from the vertex slot of the same location
     * (panfrost_bi_emit_varying_descs). */
    const struct pan_varying_layout *fl = &finfo.varyings.formats;
    if (fl->count != 1 || !pan_varying_layout_slot_at(fl, 0) ||
        pan_varying_layout_slot_at(fl, 0)->location != VARYING_SLOT_VAR0) {
        fprintf(stderr, "M9: fragment inputs %u, expected the texture coordinate\n", fl->count);
        return 1;
    }
    pan_cast_and_pack(pool + kOffFsVaryings, ATTRIBUTE, cfg) {
        cfg.buffer_index = 0;
        cfg.offset_enable = false;
        cfg.format = uv_format;
        cfg.offset = uv_slot->offset;
    }
    pan_cast_and_pack(pool + kOffVaryBufs, ATTRIBUTE_BUFFER, cfg) {
        cfg.pointer = kGpuVa + kOffGeneric;
        cfg.stride = generic;
        cfg.size = generic * kVertices;
    }
    pan_cast_and_pack(pool + kOffVaryBufs + pan_size(ATTRIBUTE_BUFFER), ATTRIBUTE_BUFFER, cfg) {
        cfg.pointer = kGpuVa + kOffPositions;
        cfg.stride = 16;
        cfg.size = 16 * kVertices;
    }
    memset(pool + kOffVaryBufs + 2 * pan_size(ATTRIBUTE_BUFFER), 0, pan_size(ATTRIBUTE_BUFFER));

    const unsigned char identity[4] = {PIPE_SWIZZLE_X, PIPE_SWIZZLE_Y, PIPE_SWIZZLE_Z, PIPE_SWIZZLE_W};
    pan_cast_and_pack(pool + kOffTexture, TEXTURE, cfg) {
        cfg.dimension = MALI_TEXTURE_DIMENSION_2D;
        cfg.format = hw_format(format);
        cfg.width = 2;
        cfg.height = 1;
        cfg.sample_count = 1;
        cfg.swizzle = pan_translate_swizzle_4(identity);
        cfg.texel_ordering = MALI_TEXTURE_LAYOUT_LINEAR;
        cfg.levels = 1;
        cfg.array_size = 1;
        cfg.surfaces = kGpuVa + kOffSurface;
    }
    pan_cast_and_pack(pool + kOffSurface, SURFACE_WITH_STRIDE, cfg) {
        cfg.pointer = kGpuVa + kOffTex;
        cfg.row_stride = 64;
        cfg.surface_stride = 64;
    }
    pan_cast_and_pack(pool + kOffSampler, SAMPLER, cfg) {
        cfg.minify_nearest = true;
        cfg.magnify_nearest = true;
        cfg.normalized_coordinates = true;
    }

    const uint64_t heap_va = kGpuVa + kPages * kPage;
    pan_cast_and_pack(pool + kOffTilerHeap, TILER_HEAP, cfg) {
        cfg.size = kHeapBytes;
        cfg.base = heap_va;
        cfg.bottom = heap_va;
        cfg.top = heap_va + kHeapBytes;
    }
    pan_cast_and_pack(pool + kOffTilerCtx, TILER_CONTEXT, cfg) {
        cfg.hierarchy_mask = kHierarchyMask;
        cfg.fb_width = kW;
        cfg.fb_height = kH;
        cfg.heap = kGpuVa + kOffTilerHeap;
        cfg.sample_pattern = MALI_SAMPLE_PATTERN_SINGLE_SAMPLED;
    }

    /* The vertex shader runs over the index range 0..3; the tiler walks the 6 indices. */
    struct mali_invocation_packed invocation;
    pan_pack_work_groups_compute(&invocation, 1, kVertices, 1, 1, 1, 1, false, false);
    void *vjob = pool + kOffVertexJob;
    memcpy(pan_section_ptr(vjob, COMPUTE_JOB, INVOCATION), &invocation, sizeof(invocation));
    pan_section_pack(vjob, COMPUTE_JOB, PARAMETERS, cfg) {
        cfg.job_task_split = 5;
    }
    pan_section_pack(vjob, COMPUTE_JOB, DRAW, cfg) {
        cfg.state = kGpuVa + kOffVsRsd;
        cfg.attributes = kGpuVa + kOffAttribs;
        cfg.attribute_buffers = kGpuVa + kOffAttrBufs;
        cfg.varyings = kGpuVa + kOffVsVaryings;
        cfg.varying_buffers = kGpuVa + kOffVaryBufs;
        cfg.push_uniforms = kGpuVa + kOffPush;
        cfg.thread_storage = kGpuVa + kOffTls;
    }
    pan_section_pack(vjob, COMPUTE_JOB, HEADER, cfg) {
        cfg.type = MALI_JOB_TYPE_VERTEX;
        cfg.index = 1;
        cfg.next = kGpuVa + kOffTilerJob;
    }
    void *tjob = pool + kOffTilerJob;
    memcpy(pan_section_ptr(tjob, TILER_JOB, INVOCATION), &invocation, sizeof(invocation));
    pan_section_pack(tjob, TILER_JOB, PRIMITIVE, cfg) {
        cfg.draw_mode = MALI_DRAW_MODE_TRIANGLES;
        cfg.first_provoking_vertex = false;
        cfg.index_type = MALI_INDEX_TYPE_UINT16;
        cfg.index_count = kIndices;
        cfg.indices = kGpuVa + kOffIndices;
        cfg.job_task_split = 6;
    }
    pan_section_pack(tjob, TILER_JOB, PRIMITIVE_SIZE, cfg) {
        cfg.fixed_sized = 1.0f;
    }
    pan_section_pack(tjob, TILER_JOB, TILER, cfg) {
        cfg.address = kGpuVa + kOffTilerCtx;
    }
    pan_section_pack(tjob, TILER_JOB, PADDING, cfg);
    pan_section_pack(tjob, TILER_JOB, DRAW, cfg) {
        cfg.four_components_per_vertex = true;
        cfg.draw_descriptor_is_64b = true;
        cfg.position = kGpuVa + kOffPositions;
        cfg.state = kGpuVa + kOffFsRsd;
        cfg.viewport = kGpuVa + kOffViewport;
        cfg.varyings = kGpuVa + kOffFsVaryings;
        cfg.varying_buffers = kGpuVa + kOffVaryBufs;
        cfg.textures = kGpuVa + kOffTexture;
        cfg.samplers = kGpuVa + kOffSampler;
        cfg.thread_storage = kGpuVa + kOffTls;
    }
    pan_section_pack(tjob, TILER_JOB, HEADER, cfg) {
        cfg.type = MALI_JOB_TYPE_TILER;
        cfg.index = 2;
        cfg.dependency_1 = 1;
    }

    mfmali_emit_sample_table(pool + kOffSamples);
    const struct mfmali_pass pass = {
        .fbd_va = kGpuVa + kOffFbd,
        .sample_table_va = kGpuVa + kOffSamples,
        .tiler_va = kGpuVa + kOffTilerCtx,
        .rt = {.base_va = kGpuVa + kOffRt, .row_stride = kStride, .width = kW, .height = kH, .pipe_format = format,
               .clear = {0xffff0000u, 0, 0, 0} /* R 0 G 0 B 1 A 1 */, .clear_enable = 1},
        .job_index = 1,
    };
    if (!mfmali_emit_pass(pool + kOffFbd, pool + kOffFragJob, &pass, err, sizeof(err))) {
        fprintf(stderr, "M9: %s\n", err);
        return 1;
    }

    pan_disassemble(stderr, vbin.data, vbin.size, kGpuId, false);
    pan_disassemble(stderr, fbin.data, fbin.size, kGpuId, false);
    struct pandecode_context *dec = pandecode_create_context(true);
    pandecode_inject_mmap(dec, kGpuVa, pool, sizeof(pool), "m9");
    pandecode_jc(dec, kGpuVa + kOffVertexJob, kGpuId);
    pandecode_jc(dec, kGpuVa + kOffFragJob, kGpuId);
    pandecode_destroy_context(dec);

    struct mali_image h = {.base_va = kGpuVa, .pages = kPages, .zero_pages = kHeapBytes / kPage,
                           .head_offset = kOffVertexJob, .head2_offset = kOffFragJob, .out_offset = kOffRt,
                           .out_bytes = sizeof(expected)};
    memcpy(h.magic, MALI_IMAGE_MAGIC, sizeof(h.magic));
    const uint32_t d = 64, t = 128; /* Draw sections */
    const uint32_t relocs[] = {
        kOffVertexJob + 24, kOffVertexJob + d + 12 * 4, kOffVertexJob + d + 14 * 4, kOffVertexJob + d + 16 * 4,
        kOffVertexJob + d + 18 * 4, kOffVertexJob + d + 20 * 4, kOffVertexJob + d + 22 * 4, kOffVertexJob + d + 28 * 4,
        kOffTilerJob + 40 + 16 /* primitive indices */, kOffTilerJob + 72, kOffTilerJob + t + 4 * 4,
        kOffTilerJob + t + 8 * 4, kOffTilerJob + t + 10 * 4, kOffTilerJob + t + 14 * 4, kOffTilerJob + t + 20 * 4,
        kOffTilerJob + t + 22 * 4, kOffTilerJob + t + 24 * 4, kOffTilerJob + t + 28 * 4,
        kOffFragJob + MFMALI_FRAG_JOB_FBD_FIELD, kOffFbd + MFMALI_FBD_SAMPLES_FIELD, kOffFbd + 56,
        kOffFbd + MFMALI_FBD_RT_BASE_FIELD, kOffVsRsd, kOffFsRsd, kOffVaryBufs, kOffVaryBufs + 16, kOffAttrBufs,
        kOffTilerHeap + 8, kOffTilerHeap + 16, kOffTilerHeap + 24, kOffTilerCtx + 24, kOffTexture + 16, kOffSurface,
        kOffPush + 8};
    _Static_assert(sizeof(relocs) / sizeof(relocs[0]) <= MALI_IMAGE_MAX_RELOCS, "relocations");
    h.relocs = sizeof(relocs) / sizeof(relocs[0]);
    memcpy(h.reloc, relocs, sizeof(relocs));
    unsigned blue = 0, red = 0, green = 0;
    for (unsigned i = 0; i < sizeof(expected); i += 4) {
        blue += expected[i] == 0xff && expected[i + 1] == 0 && expected[i + 2] == 0;
        red += expected[i] == 0 && expected[i + 1] == 0 && expected[i + 2] == 0xff;
        green += expected[i] == 0 && expected[i + 1] == 0xff && expected[i + 2] == 0;
    }
    if (!mali_image_relocs_complete(pool, kGpuVa, sizeof(pool) + kHeapBytes, kOffShaders, &h) ||
        !mali_image_write(argv[2], &h, pool, expected))
        return 1;
    printf("M9: %s, VS %u bytes, FS %u bytes, CPU reference %u blue %u red %u green pixels\n", argv[2], vbin.size,
           fbin.size, blue, red, green);
    return 0;
}
