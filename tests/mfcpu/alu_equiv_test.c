/* alu_equiv_test - every ALU operation mfcpu runs natively against NIR's own constant evaluator
 * (mfcpu_alu_reference), bit for bit, over edge values and random inputs. NaN results only need
 * to be NaN in both. Float-to-integer conversions are compared only inside the destination's
 * range: NIR leaves the rest undefined, mfcpu saturates as Metal does. usage: alu_equiv_test */
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "compiler/nir/nir.h"
#include "mfcpu_internal.h"

#define LANES 16
#define ROUNDS 64

struct opcase {
    nir_op op;
    unsigned bits, sbits; /* the destination and source bit size */
};

static const struct opcase cases[] = {
    {nir_op_flrp, 32, 32}, {nir_op_flrp, 16, 16},
    {nir_op_flog2, 16, 16}, {nir_op_fexp2, 16, 16}, {nir_op_ftrunc, 16, 16}, {nir_op_fceil, 16, 16},
    {nir_op_ffract, 16, 16}, {nir_op_fround_even, 16, 16}, {nir_op_fsin, 16, 16}, {nir_op_fcos, 16, 16},
    {nir_op_umin, 16, 16}, {nir_op_umax, 16, 16}, {nir_op_imin, 16, 16}, {nir_op_imax, 16, 16},
    {nir_op_ineg, 16, 16}, {nir_op_inot, 16, 16}, {nir_op_ixor, 16, 16}, {nir_op_ishr, 16, 16},
    {nir_op_udiv, 16, 16}, {nir_op_umod, 16, 16}, {nir_op_f2u16, 16, 16}, {nir_op_f2i16, 16, 16},
    {nir_op_u2f16, 16, 16}, {nir_op_i2f16, 16, 16},
    {nir_op_u2f16, 16, 32}, {nir_op_i2f16, 16, 32}, {nir_op_f2u16, 16, 32}, {nir_op_f2i16, 16, 32},
    {nir_op_u2f16, 16, 8}, {nir_op_i2f16, 16, 8}, {nir_op_u2u16, 16, 8}, {nir_op_i2i16, 16, 8},
    {nir_op_b2f16, 16, 1}, {nir_op_b2i16, 16, 1},
    {nir_op_ult, 1, 16}, {nir_op_uge, 1, 16}, {nir_op_ilt, 1, 16}, {nir_op_ige, 1, 16},
    {nir_op_ieq, 1, 8}, {nir_op_ine, 1, 8}, {nir_op_ult, 1, 8}, {nir_op_uge, 1, 8}, {nir_op_ilt, 1, 8},
    {nir_op_ige, 1, 8},
    {nir_op_mov, 8, 8}, {nir_op_iand, 8, 8}, {nir_op_ior, 8, 8}, {nir_op_ixor, 8, 8}, {nir_op_iadd, 8, 8},
    {nir_op_isub, 8, 8}, {nir_op_ushr, 8, 8}, {nir_op_ishl, 8, 8},
    {nir_op_u2u8, 8, 32}, {nir_op_i2i8, 8, 32}, {nir_op_u2u8, 8, 16}, {nir_op_i2i8, 8, 16},
    {nir_op_u2f32, 32, 16}, {nir_op_i2f32, 32, 16}, {nir_op_f2u32, 32, 16}, {nir_op_f2i32, 32, 16},
    {nir_op_u2u32, 32, 8}, {nir_op_i2i32, 32, 8}, {nir_op_u2f32, 32, 8}, {nir_op_i2f32, 32, 8},
};

static uint32_t rng = 12345;
static uint32_t next(void) {
    rng = rng * 1664525u + 1013904223u;
    return rng;
}
static float fbits(uint32_t v) {
    float f;
    memcpy(&f, &v, 4);
    return f;
}
static uint32_t bitsf(float f) {
    uint32_t v;
    memcpy(&v, &f, 4);
    return v;
}

/* a source value of 'bits' bits, zero-extended; floats mostly in a useful range */
static uint32_t value(unsigned bits, bool is_float, unsigned round, unsigned lane) {
    static const float edges[] = {0.0f, -0.0f, 1.0f, -1.0f, 0.5f, 2.5f, -2.5f, 65504.0f, 1e-3f, 70000.0f, -70000.0f,
                                  3.0e9f, -3.0e9f, 1e30f};
    const unsigned k = round * LANES + lane;
    if (bits == 1) return next() & 1;
    if (is_float) {
        const float f = k < sizeof(edges) / sizeof(edges[0]) ? edges[k]
                                                             : ((float)(next() % 20001) - 10000.0f) / 997.0f;
        return bits == 16 ? mfcpu_float_to_half(f) : bitsf(f);
    }
    const uint32_t x = next();
    return bits == 8 ? x & 0xffu : bits == 16 ? x & 0xffffu : x;
}

