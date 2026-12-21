/* mfcpu_alu.c - NIR ALU operations over a batch of lanes (mfcpu.h).
 *
 * The operations real Metal shaders use most (measured with tests/mfcpu/air_survey.c over
 * RenderBox, SkyLight, CoreImage and VideoToolbox) run as plain loops over the lanes, which the
 * compiler vectorises. Every other NIR operation is evaluated lane by lane with Mesa's own
 * constant-folding evaluator, so the result is NIR's definition of the operation. */
#include "mfcpu_internal.h"

#include <math.h>
#include <string.h>

#include "compiler/nir/nir.h"
#include "compiler/nir/nir_constant_expressions.h"

static inline float fbits(uint32_t v) {
    float f;
    memcpy(&f, &v, 4);
    return f;
}
static inline uint32_t bitsf(float f) {
    uint32_t v;
    memcpy(&v, &f, 4);
    return v;
}
float mfcpu_half_to_float(uint32_t h) {
    _Float16 x;
    const uint16_t b = (uint16_t)h;
    memcpy(&x, &b, 2);
    return (float)x;
}
uint32_t mfcpu_float_to_half(float f) {
    const _Float16 x = (_Float16)f;
    uint16_t b;
    memcpy(&b, &x, 2);
    return b;
}

/* NIR's float-to-integer conversions are undefined out of range; Metal saturates. */
static inline int32_t f2i(float f) {
    if (!(f == f)) return 0;
    if (f >= 2147483520.0f) return INT32_MAX;
    if (f <= -2147483648.0f) return INT32_MIN;
    return (int32_t)f;
}
static inline uint32_t f2u(float f) {
    if (!(f > 0.0f)) return 0;
    if (f >= 4294967040.0f) return UINT32_MAX;
    return (uint32_t)f;
}

/* Which operations take the evaluator path, and how often (mfcpu_alu_census; the first time each
 * one is used it is logged, so the board log names the operations worth a native loop). */
static unsigned bit_index(unsigned bits) {
    return bits == 1 ? 0 : bits == 8 ? 1 : bits == 16 ? 2 : bits == 32 ? 3 : 4;
}
static uint64_t census[nir_num_opcodes][5][5];

void mfcpu_alu_census(void (*cb)(const char *op, unsigned bits, unsigned sbits, uint64_t calls, void *ctx),
                      void *ctx) {
    static const unsigned sizes[5] = {1, 8, 16, 32, 64};
    for (unsigned o = 0; o < nir_num_opcodes; o++)
        for (unsigned b = 0; b < 5; b++)
            for (unsigned sb = 0; sb < 5; sb++) {
                const uint64_t n = __atomic_load_n(&census[o][b][sb], __ATOMIC_RELAXED);
                if (n) cb(nir_op_infos[o].name, sizes[b], sizes[sb], n, ctx);
            }
}

static bool generic(const struct mfcpu_ins *in, uint32_t *v, unsigned lanes) {
    const nir_op_info *info = &nir_op_infos[in->sub];
    if (in->sub < nir_num_opcodes &&
        __atomic_fetch_add(&census[in->sub][bit_index(in->bits)][bit_index(in->sbits[0])], 1, __ATOMIC_RELAXED) == 0)
        mfcpu_log("CPU: ALU %s (%u-bit from %u-bit, %u components) runs through NIR's evaluator", info->name,
                  in->bits, in->sbits[0], in->comps);
    /* the size of the operands whose type has no size: the first such source's (a shift count is
     * uint32 and must not decide), or the destination's when every source type is sized */
    unsigned bit_size = in->bits;
    for (unsigned k = 0; k < info->num_inputs; k++)
        if (!nir_alu_type_get_type_size(info->input_types[k])) {
            bit_size = in->sbits[k];
            break;
        }
    nir_const_value src[4][16], dst[16], *srcp[4];
    for (unsigned k = 0; k < info->num_inputs; k++)
        srcp[k] = src[k];
    for (unsigned l = 0; l < lanes; l++) {
        for (unsigned k = 0; k < info->num_inputs; k++) {
            const unsigned n = in->imm[1 + k] ? in->imm[1 + k] : 1;
            for (unsigned m = 0; m < n && m < 16; m++) {
                const uint32_t x = v[(in->src[k] + m) * lanes + l];
                memset(&src[k][m], 0, sizeof(src[k][m]));
                switch (in->sbits[k]) {
                case 1: src[k][m].b = x & 1; break;
                case 8: src[k][m].u8 = (uint8_t)x; break;
                case 16: src[k][m].u16 = (uint16_t)x; break;
                default: src[k][m].u32 = x; break;
                }
            }
        }
        uint16_t poison = 0;
        memset(dst, 0, sizeof(dst));
        nir_eval_const_opcode((nir_op)in->sub, dst, &poison, in->comps ? in->comps : 1, bit_size, srcp, 0);
        for (unsigned c = 0; c < (in->comps ? in->comps : 1u); c++) {
            uint32_t r;
            switch (in->bits) {
            case 1: r = dst[c].b ? 1u : 0u; break;
            case 8: r = dst[c].u8; break;
            case 16: r = dst[c].u16; break;
            default: r = dst[c].u32; break;
            }
            v[(in->dst + c) * lanes + l] = r;
        }
    }
    return true;
}

