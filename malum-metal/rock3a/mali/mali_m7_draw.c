/* Mali-G52 milestone M7 image generator (host tool): the first draw. A vertex job and a tiler job (job slot 1)
 * render two triangles covering the left half of a 64x64 BGRA8 target, then a fragment job (slot 0) writes the
 * tiles: x < 32 gets the fragment shader's color, x >= 32 keeps the clear color. The edge lies at window x 32.0,
 * between pixel centres 31.5 and 32.5, so the expected image needs no rasterisation rule.
 *
 * Follows gallium/drivers/panfrost (PAN_ARCH 7, job manager, no IDVS): vertex job with the position varying
 * written through an ATTRIBUTE descriptor (SNAP_4, panfrost_bi_emit_varying), tiler job with tiler context and
 * heap (jm_emit_tiler_desc, pan_select_tiler_hierarchy_mask), viewport, primitive and fragment renderer state
 * with one fixed-function opaque blend descriptor (panfrost_emit_blend), fragment pass from mfmali_frag.c.
 * Driver sysvals: nir_lower_viewport_transform (Bifrost postprocess) reads the viewport scale and offset, and
 * the vertex ID is split into raw ID + raw vertex offset (the draw's first vertex); this generator replaces them
 * with the 64x64 viewport's constants and offset 0. Image format: mali_image.h with a second chain (fragment). */
#define PAN_ARCH 7
#include "genxml/gen_macros.h"

#include "compiler/glsl_types.h"
#include "compiler/nir/nir_builder.h"
#include "compiler/pan_compiler.h"
#include "lib/pan_encoder.h"
#include "lib/pan_format.h"
#include "lib/pan_shader.h"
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
    kOffVaryings = 0x440,  /* 1 ATTRIBUTE (8) */
    kOffVaryBufs = 0x480,  /* 2 ATTRIBUTE_BUFFER (16 each) */
    kOffTilerHeap = 0x4c0, /* 32 */
    kOffTilerCtx = 0x500,  /* 192, written by the tiler */
    kOffPositions = 0x600, /* 6 x vec4, 64-byte aligned */
    kOffShaders = 1 * kPage,
    kOffSamples = 2 * kPage,
    kOffRt = 3 * kPage,
    kOffHeap = kOffRt + kSize * kStride, /* tiler heap, 4 KiB aligned */
    kPages = kOffHeap / kPage, /* the heap follows as zero pages */
};
static const uint64_t kGpuVa = 0x01000000ull;
static const uint64_t kGpuId = 0x74021000ull;
static const float kColor[4] = {0.0f, 1.0f, 0.5f, 1.0f}; /* R 0x00, G 0xff, B 0x80, A 0xff in unorm8 */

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
                    /* 64x64 window, depth range 0..1: x_w = x * 32 + 32, y_w = y * 32 + 32, z_w = z * 0.5 + 0.5 */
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

static nir_shader *vertex_shader(void) {
    const nir_shader_compiler_options *o = pan_get_nir_shader_compiler_options(kArch, MESA_SHADER_VERTEX, false);
    nir_builder b = nir_builder_init_simple_shader(MESA_SHADER_VERTEX, o, "malum_m7_vs");
    /* Two triangles over x in [-1, 0]: (-1,-1) (0,-1) (-1,1) and (0,-1) (0,1) (-1,1). */
    static const float xy[kVertices][2] = {{-1, -1}, {0, -1}, {-1, 1}, {0, -1}, {0, 1}, {-1, 1}};
    nir_def *id = nir_load_vertex_id(&b);
    nir_def *x = nir_imm_float(&b, xy[0][0]), *y = nir_imm_float(&b, xy[0][1]);
    for (unsigned i = 1; i < kVertices; ++i) {
        nir_def *is = nir_ieq_imm(&b, id, i);
        x = nir_bcsel(&b, is, nir_imm_float(&b, xy[i][0]), x);
        y = nir_bcsel(&b, is, nir_imm_float(&b, xy[i][1]), y);
    }
    nir_def *pos = nir_vec4(&b, x, y, nir_imm_float(&b, 0.0f), nir_imm_float(&b, 1.0f));
    nir_store_output(&b, pos, nir_imm_int(&b, 0), .base = 0, .write_mask = 0xf, .src_type = nir_type_float32,
                     .io_semantics.location = VARYING_SLOT_POS, .io_semantics.num_slots = 1);
    b.shader->info.outputs_written |= VARYING_BIT_POS;
    return b.shader;
}