/* whether a float-to-integer source is inside the destination's range (else NIR is undefined) */
static bool in_range(const struct opcase *oc, uint32_t src) {
    const char *n = nir_op_infos[oc->op].name;
    if (strncmp(n, "f2i", 3) && strncmp(n, "f2u", 3)) return true;
    const float f = oc->sbits == 16 ? mfcpu_half_to_float(src) : fbits(src);
    const bool sgn = n[2] == 'i';
    const double lo = sgn ? -ldexp(1.0, (int)oc->bits - 1) : 0.0, hi = sgn ? ldexp(1.0, (int)oc->bits - 1) : ldexp(1.0, (int)oc->bits);
    return f == f && f >= lo && f < hi;
}

static bool is_nan(uint32_t v, unsigned bits) {
    return bits == 16 ? isnan(mfcpu_half_to_float(v)) : bits == 32 ? isnan(fbits(v)) : false;
}

int main(void) {
    glsl_type_singleton_init_or_ref();
    unsigned failures = 0, checked = 0;
    for (size_t c = 0; c < sizeof(cases) / sizeof(cases[0]); c++) {
        const struct opcase *oc = &cases[c];
        const nir_op_info *info = &nir_op_infos[oc->op];
        const bool fin = nir_alu_type_get_base_type(info->input_types[0]) == nir_type_float;
        unsigned bad = 0;
        for (unsigned r = 0; r < ROUNDS; r++) {
            uint32_t native[5 * LANES], ref[5 * LANES];
            struct mfcpu_ins in;
            memset(&in, 0, sizeof(in));
            in.op = MFCPU_OP_ALU;
            in.sub = (uint16_t)oc->op;
            in.bits = (uint8_t)oc->bits;
            in.comps = 1;
            in.dst = 0;
            for (unsigned k = 0; k < 6; k++)
                in.src[k] = ~0u;
            for (unsigned k = 0; k < info->num_inputs; k++) {
                in.src[k] = 1 + k;
                /* bcsel's condition and shift counts keep their own sizes */
                unsigned sb = oc->sbits;
                if (info->input_sizes[k] == 0 && nir_alu_type_get_type_size(info->input_types[k]))
                    sb = nir_alu_type_get_type_size(info->input_types[k]);
                if ((oc->op == nir_op_ishl || oc->op == nir_op_ishr || oc->op == nir_op_ushr) && k == 1) sb = 32;
                in.sbits[k] = (uint8_t)sb;
                const bool kf = nir_alu_type_get_base_type(info->input_types[k]) == nir_type_float;
                for (unsigned l = 0; l < LANES; l++)
                    native[(1 + k) * LANES + l] = value(sb, kf, r, l);
            }
            memcpy(ref, native, sizeof(native));
            mfcpu_alu(&in, native, LANES);
            mfcpu_alu_reference(&in, ref, LANES);
            for (unsigned l = 0; l < LANES; l++) {
                checked++;
                const uint32_t a = native[l], b = ref[l];
                if (!in_range(oc, native[LANES + l])) continue;
                if (a == b || (is_nan(a, oc->bits) && is_nan(b, oc->bits))) continue;
                if (bad++ < 3)
                    printf("  %s %u<-%u lane %u: native %08x, NIR %08x (src %08x %08x %08x)\n", info->name, oc->bits,
                           oc->sbits, l, a, b, native[LANES + l], native[2 * LANES + l], native[3 * LANES + l]);
            }
        }
        (void)fin;
        if (bad) {
            printf("FAIL %s %u from %u: %u lanes differ\n", info->name, oc->bits, oc->sbits, bad);
            failures++;
        }
    }
    printf("%u operations, %u lanes checked\n", (unsigned)(sizeof(cases) / sizeof(cases[0])), checked);
    printf("%s\n", failures ? "FAILED" : "ALL PASS");
    glsl_type_singleton_decref();
    return failures ? 1 : 0;
}
