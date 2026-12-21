/* Mali-G52 milestone M8 image generator (host tool): a textured, blended quad, the kind of draw WindowServer
 * issues for window contents (SkyLight's SimpleTextureFragment: sample one texture, premultiplied source-over).
 *
 * Builds on mali_m7_draw.c (vertex, tiler and fragment jobs, tiler context/heap, sysval constants) and adds:
 * - a generic varying (texture coordinate) from the vertex to the fragment shader: VS and FS ATTRIBUTE
 *   descriptors over one general varying buffer, as panfrost_bi_emit_varying_descs / _descriptor;
 * - one linear BGRA8 texture (TEXTURE + SURFACE_WITH_STRIDE, as pan_texture.c) and a nearest sampler;
 * - fixed-function premultiplied source-over blending (pan_blend.c to_mali_function: A = src, B = dest,
 *   C = 1 - src alpha), which loads the destination.
 * A full-target quad maps the 64x64 texture 1:1 onto the 64x64 target. Texels are either opaque (alpha 1) or
 * fully transparent (all 0) in an 8x8 checker, so the expected image is exact: opaque texels replace the clear
 * colour, transparent ones keep it. Image format: mali_image.h. */
#define PAN_ARCH 7
#include "genxml/gen_macros.h"

#include "compiler/glsl_types.h"
#include "compiler/nir/nir_builder.h"
#include "compiler/pan_compiler.h"
#include "lib/pan_encoder.h"
#include "lib/pan_format.h"
#include "lib/pan_shader.h"
#include "lib/pan_util.h"
#include "lib/wrap.h"
#include "mali_image.h"
#include "mfmali_frag.h"
#include "util/format/u_format.h"
#include "util/u_dynarray.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

enum {
    kPage = 4096,
    kArch = 7,
    kSize = 64,
    kStride = kSize * 4,
    kVertices = 6,
    /* page 0: descriptors */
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
    kOffVaryBufs = 0x480,   /* 3 ATTRIBUTE_BUFFER: general, position, terminator */
    kOffTilerHeap = 0x4c0,  /* 32 */
    kOffTilerCtx = 0x500,   /* 192, written by the tiler */
    kOffTexture = 0x5c0,    /* 32 */
    kOffSurface = 0x5e0,    /* 16 */
    kOffSampler = 0x600,    /* 32 */
    kOffPositions = 0x640,  /* 6 x vec4 */
    kOffGeneric = 0x6c0,    /* 6 x generic varyings */
    kOffShaders = 1 * kPage,
    kOffSamples = 2 * kPage,
    kOffRt = 3 * kPage,
    kOffTex = kOffRt + kSize * kStride,
    kPages = (kOffTex + kSize * kStride) / kPage, /* the tiler heap follows as zero pages */
};
static const uint64_t kGpuVa = 0x01000000ull;
static const uint64_t kGpuId = 0x74021000ull;
static const uint32_t kHeapBytes = 2u << 20;
static const unsigned kHierarchyMask = 0x82; /* TILER_FEATURES 0x209: 2 levels (see mali_m7_draw.c) */

/* Driver sysvals the compiler leaves: the 64x64 viewport and a draw starting at vertex 0. */
static void draw_sysvals(nir_shader *s) {
    nir_foreach_function_impl(impl, s) {
        nir_builder b = nir_builder_create(impl);
        nir_foreach_block(block, impl) {
            nir_foreach_instr_safe(instr, block) {
                if (instr->type != nir_instr_type_intrinsic) continue;
                nir_intrinsic_instr *intr = nir_instr_as_intrinsic(instr);
                nir_def *v;
                b.cursor = nir_before_instr(instr);
                if (intr->intrinsic == nir_intrinsic_load_viewport_scale ||
                    intr->intrinsic == nir_intrinsic_load_viewport_offset)
                    v = nir_imm_vec3(&b, kSize / 2.0f, kSize / 2.0f, 0.5f);
                else if (intr->intrinsic == nir_intrinsic_load_raw_vertex_offset)
                    v = nir_imm_int(&b, 0);
                else
                    continue;
                nir_def_rewrite_uses(&intr->def, v);
                nir_instr_remove(instr);
            }
        }
        nir_progress(true, impl, nir_metadata_control_flow);
    }
}

/* store_output/load_*_input bases must be the layout's slot indices (pan_nir_lower_vs_outputs and the FS
 * input lowering index the layout by base). */
