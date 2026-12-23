/* mfmali_pipe.h - Metal render pipelines as Mali-G52 (Bifrost v7) programs.
 *
 * A pipeline's vertex and fragment functions go from AIR through air2nir (sharing one varying table, as
 * mfcpu translates them), mfmali_lower_buffers and Mesa's Bifrost compiler. Both stages are compiled
 * together, so the noperspective varyings of the fragment function are known to the vertex function.
 *
 * Push uniforms of both stages (one 64-bit word per argument slot first, mfmali_nir.h):
 *   bytes 0..127    address of buffer slot n at 8n
 *   bytes 128..151  viewport scale x, y, z, offset x, y, z (float; Metal's y-down window)
 *   byte  152       raw vertex offset (int; the draw's offset_start)
 *   byte  156       the instance being drawn (uint; an instanced draw runs once per instance, mfmali_draw.c)
 *   bytes 160..415  width, height, depth, mip levels of texture slot n at 160 + 16n (uint; textureSize and
 *                   textureQueryLevels, as panfrost's sysvals on v7)
 *   from word 104   the compiler's own constants (pan_shader_info.fau, copied per draw)
 * Programs that need thread-local or workgroup storage, push UBO ranges, non-2D textures or more than
 * MFMALI_MAX_BUFFERS buffer slots are refused with a reason; the caller then draws on the CPU. */
#ifndef MFMALI_PIPE_H
#define MFMALI_PIPE_H

#include <stddef.h>
#include <stdint.h>

#include "air2nir.h"
#include "compiler/pan_compiler.h"
#include "mfcs.h"

#define MFMALI_PUSH_VIEWPORT 128u
#define MFMALI_PUSH_VERTEX_OFFSET 152u
#define MFMALI_PUSH_INSTANCE 156u
#define MFMALI_PUSH_TEX_INFO 160u
#define MFMALI_PUSH_RESERVED_WORDS 104u

struct mfmali_stage {
    uint8_t *code; /* Bifrost binary (host copy until it is uploaded) */
    uint32_t code_bytes;
    uint64_t code_va; /* 0 until uploaded (mfmali_dev.h) */
    struct pan_shader_info info;
    uint32_t buffers; /* argument buffer slots read through the push table */
    struct mf_air_info air;
    struct mfcs_sampler inline_samplers[MF_AIR_MAX_INLINE_SAMPLERS];
    /* the sampler slot each constexpr sampler was moved to: Mesa sizes the sampler table by the textures
     * used (pan_compiler.c), so air2nir's slots from MF_AIR_INLINE_SAMPLER_BASE would lie outside it */
    uint8_t inline_slot[MF_AIR_MAX_INLINE_SAMPLERS];
};

struct mfmali_program {
    struct mfmali_stage vs, fs;
    struct pan_varying_layout layout; /* the vertex function's outputs, with their memory layout */
};

/* NULL and a reason in err when the pipeline cannot run on the GPU. Constants may be NULL. */
struct mfmali_program *mfmali_program_build(const struct mfrp_pipeline_desc *d, const struct mf_air_constants *vs_fc,
                                            const struct mf_air_constants *fs_fc, char *err, size_t err_size);
/* The program from the user's program cache (mfmali_cache.h), or NULL: nothing is compiled. */
struct mfmali_program *mfmali_program_cached(const struct mfrp_pipeline_desc *d, const struct mf_air_constants *vs_fc,
                                             const struct mf_air_constants *fs_fc);
void mfmali_program_free(struct mfmali_program *p);
/* Run fn(ctx), a Mesa compile, so that a compiler trap/abort/fault on this thread returns its signal number
 * instead of ending the process (0: fn returned). Guarded calls on different threads may overlap. */
int mfmali_guarded(void (*fn)(void *), void *ctx);
/* The board's GPU for Mesa's compiler: GPU_ID 0x74021000, the Mali-G52 r1 (arch v7.4, Rock3aMaliGpuId). Without a
 * model Mesa assumes v7.0 and emits CLPER_OLD for cross-lane operations (derivatives, fwidth), which this GPU
 * rejects (INSTR_INVALID_ENC 0x51, IMPRECISE_FAULT 0x5b in QuartzCore's glass and fixed_frag passes). */
#define MFMALI_GPU_ID 0x74021000ull
struct pan_model;
const struct pan_model *mfmali_gpu_model(void);
/* The program that copies colour attachment `rt` into the tile buffer (load action), for a float, uint32 or
 * int32 attachment (nir_alu_type); each built once, kept. */
struct mfmali_program *mfmali_preload_program(unsigned dest_type, unsigned rt, char *err, size_t err_size);

#endif