bool mfcpu_alu_reference(const struct mfcpu_ins *in, uint32_t *v, unsigned lanes) {
    return generic(in, v, lanes);
}

#define LANES for (unsigned l = 0; l < lanes; l++)
#define A a[l]
#define B b[l]
#define C cc[l]
#define FA fbits(a[l])
#define FB fbits(b[l])
#define FC fbits(cc[l])
#define HA mfcpu_half_to_float(a[l])
#define HB mfcpu_half_to_float(b[l])
#define HC mfcpu_half_to_float(cc[l])

/* The 8- and 16-bit integer, comparison and conversion operations QuartzCore's half-precision
 * shaders use (mfcpu_survey's EVAL lines over build/mfcpu/air-qc) and the 16-bit float operations
 * the main switch lacks. Values are kept zero-extended in their 32-bit lane, as the evaluator path
 * leaves them. */
#define S8(x) ((int32_t)(int8_t)(x))
#define S16(x) ((int32_t)(int16_t)(x))
#define H(x) mfcpu_float_to_half(x)
static bool narrow(const struct mfcpu_ins *in, uint32_t *d, const uint32_t *a, const uint32_t *b,
                   const uint32_t *cc, unsigned lanes) {
    const unsigned bits = in->bits, sb = in->sbits[0];
    const nir_op op = (nir_op)in->sub;
    if (bits == 16 && sb == 16) {
        switch (op) {
        case nir_op_flog2: LANES d[l] = H(log2f(HA)); return true;
        case nir_op_fexp2: LANES d[l] = H(exp2f(HA)); return true;
        case nir_op_ftrunc: LANES d[l] = H(truncf(HA)); return true;
        case nir_op_fceil: LANES d[l] = H(ceilf(HA)); return true;
        case nir_op_ffract: LANES d[l] = H(HA - floorf(HA)); return true;
        case nir_op_fround_even: LANES d[l] = H(rintf(HA)); return true;
        case nir_op_fsin: LANES d[l] = H(sinf(HA)); return true;
        case nir_op_fcos: LANES d[l] = H(cosf(HA)); return true;
        case nir_op_umin: LANES d[l] = (A & 0xffffu) < (B & 0xffffu) ? A & 0xffffu : B & 0xffffu; return true;
        case nir_op_umax: LANES d[l] = (A & 0xffffu) > (B & 0xffffu) ? A & 0xffffu : B & 0xffffu; return true;
        case nir_op_imin: LANES d[l] = (uint32_t)(S16(A) < S16(B) ? S16(A) : S16(B)) & 0xffffu; return true;
        case nir_op_imax: LANES d[l] = (uint32_t)(S16(A) > S16(B) ? S16(A) : S16(B)) & 0xffffu; return true;
        case nir_op_ineg: LANES d[l] = (0u - A) & 0xffffu; return true;
        case nir_op_inot: LANES d[l] = ~A & 0xffffu; return true;
        case nir_op_ixor: LANES d[l] = (A ^ B) & 0xffffu; return true;
        case nir_op_ishr: LANES d[l] = (uint32_t)(S16(A) >> (B & 15)) & 0xffffu; return true;
        case nir_op_udiv: LANES d[l] = (B & 0xffffu) ? (A & 0xffffu) / (B & 0xffffu) : 0u; return true;
        case nir_op_umod: LANES d[l] = (B & 0xffffu) ? (A & 0xffffu) % (B & 0xffffu) : 0u; return true;
        case nir_op_f2u16: LANES d[l] = f2u(HA) > 0xffffu ? 0xffffu : f2u(HA); return true;
        case nir_op_f2i16: LANES { const int32_t x = f2i(HA); d[l] = (uint32_t)(x > 32767 ? 32767 : x < -32768 ? -32768 : x) & 0xffffu; } return true;
        case nir_op_u2f16: LANES d[l] = H((float)(A & 0xffffu)); return true;
        case nir_op_i2f16: LANES d[l] = H((float)S16(A)); return true;
        default: return false;
        }
    }
    if (bits == 16 && sb == 32) {
        switch (op) {
        case nir_op_u2f16: LANES d[l] = H((float)A); return true;
        case nir_op_i2f16: LANES d[l] = H((float)(int32_t)A); return true;
        case nir_op_f2u16: LANES { const uint32_t x = f2u(FA); d[l] = x > 0xffffu ? 0xffffu : x; } return true;
        case nir_op_f2i16: LANES { const int32_t x = f2i(FA); d[l] = (uint32_t)(x > 32767 ? 32767 : x < -32768 ? -32768 : x) & 0xffffu; } return true;
        default: return false;
        }
    }
    if (bits == 16 && sb == 8) {
        switch (op) {
        case nir_op_u2f16: LANES d[l] = H((float)(A & 0xffu)); return true;
        case nir_op_i2f16: LANES d[l] = H((float)S8(A)); return true;
        case nir_op_u2u16: LANES d[l] = A & 0xffu; return true;
        case nir_op_i2i16: LANES d[l] = (uint32_t)S8(A) & 0xffffu; return true;
        default: return false;
        }
    }
    if (bits == 16 && sb == 1) {
        switch (op) {
        case nir_op_b2f16: LANES d[l] = A ? 0x3c00u : 0u; return true;
        case nir_op_b2i16: LANES d[l] = A ? 1u : 0u; return true;
        default: return false;
        }
    }
    if (bits == 1 && sb == 16) {
        switch (op) {
        case nir_op_ult: LANES d[l] = (A & 0xffffu) < (B & 0xffffu); return true;
        case nir_op_uge: LANES d[l] = (A & 0xffffu) >= (B & 0xffffu); return true;
        case nir_op_ilt: LANES d[l] = S16(A) < S16(B); return true;
        case nir_op_ige: LANES d[l] = S16(A) >= S16(B); return true;
        default: return false;
        }
    }
    if (bits == 1 && sb == 8) {
        switch (op) {
        case nir_op_ieq: LANES d[l] = (A & 0xffu) == (B & 0xffu); return true;
        case nir_op_ine: LANES d[l] = (A & 0xffu) != (B & 0xffu); return true;
        case nir_op_ult: LANES d[l] = (A & 0xffu) < (B & 0xffu); return true;
        case nir_op_uge: LANES d[l] = (A & 0xffu) >= (B & 0xffu); return true;
        case nir_op_ilt: LANES d[l] = S8(A) < S8(B); return true;
        case nir_op_ige: LANES d[l] = S8(A) >= S8(B); return true;
        default: return false;
        }
    }
    if (bits == 8 && sb == 8) {
        switch (op) {
        case nir_op_mov: LANES d[l] = A & 0xffu; return true;
        case nir_op_iand: LANES d[l] = A & B & 0xffu; return true;
        case nir_op_ior: LANES d[l] = (A | B) & 0xffu; return true;
        case nir_op_ixor: LANES d[l] = (A ^ B) & 0xffu; return true;
        case nir_op_iadd: LANES d[l] = (A + B) & 0xffu; return true;
        case nir_op_isub: LANES d[l] = (A - B) & 0xffu; return true;
        case nir_op_ushr: LANES d[l] = (A & 0xffu) >> (B & 7); return true;
        case nir_op_ishl: LANES d[l] = (A << (B & 7)) & 0xffu; return true;
        case nir_op_bcsel: LANES d[l] = A ? B : C; return true;
        default: return false;
        }
    }
    if (bits == 8 && (sb == 32 || sb == 16)) {
        switch (op) {
        case nir_op_u2u8:
        case nir_op_i2i8: LANES d[l] = A & 0xffu; return true;
        default: return false;
        }
    }
    if (bits == 32 && sb == 16) {
        switch (op) {
        case nir_op_u2f32: LANES d[l] = bitsf((float)(A & 0xffffu)); return true;
        case nir_op_i2f32: LANES d[l] = bitsf((float)S16(A)); return true;
        case nir_op_f2u32: LANES d[l] = f2u(HA); return true;
        case nir_op_f2i32: LANES d[l] = (uint32_t)f2i(HA); return true;
        default: return false;
        }
    }
    if (bits == 32 && sb == 8) {
        switch (op) {
        case nir_op_u2u32: LANES d[l] = A & 0xffu; return true;
        case nir_op_i2i32: LANES d[l] = (uint32_t)S8(A); return true;
        case nir_op_u2f32: LANES d[l] = bitsf((float)(A & 0xffu)); return true;
        case nir_op_i2f32: LANES d[l] = bitsf((float)S8(A)); return true;
        default: return false;
        }
    }
    return false;
}