static int set_io_bases(nir_shader *s, const struct pan_varying_layout *layout) {
    int ok = 1;
    nir_foreach_function_impl(impl, s) {
        nir_foreach_block(block, impl) {
            nir_foreach_instr(instr, block) {
                if (instr->type != nir_instr_type_intrinsic) continue;
                nir_intrinsic_instr *intr = nir_instr_as_intrinsic(instr);
                if (intr->intrinsic != nir_intrinsic_store_output &&
                    intr->intrinsic != nir_intrinsic_load_interpolated_input)
                    continue;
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

static nir_shader *vertex_shader(void) {
    const nir_shader_compiler_options *o = pan_get_nir_shader_compiler_options(kArch, MESA_SHADER_VERTEX, false);
    nir_builder b = nir_builder_init_simple_shader(MESA_SHADER_VERTEX, o, "malum_m8_vs");
    /* Full-target quad: (-1,-1) (1,-1) (-1,1) and (1,-1) (1,1) (-1,1); uv = (xy + 1) / 2. */
    static const float xy[kVertices][2] = {{-1, -1}, {1, -1}, {-1, 1}, {1, -1}, {1, 1}, {-1, 1}};
    nir_def *id = nir_load_vertex_id(&b);
    nir_def *x = nir_imm_float(&b, xy[0][0]), *y = nir_imm_float(&b, xy[0][1]);
    for (unsigned i = 1; i < kVertices; ++i) {
        nir_def *is = nir_ieq_imm(&b, id, i);
        x = nir_bcsel(&b, is, nir_imm_float(&b, xy[i][0]), x);
        y = nir_bcsel(&b, is, nir_imm_float(&b, xy[i][1]), y);
    }
    nir_def *pos = nir_vec4(&b, x, y, nir_imm_float(&b, 0.0f), nir_imm_float(&b, 1.0f));
    nir_def *uv = nir_fmul_imm(&b, nir_fadd_imm(&b, nir_vec2(&b, x, y), 1.0f), 0.5f);
    nir_store_output(&b, pos, nir_imm_int(&b, 0), .base = 0, .write_mask = 0xf, .src_type = nir_type_float32,
                     .io_semantics.location = VARYING_SLOT_POS, .io_semantics.num_slots = 1);
    nir_store_output(&b, uv, nir_imm_int(&b, 0), .base = 1, .write_mask = 0x3, .src_type = nir_type_float32,
                     .io_semantics.location = VARYING_SLOT_VAR0, .io_semantics.num_slots = 1);
    b.shader->info.outputs_written |= VARYING_BIT_POS | VARYING_BIT_VAR(0);
    return b.shader;
}

static nir_shader *fragment_shader(void) {
    const nir_shader_compiler_options *o = pan_get_nir_shader_compiler_options(kArch, MESA_SHADER_FRAGMENT, false);
    nir_builder b = nir_builder_init_simple_shader(MESA_SHADER_FRAGMENT, o, "malum_m8_fs");
    nir_def *bary = nir_load_barycentric_pixel(&b, 32, .interp_mode = INTERP_MODE_SMOOTH);
    nir_def *uv = nir_load_interpolated_input(&b, 2, 32, bary, nir_imm_int(&b, 0), .base = 0, .component = 0,
                                              .dest_type = nir_type_float32,
                                              .io_semantics.location = VARYING_SLOT_VAR0,
                                              .io_semantics.num_slots = 1);
    nir_def *c = nir_tex(&b, uv, .texture_index = 0, .sampler_index = 0, .dim = GLSL_SAMPLER_DIM_2D,
                         .dest_type = nir_type_float32);
    nir_store_output(&b, c, nir_imm_int(&b, 0), .base = 0, .write_mask = 0xf, .src_type = nir_type_float32,
                     .io_semantics.location = FRAG_RESULT_DATA0, .io_semantics.num_slots = 1);
    b.shader->info.inputs_read |= VARYING_BIT_VAR(0);
    b.shader->info.outputs_written |= BITFIELD64_BIT(FRAG_RESULT_DATA0);
    b.shader->info.num_textures = 1;
    BITSET_SET(b.shader->info.textures_used, 0);
    BITSET_SET(b.shader->info.samplers_used, 0);
    return b.shader;
}

static int compile(nir_shader *s, struct pan_compile_inputs *in, struct pan_shader_info *info,
                   struct util_dynarray *bin) {
    pan_preprocess_nir(s, kArch);
    pan_postprocess_nir(s, in, info);
    draw_sysvals(s);
    pan_shader_compile(s, in, bin, info);
    return bin->size && !info->tls_size && !info->wls_size;
}

static uint32_t varying_format(nir_alu_type type, unsigned ncomps) {
    return GENX(pan_format_from_pipe_format)(pan_varying_format(type, ncomps))->hw;
}

int main(int argc, char **argv) {
    if (argc != 2) {
        fprintf(stderr, "usage: %s OUT.img\n", argv[0]);
        return 2;
    }
    glsl_type_singleton_init_or_ref();
    nir_shader *vs = vertex_shader(), *fs = fragment_shader();
    struct pan_varying_layout layout;
    memset(&layout, 0, sizeof(layout));
    pan_varying_collect_formats(&layout, vs, kArch);
    pan_build_varying_layout_compact(&layout, vs, kArch);
    const struct pan_varying_slot *pos_slot = pan_varying_layout_find_slot(&layout, VARYING_SLOT_POS);
    const struct pan_varying_slot *uv_slot = pan_varying_layout_find_slot(&layout, VARYING_SLOT_VAR0);
    if (layout.count != 2 || !pos_slot || !uv_slot || !set_io_bases(vs, &layout)) {
        fprintf(stderr, "M8: unexpected vertex output layout (%u slots)\n", layout.count);
        return 1;
    }
    struct pan_compile_inputs vin = {.arch = kArch, .no_idvs = true, .varying_layout = &layout};
    struct pan_compile_inputs fin = {.arch = kArch, .varying_layout = &layout};
    struct pan_shader_info vinfo = {0}, finfo = {0};
    struct util_dynarray vbin = UTIL_DYNARRAY_INIT, fbin = UTIL_DYNARRAY_INIT;
    if (!compile(vs, &vin, &vinfo, &vbin) || !compile(fs, &fin, &finfo, &fbin) ||
        ALIGN_POT(vbin.size, 128) + fbin.size > kPage) {
        fprintf(stderr, "M8: shaders %u/%u bytes or TLS/WLS not supported\n", vbin.size, fbin.size);
        return 1;
    }
    if (finfo.bifrost.blend[0].type != nir_type_float32 || finfo.varyings.formats.count != 1 ||
        pan_varying_layout_slot_at(&finfo.varyings.formats, 0)->location != VARYING_SLOT_VAR0) {
        fprintf(stderr, "M8: fragment output type 0x%x or %u inputs\n", finfo.bifrost.blend[0].type,
                finfo.varyings.formats.count);
        return 1;
    }
    const unsigned generic = layout.generic_size_B;
    if (!generic || kOffGeneric + generic * kVertices > kPage || (kOffGeneric & 63)) {
        fprintf(stderr, "M8: generic varying stride %u\n", generic);
        return 1;
    }

    static uint8_t pool[kPages * kPage];
    const uint64_t vs_va = kGpuVa + kOffShaders, fs_va = vs_va + ALIGN_POT(vbin.size, 128);
    memcpy(pool + kOffShaders, vbin.data, vbin.size);
    memcpy(pool + (fs_va - kGpuVa), fbin.data, fbin.size);
    memset(pool + kOffRt, 0xa5, kSize * kStride);
    /* Texture: opaque in an 8x8 checker (B = 4x, G = 4y, R 0x40, A 0xff), else fully transparent. */
    for (unsigned y = 0; y < kSize; ++y)
        for (unsigned x = 0; x < kSize; ++x) {
            uint8_t *t = pool + kOffTex + y * kStride + x * 4;
            const int opaque = ((x / 8) + (y / 8)) % 2 == 0;
            t[0] = opaque ? (uint8_t)(x * 4) : 0;
            t[1] = opaque ? (uint8_t)(y * 4) : 0;
            t[2] = opaque ? 0x40 : 0;
            t[3] = opaque ? 0xff : 0;
        }

    const enum pipe_format format = PIPE_FORMAT_B8G8R8A8_UNORM;
    pan_cast_and_pack(pool + kOffVsRsd, RENDERER_STATE, cfg) {
        pan_shader_prepare_rsd(&vinfo, vs_va, &cfg);
    }
    pan_cast_and_pack(pool + kOffFsRsd, RENDERER_STATE, cfg) {
        pan_shader_prepare_rsd(&finfo, fs_va, &cfg);
        cfg.properties.pixel_kill_operation = MALI_PIXEL_KILL_FORCE_EARLY;
        cfg.properties.zs_update_operation = MALI_PIXEL_KILL_FORCE_EARLY;
        cfg.properties.allow_forward_pixel_to_kill = false; /* blending reads the destination */
        cfg.properties.allow_forward_pixel_to_be_killed = true;
        cfg.multisample_misc.sample_mask = 0xffff;
        cfg.multisample_misc.depth_function = MALI_FUNC_ALWAYS;
        cfg.stencil_mask_misc.stencil_mask_front = 0xff;
        cfg.stencil_mask_misc.stencil_mask_back = 0xff;
        cfg.stencil_front.compare_function = MALI_FUNC_ALWAYS;
        cfg.stencil_back.compare_function = MALI_FUNC_ALWAYS;
    }
    pan_cast_and_pack(pool + kOffFsRsd + pan_size(RENDERER_STATE), BLEND, cfg) {
        cfg.load_destination = true;
        cfg.round_to_fb_precision = true;
        cfg.equation.rgb.a = MALI_BLEND_OPERAND_A_SRC;
        cfg.equation.rgb.b = MALI_BLEND_OPERAND_B_DEST;
        cfg.equation.rgb.c = MALI_BLEND_OPERAND_C_SRC_ALPHA;
        cfg.equation.rgb.invert_c = true;
        cfg.equation.alpha.a = MALI_BLEND_OPERAND_A_SRC;
        cfg.equation.alpha.b = MALI_BLEND_OPERAND_B_DEST;
        cfg.equation.alpha.c = MALI_BLEND_OPERAND_C_SRC_ALPHA;
        cfg.equation.alpha.invert_c = true;
        cfg.equation.color_mask = 0xf;
        cfg.internal.mode = MALI_BLEND_MODE_FIXED_FUNCTION;
        cfg.internal.fixed_function.num_comps = 4;
        cfg.internal.fixed_function.conversion.memory_format = GENX(pan_dithered_format_from_pipe_format)(format, false);
        cfg.internal.fixed_function.conversion.register_format = MALI_REGISTER_FILE_FORMAT_F32;
        cfg.internal.fixed_function.rt = 0;
    }
    pan_cast_and_pack(pool + kOffTls, LOCAL_STORAGE, cfg) {
        cfg.wls_instances = MALI_LOCAL_STORAGE_NO_WORKGROUP_MEM;
    }
    pan_cast_and_pack(pool + kOffViewport, VIEWPORT, cfg) {
        cfg.scissor_maximum_x = kSize - 1;
        cfg.scissor_maximum_y = kSize - 1;
    }

    /* Varyings: buffer 0 general (texture coordinate), buffer 1 position (SNAP_4), then a terminator. */
    const uint32_t uv_format = varying_format(nir_type_float32, uv_slot->ncomps);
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

    /* Texture and sampler (pan_texture.c for a linear 2D view, identity swizzle). */
    const unsigned char identity[4] = {PIPE_SWIZZLE_X, PIPE_SWIZZLE_Y, PIPE_SWIZZLE_Z, PIPE_SWIZZLE_W};
    pan_cast_and_pack(pool + kOffTexture, TEXTURE, cfg) {
        cfg.dimension = MALI_TEXTURE_DIMENSION_2D;
        cfg.format = GENX(pan_format_from_pipe_format)(format)->hw;
        cfg.width = kSize;
        cfg.height = kSize;
        cfg.sample_count = 1;
        cfg.swizzle = pan_translate_swizzle_4(identity);
        cfg.texel_ordering = MALI_TEXTURE_LAYOUT_LINEAR;
        cfg.levels = 1;
        cfg.array_size = 1;
        cfg.surfaces = kGpuVa + kOffSurface;
    }
    pan_cast_and_pack(pool + kOffSurface, SURFACE_WITH_STRIDE, cfg) {
        cfg.pointer = kGpuVa + kOffTex;
        cfg.row_stride = kStride;
        cfg.surface_stride = kSize * kStride;
    }
    pan_cast_and_pack(pool + kOffSampler, SAMPLER, cfg) {
        cfg.minify_nearest = true;
        cfg.magnify_nearest = true;
        cfg.normalized_coordinates = true;
    }

    /* Tiler heap (zero pages after the image) and context. */
    const uint64_t heap_va = kGpuVa + kPages * kPage;
    pan_cast_and_pack(pool + kOffTilerHeap, TILER_HEAP, cfg) {
        cfg.size = kHeapBytes;
        cfg.base = heap_va;
        cfg.bottom = heap_va;
        cfg.top = heap_va + kHeapBytes;
    }
    pan_cast_and_pack(pool + kOffTilerCtx, TILER_CONTEXT, cfg) {
        cfg.hierarchy_mask = kHierarchyMask;
        cfg.fb_width = kSize;
        cfg.fb_height = kSize;
        cfg.heap = kGpuVa + kOffTilerHeap;
        cfg.sample_pattern = MALI_SAMPLE_PATTERN_SINGLE_SAMPLED;
    }

    struct mali_invocation_packed invocation;
    pan_pack_work_groups_compute(&invocation, 1, kVertices, 1, 1, 1, 1, false, false);
    void *vjob = pool + kOffVertexJob;
    memcpy(pan_section_ptr(vjob, COMPUTE_JOB, INVOCATION), &invocation, sizeof(invocation));
    pan_section_pack(vjob, COMPUTE_JOB, PARAMETERS, cfg) {
        cfg.job_task_split = 5;
    }
    pan_section_pack(vjob, COMPUTE_JOB, DRAW, cfg) {
        cfg.state = kGpuVa + kOffVsRsd;
        cfg.varyings = kGpuVa + kOffVsVaryings;
        cfg.varying_buffers = kGpuVa + kOffVaryBufs;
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
        cfg.index_count = kVertices;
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
        .rt = {.base_va = kGpuVa + kOffRt, .row_stride = kStride, .width = kSize, .height = kSize,
               .pipe_format = format, .clear = {0xff332211u, 0, 0, 0}, .clear_enable = 1},
        .job_index = 1,
    };
    char err[256];
    if (!mfmali_emit_pass(pool + kOffFbd, pool + kOffFragJob, &pass, err, sizeof(err))) {
        fprintf(stderr, "M8: %s\n", err);
        return 1;
    }

    pan_disassemble(stderr, vbin.data, vbin.size, kGpuId, false);
    pan_disassemble(stderr, fbin.data, fbin.size, kGpuId, false);
    struct pandecode_context *dec = pandecode_create_context(true);
    pandecode_inject_mmap(dec, kGpuVa, pool, sizeof(pool), "m8");
    pandecode_jc(dec, kGpuVa + kOffVertexJob, kGpuId);
    pandecode_jc(dec, kGpuVa + kOffFragJob, kGpuId);
    pandecode_destroy_context(dec);

    static uint8_t expected[kSize * kStride];
    for (unsigned y = 0; y < kSize; ++y)
        for (unsigned x = 0; x < kSize; ++x) {
            const uint8_t *t = pool + kOffTex + y * kStride + x * 4;
            uint8_t *p = expected + y * kStride + x * 4;
            const uint8_t clear[4] = {0x33, 0x22, 0x11, 0xff}; /* B G R A of the clear colour */
            memcpy(p, t[3] ? t : clear, 4);
        }
    struct mali_image h = {.base_va = kGpuVa, .pages = kPages, .zero_pages = kHeapBytes / kPage,
                           .head_offset = kOffVertexJob, .head2_offset = kOffFragJob, .out_offset = kOffRt,
                           .out_bytes = sizeof(expected)};
    memcpy(h.magic, MALI_IMAGE_MAGIC, sizeof(h.magic));
    const uint32_t d = 64, t = 128; /* Draw section in the compute (vertex) and tiler jobs */
    const uint32_t relocs[] = {
        kOffVertexJob + 24, kOffVertexJob + d + 14 * 4, kOffVertexJob + d + 20 * 4, kOffVertexJob + d + 22 * 4,
        kOffVertexJob + d + 28 * 4, kOffTilerJob + 72, kOffTilerJob + t + 4 * 4, kOffTilerJob + t + 8 * 4,
        kOffTilerJob + t + 10 * 4, kOffTilerJob + t + 14 * 4, kOffTilerJob + t + 20 * 4, kOffTilerJob + t + 22 * 4,
        kOffTilerJob + t + 24 * 4, kOffTilerJob + t + 28 * 4, kOffFragJob + MFMALI_FRAG_JOB_FBD_FIELD,
        kOffFbd + MFMALI_FBD_SAMPLES_FIELD, kOffFbd + 56, kOffFbd + MFMALI_FBD_RT_BASE_FIELD, kOffVsRsd, kOffFsRsd,
        kOffVaryBufs, kOffVaryBufs + 16, kOffTilerHeap + 8, kOffTilerHeap + 16, kOffTilerHeap + 24,
        kOffTilerCtx + 24, kOffTexture + 16, kOffSurface};
    _Static_assert(sizeof(relocs) / sizeof(relocs[0]) <= MALI_IMAGE_MAX_RELOCS, "relocations");
    h.relocs = sizeof(relocs) / sizeof(relocs[0]);
    memcpy(h.reloc, relocs, sizeof(relocs));
    if (!mali_image_relocs_complete(pool, kGpuVa, sizeof(pool) + kHeapBytes, kOffShaders, &h) ||
        !mali_image_write(argv[1], &h, pool, expected))
        return 1;
    printf("M8: %s, VS %u bytes, FS %u bytes, varying stride %u, %u pages + %u heap pages\n", argv[1], vbin.size,
           fbin.size, generic, kPages, kHeapBytes / kPage);
    return 0;
}
