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

static bool generic(const struct mfcpu_ins *in, uint32_t *v, unsigned lanes) {
    const nir_op_info *info = &nir_op_infos[in->sub];
    unsigned bit_size = in->bits;
    for (unsigned k = 0; k < info->num_inputs; k++)
        if (!info->input_sizes[k]) bit_size = in->sbits[k];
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

bool mfcpu_alu(const struct mfcpu_ins *in, uint32_t *v, unsigned lanes) {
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
    return generic(in, v, lanes);
}