static nir_shader *fragment_shader(void) {
    const nir_shader_compiler_options *o = pan_get_nir_shader_compiler_options(kArch, MESA_SHADER_FRAGMENT, false);
    nir_builder b = nir_builder_init_simple_shader(MESA_SHADER_FRAGMENT, o, "malum_m7_fs");
    nir_def *c = nir_imm_vec4(&b, kColor[0], kColor[1], kColor[2], kColor[3]);
    nir_store_output(&b, c, nir_imm_int(&b, 0), .base = 0, .write_mask = 0xf, .src_type = nir_type_float32,
                     .io_semantics.location = FRAG_RESULT_DATA0, .io_semantics.num_slots = 1);
    b.shader->info.outputs_written |= BITFIELD64_BIT(FRAG_RESULT_DATA0);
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
    struct pan_compile_inputs vin = {.arch = kArch, .no_idvs = true, .varying_layout = &layout};
    struct pan_compile_inputs fin = {.arch = kArch};
    struct pan_shader_info vinfo = {0}, finfo = {0};
    struct util_dynarray vbin = UTIL_DYNARRAY_INIT, fbin = UTIL_DYNARRAY_INIT;
    if (!compile(vs, &vin, &vinfo, &vbin) || !compile(fs, &fin, &finfo, &fbin) ||
        ALIGN_POT(vbin.size, 128) + fbin.size > kPage) {
        fprintf(stderr, "M7: shaders %u/%u bytes or TLS/WLS not supported\n", vbin.size, fbin.size);
        return 1;
    }
    if (nir_alu_type_get_base_type(finfo.bifrost.blend[0].type) != nir_type_float ||
        nir_alu_type_get_type_size(finfo.bifrost.blend[0].type) != 32) {
        fprintf(stderr, "M7: fragment output type 0x%x\n", finfo.bifrost.blend[0].type);
        return 1;
    }

    static uint8_t pool[kPages * kPage];
    const uint64_t vs_va = kGpuVa + kOffShaders, fs_va = vs_va + ALIGN_POT(vbin.size, 128);
    memcpy(pool + kOffShaders, vbin.data, vbin.size);
    memcpy(pool + (fs_va - kGpuVa), fbin.data, fbin.size);
    memset(pool + kOffRt, 0xa5, kSize * kStride);

    /* Shader states. */
    pan_cast_and_pack(pool + kOffVsRsd, RENDERER_STATE, cfg) {
        pan_shader_prepare_rsd(&vinfo, vs_va, &cfg);
    }
    const enum pipe_format format = PIPE_FORMAT_B8G8R8A8_UNORM;
    pan_cast_and_pack(pool + kOffFsRsd, RENDERER_STATE, cfg) {
        pan_shader_prepare_rsd(&finfo, fs_va, &cfg);
        cfg.properties.pixel_kill_operation = MALI_PIXEL_KILL_FORCE_EARLY;
        cfg.properties.zs_update_operation = MALI_PIXEL_KILL_FORCE_EARLY;
        cfg.properties.allow_forward_pixel_to_kill = true;
        cfg.multisample_misc.sample_mask = 0xffff;
        cfg.multisample_misc.depth_function = MALI_FUNC_ALWAYS;
        cfg.stencil_mask_misc.stencil_mask_front = 0xff;
        cfg.stencil_mask_misc.stencil_mask_back = 0xff;
        cfg.stencil_front.compare_function = MALI_FUNC_ALWAYS;
        cfg.stencil_back.compare_function = MALI_FUNC_ALWAYS;
    }
    void *blend = pool + kOffFsRsd + pan_size(RENDERER_STATE);
    pan_cast_and_pack(blend, BLEND, cfg) {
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

    /* Position varying: one ATTRIBUTE (buffer 0, SNAP_4) and the buffers (positions, terminator). */
    if (layout.count != 1 || pan_varying_layout_slot_at(&layout, 0)->location != VARYING_SLOT_POS) {
        fprintf(stderr, "M7: vertex outputs %u, expected the position only\n", layout.count);
        return 1;
    }
    pan_cast_and_pack(pool + kOffVaryings, ATTRIBUTE, cfg) {
        cfg.buffer_index = 0;
        cfg.offset_enable = false;
        cfg.format = MALI_SNAP_4 << 12;
    }
    pan_cast_and_pack(pool + kOffVaryBufs, ATTRIBUTE_BUFFER, cfg) {
        cfg.pointer = kGpuVa + kOffPositions;
        cfg.stride = 16;
        cfg.size = 16 * kVertices;
    }
    memset(pool + kOffVaryBufs + pan_size(ATTRIBUTE_BUFFER), 0, pan_size(ATTRIBUTE_BUFFER));

    /* Tiler heap and context. TILER_FEATURES on the ROCK 3A is 0x209: at most 2 hierarchy levels, so
     * pan_select_tiler_hierarchy_mask's default for 2 levels, 0x82, applies (64x64 needs no shift, 16x16 tiles
     * disable no level). Measured: masks with more than 2 levels (0xaa, 0xff) fail with DATA_INVALID at the
     * tiler context; heaps of 64 and 160 KiB end in OUT_OF_MEMORY, 2 and 8 MiB work.
     * MALI_M7_HIERARCHY / MALI_M7_HEAP_KIB override the defaults. */
    const char *hm = getenv("MALI_M7_HIERARCHY"), *hb = getenv("MALI_M7_HEAP_KIB");
    /* 64 and 160 KiB ran out (exception 0x60 OUT_OF_MEMORY); panfrost gives the tiler 128 MiB of VA. */
    const uint32_t kHeapBytes = (hb ? (uint32_t)strtoul(hb, NULL, 0) : 2048u) * 1024u;
    const unsigned hierarchy_mask = hm ? (unsigned)strtoul(hm, NULL, 0) : 0x82u;
    pan_cast_and_pack(pool + kOffTilerHeap, TILER_HEAP, cfg) {
        cfg.size = kHeapBytes;
        cfg.base = kGpuVa + kOffHeap;
        cfg.bottom = kGpuVa + kOffHeap;
        cfg.top = kGpuVa + kOffHeap + kHeapBytes;
    }
    pan_cast_and_pack(pool + kOffTilerCtx, TILER_CONTEXT, cfg) {
        cfg.hierarchy_mask = hierarchy_mask;
        cfg.fb_width = kSize;
        cfg.fb_height = kSize;
        cfg.heap = kGpuVa + kOffTilerHeap;
        cfg.sample_pattern = MALI_SAMPLE_PATTERN_SINGLE_SAMPLED;
    }

    /* Vertex job (1, vertices, 1) -> tiler job, chained. */
    struct mali_invocation_packed invocation;
    pan_pack_work_groups_compute(&invocation, 1, kVertices, 1, 1, 1, 1, false, false);
    void *vjob = pool + kOffVertexJob;
    memcpy(pan_section_ptr(vjob, COMPUTE_JOB, INVOCATION), &invocation, sizeof(invocation));
    pan_section_pack(vjob, COMPUTE_JOB, PARAMETERS, cfg) {
        cfg.job_task_split = 5;
    }
    pan_section_pack(vjob, COMPUTE_JOB, DRAW, cfg) {
        cfg.state = kGpuVa + kOffVsRsd;
        cfg.varyings = kGpuVa + kOffVaryings;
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
        cfg.thread_storage = kGpuVa + kOffTls;
    }
    pan_section_pack(tjob, TILER_JOB, HEADER, cfg) {
        cfg.type = MALI_JOB_TYPE_TILER;
        cfg.index = 2;
        cfg.dependency_1 = 1;
    }

    /* Fragment pass: clear to R 0x11 G 0x22 B 0x33 A 0xff, tiles from the tiler context. */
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
        fprintf(stderr, "M7: %s\n", err);
        return 1;
    }

    pan_disassemble(stderr, vbin.data, vbin.size, kGpuId, false);
    pan_disassemble(stderr, fbin.data, fbin.size, kGpuId, false);
    struct pandecode_context *dec = pandecode_create_context(true);
    pandecode_inject_mmap(dec, kGpuVa, pool, sizeof(pool), "m7");
    pandecode_jc(dec, kGpuVa + kOffVertexJob, kGpuId);
    pandecode_jc(dec, kGpuVa + kOffFragJob, kGpuId);
    pandecode_destroy_context(dec);

    static uint8_t expected[kSize * kStride];
    for (unsigned y = 0; y < kSize; ++y)
        for (unsigned x = 0; x < kSize; ++x) {
            uint8_t *p = expected + y * kStride + x * 4;
            const int drawn = x < kSize / 2;
            p[0] = drawn ? 0x80 : 0x33; /* B */
            p[1] = drawn ? 0xff : 0x22; /* G */
            p[2] = drawn ? 0x00 : 0x11; /* R */
            p[3] = 0xff;
        }
    struct mali_image h = {.base_va = kGpuVa, .pages = kPages, .zero_pages = kHeapBytes / kPage,
                           .head_offset = kOffVertexJob,
                           .head2_offset = kOffFragJob, .out_offset = kOffRt, .out_bytes = sizeof(expected)};
    memcpy(h.magic, MALI_IMAGE_MAGIC, sizeof(h.magic));
    const uint32_t relocs[] = {
        kOffVertexJob + 24 /* header next */, kOffVertexJob + 64 + 14 * 4, kOffVertexJob + 64 + 20 * 4,
        kOffVertexJob + 64 + 22 * 4, kOffVertexJob + 64 + 28 * 4, kOffTilerJob + 72, kOffTilerJob + 128 + 4 * 4,
        kOffTilerJob + 128 + 14 * 4, kOffTilerJob + 128 + 24 * 4, kOffTilerJob + 128 + 28 * 4,
        kOffFragJob + MFMALI_FRAG_JOB_FBD_FIELD, kOffFbd + MFMALI_FBD_SAMPLES_FIELD, kOffFbd + 56 /* tiler */,
        kOffFbd + MFMALI_FBD_RT_BASE_FIELD, kOffVsRsd, kOffFsRsd, kOffVaryBufs, kOffTilerHeap + 8,
        kOffTilerHeap + 16, kOffTilerHeap + 24, kOffTilerCtx + 24};
    h.relocs = sizeof(relocs) / sizeof(relocs[0]);
    memcpy(h.reloc, relocs, sizeof(relocs));
    if (!mali_image_relocs_complete(pool, kGpuVa, sizeof(pool) + kHeapBytes, kOffShaders, &h) ||
        !mali_image_write(argv[1], &h, pool, expected))
        return 1;
    printf("M7: %s, VS %u bytes, FS %u bytes, %u pages\n", argv[1], vbin.size, fbin.size, kPages);
    return 0;
}
