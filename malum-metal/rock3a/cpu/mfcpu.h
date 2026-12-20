/* mfcpu.h - the ROCK 3A CPU shader back end: Metal AIR -> NIR (air2nir) -> lane-batched bytecode.
 *
 * The RK3568's Mali G52 has no Metal driver, so the Metal plug-in runs application and
 * WindowServer shaders on the four Cortex-A55 cores. A program is NIR after mfcpu_prepare
 * (scalar, out of SSA through phi webs, IO lowered to load_input/store_output by location)
 * compiled into a flat instruction list. The interpreter runs one instruction for a batch of
 * lanes (invocations) at a time: 16 fragments of a 4x4 pixel block (four 2x2 quads, so
 * derivatives come from neighbouring lanes), a batch of vertices, or a whole compute threadgroup
 * (so barriers need no thread switching). Divergent control flow is executed with lane masks.
 *
 * Every value is kept in 32-bit lane slots: 1-bit booleans as 0/1, 8- and 16-bit values in the
 * low bits (16-bit floats as IEEE half bits), 64-bit values are lowered away before compilation.
 *
 * This is the CPU path, never a GPU one: logs and errors say "CPU" (AGENTS.md). */
#ifndef MFCPU_H
#define MFCPU_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "mfcs.h"

#ifdef __cplusplus
extern "C" {
#endif

struct nir_shader;

#define MFCPU_MAX_LANES 1024u
#define MFCPU_FRAG_LANES 16u /* a 4x4 pixel block: lanes 4q..4q+3 are quad q's (0,0) (1,0) (0,1) (1,1) */
#define MFCPU_MAX_IO 64u     /* input / output slots (NIR location) */
#define MFCPU_INLINE_SAMPLERS 8u
/* buffer slots of a run: Metal's 31 and MF_AIR_IB_PARAM_UBO (31: imageblock size, threadgroup
 * buffer offsets of a compute dispatch) */
#define MFCPU_MAX_BUFFERS 32u

enum mfcpu_opcode {
    MFCPU_OP_ALU,      /* sub = nir_op; dst; src[0..3] */
    MFCPU_OP_MOVM,     /* dst = src[0] in active lanes (store_reg) */
    MFCPU_OP_INTR,     /* sub = nir_intrinsic_op */
    MFCPU_OP_TEX,      /* sub = nir_texop; extra[imm[0]..] describe the sources */
    MFCPU_OP_IF,       /* src[0] condition; imm[0] else pc, imm[1] end pc */
    MFCPU_OP_ELSE,     /* imm[1] end pc */
    MFCPU_OP_ENDIF,
    MFCPU_OP_LOOP,     /* imm[1] pc after ENDLOOP */
    MFCPU_OP_ENDLOOP,  /* imm[0] pc of the LOOP */
    MFCPU_OP_BREAK,
    MFCPU_OP_CONTINUE,
    MFCPU_OP_HALT,     /* terminate: the lane stops, its outputs are dropped */
    MFCPU_OP_END,
};

struct mfcpu_ins {
    uint16_t op, sub;
    uint8_t bits;     /* destination bit size (1, 8, 16, 32) */
    uint8_t comps;    /* destination components */
    uint8_t sbits[6]; /* source bit sizes */
    uint32_t dst;
    uint32_t src[6];
    uint32_t imm[6];
};

/* What a texture instruction's sources are (indices into the program's extra[] list). */
struct mfcpu_tex_desc {
    uint8_t dim;       /* glsl_sampler_dim */
    uint8_t is_array, is_shadow, coord_comps, dest_type; /* nir_alu_type of the result */
    uint8_t texture, sampler;
    uint8_t gather_comp;
    uint32_t coord, lod, bias, comparator, offset, ddx, ddy, ms_index, array; /* slot or ~0u */
    uint8_t offset_comps, ddx_comps;
};

struct mfcpu_prog {
    int stage; /* gl_shader_stage */
    char name[96];
    struct mfcpu_ins *code;
    uint32_t count;
    uint32_t slots;        /* lane slots the program uses */
    uint32_t *const_slot;  /* constant slots and their values, filled once per run */
    uint32_t *const_value;
    uint32_t consts;
    struct mfcpu_tex_desc *tex;
    uint32_t tex_count;
    uint32_t max_depth;     /* nesting of ifs and loops */
    uint32_t scratch_bytes; /* per lane */
    uint32_t shared_bytes;  /* the kernel's own threadgroup memory */
    uint64_t inputs_read;   /* bit: NIR location read through load_input / load_interpolated_input */
    uint64_t outputs_written;
    uint8_t input_interp[MFCPU_MAX_IO]; /* INTERP_MODE_* of each FS input location */
    uint8_t input_comps[MFCPU_MAX_IO];
    uint8_t output_comps[MFCPU_MAX_IO];
    uint8_t output_bits[MFCPU_MAX_IO];  /* 16 for half outputs */
    bool uses_derivatives, uses_barrier, uses_demote, writes_depth, writes_sample_mask;
    bool reads_frag_coord, reads_front_face, reads_fb;
    uint32_t sysvals; /* bit per MFCPU_SV_* the program reads */
    uint32_t fb_read_mask;
};

/* Per-lane system values the caller provides (lane arrays of 32-bit values). */
enum {
    MFCPU_SV_VERTEX_ID,
    MFCPU_SV_INSTANCE_ID,
    MFCPU_SV_BASE_INSTANCE,
    MFCPU_SV_BASE_VERTEX,
    MFCPU_SV_FRONT_FACE,
    MFCPU_SV_FRAG_X, MFCPU_SV_FRAG_Y, MFCPU_SV_FRAG_Z, MFCPU_SV_FRAG_W, /* float bits */
    MFCPU_SV_SAMPLE_ID,
    MFCPU_SV_LOCAL_X, MFCPU_SV_LOCAL_Y, MFCPU_SV_LOCAL_Z, MFCPU_SV_LOCAL_INDEX,
    MFCPU_SV_GLOBAL_X, MFCPU_SV_GLOBAL_Y, MFCPU_SV_GLOBAL_Z,
    MFCPU_SV_LAYER,
    MFCPU_SV_POINT_X, MFCPU_SV_POINT_Y,
    MFCPU_SV_COUNT
};

/* A bound buffer resolved to host memory. */
struct mfcpu_buf {
    uint8_t *p;
    uint32_t size;
};

/* A bound texture resolved to host memory (level 0 and the mip levels). */
struct mfcpu_image {
    uint8_t *base;          /* pixel (0,0) of level 0 */
    uint32_t width, height, depth, pitch, layers, levels;
    uint32_t format;        /* MTLPixelFormat */
    uint32_t swizzle;
    uint8_t kind;           /* MFCS_TEX_* */
    uint8_t *level_base[MFCS_MAX_LEVELS];
    uint32_t level_pitch[MFCS_MAX_LEVELS];
};

struct mfcpu_env {
    unsigned lanes;
    const struct mfcpu_buf *buffers;   /* MFCPU_MAX_BUFFERS */
    const struct mfcpu_image *images;  /* MFCS_MAX_TEXTURES */
    const struct mfcs_sampler *samplers; /* MFCS_MAX_SAMPLERS + MFCPU_INLINE_SAMPLERS */
    const uint32_t *sv[MFCPU_SV_COUNT];  /* lane arrays, NULL = not provided */
    uint32_t workgroup_id[3], workgroup_size[3], num_workgroups[3];
    /* inputs[loc][comp] / outputs[loc][comp]: lane arrays, NULL where unused */
    uint32_t *inputs[MFCPU_MAX_IO][4];
    uint32_t *outputs[MFCPU_MAX_IO][4];
    /* framebuffer fetch: the render target colours at the lanes (float bits, rt * 4 + comp) */
    const uint32_t *fb[MFRP_MAX_RTS * 4];
    uint8_t *shared;
    uint32_t shared_size;
    uint8_t *scratch; /* lanes * prog->scratch_bytes */
    uint8_t *active;  /* in: lanes that run; out: lanes not halted or demoted */
    uint32_t *depth_out, *sample_mask_out;
    uint32_t *vals;   /* prog->slots * lanes */
    uint8_t *work;    /* optional mfcpu_work_bytes() of scratch for the run's masks */
    char *err;
    size_t err_size;
};

/* NIR from air2nir -> the form mfcpu_compile takes. Consumes nothing; modifies s. */
void mfcpu_prepare(struct nir_shader *s);
/* NULL and a message if the shader uses something the interpreter does not handle. */
struct mfcpu_prog *mfcpu_compile(struct nir_shader *s, char *err, size_t err_size);
void mfcpu_prog_free(struct mfcpu_prog *p);
/* Run the program for env->lanes lanes. Returns false with env->err set on a runtime fault
 * (an unsupported operation reached, a loop that never ends). */
bool mfcpu_run(const struct mfcpu_prog *p, struct mfcpu_env *env);
size_t mfcpu_work_bytes(const struct mfcpu_prog *p, unsigned lanes);

/* Texture access (mfcpu_tex.c). Results are 4 components of 32-bit float, int or uint bits. */
enum { MFCPU_TEX_FLOAT, MFCPU_TEX_INT, MFCPU_TEX_UINT };
int mfcpu_format_class(uint32_t format); /* MFCPU_TEX_*, -1 unsupported */
bool mfcpu_format_supported(uint32_t format);
void mfcpu_texel_read(const struct mfcpu_image *im, int x, int y, int z, unsigned level, uint32_t out[4]);
void mfcpu_texel_write(const struct mfcpu_image *im, int x, int y, int z, unsigned level, const uint32_t in[4]);
/* Sample at normalised (or pixel, per sampler) coordinates; lod is the level of detail. */
void mfcpu_sample(const struct mfcpu_image *im, const struct mfcs_sampler *s, const float coord[3],
                  float array, float lod, const int offset[3], int gather, float compare, bool shadow,
                  uint32_t out[4]);
void mfcpu_apply_swizzle(uint32_t swizzle, int cls, uint32_t v[4]);
/* AIR's packed constexpr sampler -> mfcs_sampler (air_stitch / mfcs semantics). */
void mfcpu_inline_sampler(uint64_t bits, struct mfcs_sampler *out);

#ifdef __cplusplus
}
#endif
#endif