bool mfcpu_alu_force_reference;

bool mfcpu_alu(const struct mfcpu_ins *in, uint32_t *v, unsigned lanes) {
    if (mfcpu_alu_force_reference) return generic(in, v, lanes);
    uint32_t *d = v + (size_t)in->dst * lanes;
    const uint32_t *a = in->src[0] != ~0u ? v + (size_t)in->src[0] * lanes : NULL;
    const uint32_t *b = in->src[1] != ~0u ? v + (size_t)in->src[1] * lanes : NULL;
    const uint32_t *cc = in->src[2] != ~0u ? v + (size_t)in->src[2] * lanes : NULL;
    const unsigned bits = in->bits, sb = in->sbits[0];
    if (in->comps > 1) return generic(in, v, lanes);
    if (bits == 32 && (sb == 32 || sb == 1)) {
        switch ((nir_op)in->sub) {
        case nir_op_mov: memmove(d, a, lanes * 4); return true;
        case nir_op_fadd: LANES d[l] = bitsf(FA + FB); return true;
        case nir_op_fsub: LANES d[l] = bitsf(FA - FB); return true;
        case nir_op_fmul: LANES d[l] = bitsf(FA * FB); return true;
        case nir_op_ffma: LANES d[l] = bitsf(fmaf(FA, FB, FC)); return true;
        case nir_op_flrp: LANES d[l] = bitsf(FA * (1.0f - FC) + FB * FC); return true;
        case nir_op_fneg: LANES d[l] = A ^ 0x80000000u; return true;
        case nir_op_fabs: LANES d[l] = A & 0x7fffffffu; return true;
        case nir_op_fsat: LANES { const float x = FA; d[l] = bitsf(x > 0.0f ? (x < 1.0f ? x : 1.0f) : 0.0f); } return true;
        case nir_op_fmin: LANES d[l] = bitsf(fminf(FA, FB)); return true;
        case nir_op_fmax: LANES d[l] = bitsf(fmaxf(FA, FB)); return true;
        case nir_op_frcp: LANES d[l] = bitsf(1.0f / FA); return true;
        case nir_op_frsq: LANES d[l] = bitsf(1.0f / sqrtf(FA)); return true;
        case nir_op_fsqrt: LANES d[l] = bitsf(sqrtf(FA)); return true;
        case nir_op_fdiv: LANES d[l] = bitsf(FA / FB); return true;
        case nir_op_ffloor: LANES d[l] = bitsf(floorf(FA)); return true;
        case nir_op_fceil: LANES d[l] = bitsf(ceilf(FA)); return true;
        case nir_op_ftrunc: LANES d[l] = bitsf(truncf(FA)); return true;
        case nir_op_ffract: LANES d[l] = bitsf(FA - floorf(FA)); return true;
        case nir_op_fround_even: LANES d[l] = bitsf(rintf(FA)); return true;
        case nir_op_fexp2: LANES d[l] = bitsf(exp2f(FA)); return true;
        case nir_op_flog2: LANES d[l] = bitsf(log2f(FA)); return true;
        case nir_op_fsin: LANES d[l] = bitsf(sinf(FA)); return true;
        case nir_op_fcos: LANES d[l] = bitsf(cosf(FA)); return true;
        case nir_op_iadd: LANES d[l] = A + B; return true;
        case nir_op_isub: LANES d[l] = A - B; return true;
        case nir_op_ineg: LANES d[l] = 0u - A; return true;
        case nir_op_imul: LANES d[l] = A * B; return true;
        case nir_op_ishl: LANES d[l] = A << (B & 31); return true;
        case nir_op_ishr: LANES d[l] = (uint32_t)((int32_t)A >> (B & 31)); return true;
        case nir_op_ushr: LANES d[l] = A >> (B & 31); return true;
        case nir_op_iand: LANES d[l] = A & B; return true;
        case nir_op_ior: LANES d[l] = A | B; return true;
        case nir_op_ixor: LANES d[l] = A ^ B; return true;
        case nir_op_inot: LANES d[l] = ~A; return true;
        case nir_op_imin: LANES d[l] = (int32_t)A < (int32_t)B ? A : B; return true;
        case nir_op_imax: LANES d[l] = (int32_t)A > (int32_t)B ? A : B; return true;
        case nir_op_umin: LANES d[l] = A < B ? A : B; return true;
        case nir_op_umax: LANES d[l] = A > B ? A : B; return true;
        case nir_op_iabs: LANES d[l] = (int32_t)A < 0 ? 0u - A : A; return true;
        case nir_op_udiv: LANES d[l] = B ? A / B : 0u; return true;
        case nir_op_umod: LANES d[l] = B ? A % B : 0u; return true;
        case nir_op_idiv: LANES d[l] = B && !(A == 0x80000000u && B == ~0u) ? (uint32_t)((int32_t)A / (int32_t)B) : 0u; return true;
        case nir_op_bcsel: LANES d[l] = A ? B : C; return true;
        case nir_op_b2f32: LANES d[l] = A ? 0x3f800000u : 0u; return true;
        case nir_op_b2i32: LANES d[l] = A ? 1u : 0u; return true;
        case nir_op_f2i32: LANES d[l] = (uint32_t)f2i(FA); return true;
        case nir_op_f2u32: LANES d[l] = f2u(FA); return true;
        case nir_op_i2f32: LANES d[l] = bitsf((float)(int32_t)A); return true;
        case nir_op_u2f32: LANES d[l] = bitsf((float)A); return true;
        case nir_op_fdot2: LANES d[l] = bitsf(fbits(a[l]) * fbits(b[l]) + fbits(a[lanes + l]) * fbits(b[lanes + l])); return true;
        case nir_op_fdot3: LANES d[l] = bitsf(fbits(a[l]) * fbits(b[l]) + fbits(a[lanes + l]) * fbits(b[lanes + l]) + fbits(a[2 * lanes + l]) * fbits(b[2 * lanes + l])); return true;
        case nir_op_fdot4: LANES d[l] = bitsf(fbits(a[l]) * fbits(b[l]) + fbits(a[lanes + l]) * fbits(b[lanes + l]) + fbits(a[2 * lanes + l]) * fbits(b[2 * lanes + l]) + fbits(a[3 * lanes + l]) * fbits(b[3 * lanes + l])); return true;
        default: break;
        }
    } else if (bits == 1 && sb == 32) {
        switch ((nir_op)in->sub) {
        case nir_op_flt: LANES d[l] = FA < FB; return true;
        case nir_op_fge: LANES d[l] = FA >= FB; return true;
        case nir_op_feq: LANES d[l] = FA == FB; return true;
        case nir_op_fneu: LANES d[l] = FA != FB; return true;
        case nir_op_ieq: LANES d[l] = A == B; return true;
        case nir_op_ine: LANES d[l] = A != B; return true;
        case nir_op_ilt: LANES d[l] = (int32_t)A < (int32_t)B; return true;
        case nir_op_ige: LANES d[l] = (int32_t)A >= (int32_t)B; return true;
        case nir_op_ult: LANES d[l] = A < B; return true;
        case nir_op_uge: LANES d[l] = A >= B; return true;
        default: break;
        }
    } else if (bits == 1 && sb == 1) {
        switch ((nir_op)in->sub) {
        case nir_op_mov: memmove(d, a, lanes * 4); return true;
        case nir_op_iand: LANES d[l] = A & B; return true;
        case nir_op_ior: LANES d[l] = A | B; return true;
        case nir_op_ixor: LANES d[l] = A ^ B; return true;
        case nir_op_inot: LANES d[l] = A ^ 1u; return true;
        case nir_op_ieq: LANES d[l] = A == B; return true;
        case nir_op_ine: LANES d[l] = A != B; return true;
        case nir_op_bcsel: LANES d[l] = A ? B : C; return true;
        default: break;
        }
    } else if (bits == 1 && sb == 16) {
        switch ((nir_op)in->sub) {
        case nir_op_flt: LANES d[l] = HA < HB; return true;
        case nir_op_fge: LANES d[l] = HA >= HB; return true;
        case nir_op_feq: LANES d[l] = HA == HB; return true;
        case nir_op_fneu: LANES d[l] = HA != HB; return true;
        case nir_op_ieq: LANES d[l] = (A & 0xffff) == (B & 0xffff); return true;
        case nir_op_ine: LANES d[l] = (A & 0xffff) != (B & 0xffff); return true;
        default: break;
        }
    } else if (bits == 16 && (sb == 16 || sb == 1)) {
        switch ((nir_op)in->sub) {
        case nir_op_mov: memmove(d, a, lanes * 4); return true;
        case nir_op_fadd: LANES d[l] = mfcpu_float_to_half(HA + HB); return true;
        case nir_op_fsub: LANES d[l] = mfcpu_float_to_half(HA - HB); return true;
        case nir_op_fmul: LANES d[l] = mfcpu_float_to_half(HA * HB); return true;
        case nir_op_ffma: LANES d[l] = mfcpu_float_to_half(fmaf(HA, HB, HC)); return true;
        case nir_op_flrp: LANES d[l] = mfcpu_float_to_half(HA * (1.0f - HC) + HB * HC); return true;
        case nir_op_fneg: LANES d[l] = (A ^ 0x8000u) & 0xffffu; return true;
        case nir_op_fabs: LANES d[l] = A & 0x7fffu; return true;
        case nir_op_fsat: LANES { const float x = HA; d[l] = mfcpu_float_to_half(x > 0.0f ? (x < 1.0f ? x : 1.0f) : 0.0f); } return true;
        case nir_op_fmin: LANES d[l] = mfcpu_float_to_half(fminf(HA, HB)); return true;
        case nir_op_fmax: LANES d[l] = mfcpu_float_to_half(fmaxf(HA, HB)); return true;
        case nir_op_fdiv: LANES d[l] = mfcpu_float_to_half(HA / HB); return true;
        case nir_op_frcp: LANES d[l] = mfcpu_float_to_half(1.0f / HA); return true;
        case nir_op_frsq: LANES d[l] = mfcpu_float_to_half(1.0f / sqrtf(HA)); return true;
        case nir_op_fsqrt: LANES d[l] = mfcpu_float_to_half(sqrtf(HA)); return true;
        case nir_op_ffloor: LANES d[l] = mfcpu_float_to_half(floorf(HA)); return true;
        case nir_op_iadd: LANES d[l] = (A + B) & 0xffffu; return true;
        case nir_op_isub: LANES d[l] = (A - B) & 0xffffu; return true;
        case nir_op_imul: LANES d[l] = (A * B) & 0xffffu; return true;
        case nir_op_iand: LANES d[l] = A & B & 0xffffu; return true;
        case nir_op_ior: LANES d[l] = (A | B) & 0xffffu; return true;
        case nir_op_ishl: LANES d[l] = (A << (B & 15)) & 0xffffu; return true;
        case nir_op_ushr: LANES d[l] = (A & 0xffffu) >> (B & 15); return true;
        case nir_op_bcsel: LANES d[l] = A ? B : C; return true;
        default: break;
        }
    } else if (bits == 32 && sb == 16) {
        switch ((nir_op)in->sub) {
        case nir_op_f2f32: LANES d[l] = bitsf(HA); return true;
        case nir_op_u2u32: LANES d[l] = A & 0xffffu; return true;
        case nir_op_i2i32: LANES d[l] = (uint32_t)(int32_t)(int16_t)A; return true;
        default: break;
        }
    } else if (bits == 16 && sb == 32) {
        switch ((nir_op)in->sub) {
        case nir_op_f2f16:
        case nir_op_f2f16_rtne: LANES d[l] = mfcpu_float_to_half(FA); return true;
        case nir_op_u2u16:
        case nir_op_i2i16: LANES d[l] = A & 0xffffu; return true;
        default: break;
        }
    }
    if (narrow(in, d, a, b, cc, lanes)) return true;
    return generic(in, v, lanes);
}
