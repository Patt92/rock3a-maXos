/* mfcpu_exec.c - the lane-batched interpreter (see mfcpu.h).
 *
 * Control flow runs with per-lane activity bytes. IF narrows the active lanes to those whose
 * condition holds (then) and the rest (else); a loop keeps its lanes iterating until each has
 * left through BREAK; CONTINUE parks lanes until the end of the iteration; HALT ends a lane.
 * ALU instructions compute every lane (cheap, and their results in inactive lanes are never
 * read, because every value that crosses a branch or loop merge is a register written with
 * MOVM under the mask). Memory writes, outputs and atomics are done for active lanes only, and
 * every memory access is bounds-checked, since inactive lanes may hold any address. */
#include "mfcpu_internal.h"

#include <math.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "compiler/nir/nir.h"

#define MAX_ITERATIONS (1u << 22)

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

struct mfcpu_frame {
    uint8_t loop;
    uint32_t start;
    uint8_t *saved, *other, *brk, *cont;
};

#define run mfcpu_run
#define frame mfcpu_frame
#define fault mfcpu_fault
#define quad_ddx mfcpu_quad_ddx
#define quad_ddy mfcpu_quad_ddy

bool mfcpu_fault(struct run *r, const char *fmt, ...) {
    if (!r->failed && r->e->err && r->e->err_size) {
        va_list ap;
        va_start(ap, fmt);
        vsnprintf(r->e->err, r->e->err_size, fmt, ap);
        va_end(ap);
    }
    r->failed = true;
    return false;
}

#define slot mfcpu_slot

static bool any(const uint8_t *m, unsigned n) {
    for (unsigned l = 0; l < n; l++)
        if (m[l]) return true;
    return false;
}

static inline uint32_t load_bits(const uint8_t *p, unsigned bits) {
    switch (bits) {
    case 8: return p[0];
    case 16: { uint16_t x; memcpy(&x, p, 2); return x; }
    default: { uint32_t x; memcpy(&x, p, 4); return x; }
    }
}
static inline void store_bits(uint8_t *p, unsigned bits, uint32_t x) {
    switch (bits) {
    case 8: p[0] = (uint8_t)x; break;
    case 16: { const uint16_t y = (uint16_t)x; memcpy(p, &y, 2); break; }
    default: memcpy(p, &x, 4); break;
    }
}

/* Converts between the 32-bit IO lane arrays and a value of the given NIR type. */
static inline uint32_t io_in(uint32_t x, unsigned type) {
    const unsigned size = nir_alu_type_get_type_size(type);
    if (size != 16) return x;
    return nir_alu_type_get_base_type(type) == nir_type_float ? mfcpu_float_to_half(fbits(x)) : x & 0xffffu;
}
static inline uint32_t io_out(uint32_t x, unsigned type) {
    const unsigned size = nir_alu_type_get_type_size(type), base = nir_alu_type_get_base_type(type);
    if (size == 16) {
        if (base == nir_type_float) return bitsf(mfcpu_half_to_float(x));
        if (base == nir_type_int) return (uint32_t)(int32_t)(int16_t)x;
        return x & 0xffffu;
    }
    if (size == 1) return x ? ~0u : 0u;
    return x;
}

static uint32_t atomic32(uint32_t *p, unsigned op, uint32_t data, uint32_t data2) {
    switch ((nir_atomic_op)op) {
    case nir_atomic_op_iadd: return __atomic_fetch_add(p, data, __ATOMIC_RELAXED);
    case nir_atomic_op_iand: return __atomic_fetch_and(p, data, __ATOMIC_RELAXED);
    case nir_atomic_op_ior: return __atomic_fetch_or(p, data, __ATOMIC_RELAXED);
    case nir_atomic_op_ixor: return __atomic_fetch_xor(p, data, __ATOMIC_RELAXED);
    case nir_atomic_op_xchg: return __atomic_exchange_n(p, data, __ATOMIC_RELAXED);
    case nir_atomic_op_cmpxchg: {
        uint32_t expected = data;
        __atomic_compare_exchange_n(p, &expected, data2, false, __ATOMIC_RELAXED, __ATOMIC_RELAXED);
        return expected;
    }
    default: break;
    }
    uint32_t old = __atomic_load_n(p, __ATOMIC_RELAXED), next;
    do {
        switch ((nir_atomic_op)op) {
        case nir_atomic_op_imin: next = (int32_t)data < (int32_t)old ? data : old; break;
        case nir_atomic_op_imax: next = (int32_t)data > (int32_t)old ? data : old; break;
        case nir_atomic_op_umin: next = data < old ? data : old; break;
        case nir_atomic_op_umax: next = data > old ? data : old; break;
        case nir_atomic_op_fadd: next = bitsf(fbits(old) + fbits(data)); break;
        case nir_atomic_op_fmin: next = bitsf(fminf(fbits(old), fbits(data))); break;
        case nir_atomic_op_fmax: next = bitsf(fmaxf(fbits(old), fbits(data))); break;
        case nir_atomic_op_inc_wrap: next = old >= data ? 0 : old + 1; break;
        case nir_atomic_op_dec_wrap: next = (old == 0 || old > data) ? data : old - 1; break;
        default: next = old; break;
        }
    } while (!__atomic_compare_exchange_n(p, &old, next, true, __ATOMIC_RELAXED, __ATOMIC_RELAXED));
    return old;
}

/* Derivatives within each 2x2 quad: lanes 4q + (0,1,2,3) = (0,0) (1,0) (0,1) (1,1). */
float quad_ddx(const uint32_t *a, unsigned l, bool coarse, bool half) {
    const unsigned q = l & ~3u, row = coarse ? 0 : (l & 2u);
    const float x0 = half ? mfcpu_half_to_float(a[q + row]) : fbits(a[q + row]);
    const float x1 = half ? mfcpu_half_to_float(a[q + row + 1]) : fbits(a[q + row + 1]);
    return x1 - x0;
}
float quad_ddy(const uint32_t *a, unsigned l, bool coarse, bool half) {
    const unsigned q = l & ~3u, col = coarse ? 0 : (l & 1u);
    const float y0 = half ? mfcpu_half_to_float(a[q + col]) : fbits(a[q + col]);
    const float y1 = half ? mfcpu_half_to_float(a[q + 2 + col]) : fbits(a[q + 2 + col]);
    return y1 - y0;
}

static const struct mfcpu_buf *buffer(struct run *r, uint32_t index) {
    return index < MFCPU_MAX_BUFFERS && r->e->buffers ? &r->e->buffers[index] : NULL;
}


static bool sysval(struct run *r, const struct mfcpu_ins *in, const unsigned *sv, unsigned n) {
    for (unsigned c = 0; c < in->comps; c++) {
        uint32_t *d = slot(r, in->dst + c);
        const uint32_t *s = c < n ? r->e->sv[sv[c]] : NULL;
        if (s)
            memcpy(d, s, r->lanes * 4);
        else
            memset(d, 0, r->lanes * 4);
        if (in->bits == 16)
            for (unsigned l = 0; l < r->lanes; l++)
                d[l] &= 0xffffu;
    }
    return true;
}

static bool uniform3(struct run *r, const struct mfcpu_ins *in, const uint32_t v3[3]) {
    for (unsigned c = 0; c < in->comps && c < 3; c++) {
        uint32_t *d = slot(r, in->dst + c);
        for (unsigned l = 0; l < r->lanes; l++)
            d[l] = v3[c];
    }
    return true;
}

static bool intrinsic(struct run *r, const struct mfcpu_ins *in) {
    const unsigned lanes = r->lanes;
    struct mfcpu_env *e = r->e;
    const uint8_t *act = r->act;
    switch ((nir_intrinsic_op)in->sub) {
    case nir_intrinsic_load_ubo:
    case nir_intrinsic_load_ssbo: {
        const uint32_t *idx = slot(r, in->src[0]), *off = slot(r, in->src[1]);
        const unsigned size = in->bits / 8 ? in->bits / 8 : 1;
        for (unsigned c = 0; c < in->comps; c++) {
            uint32_t *d = slot(r, in->dst + c);
            for (unsigned l = 0; l < lanes; l++) {
                const struct mfcpu_buf *b = buffer(r, idx[l]);
                const uint64_t o = (uint64_t)off[l] + c * size;
                d[l] = b && b->p && o + size <= b->size ? load_bits(b->p + o, in->bits) : 0u;
            }
        }
        return true;
    }
    case nir_intrinsic_store_ssbo: {
        const unsigned size = in->bits / 8, mask = in->imm[2] ? in->imm[2] : 1u;
        const uint32_t *idx = slot(r, in->src[1]), *off = slot(r, in->src[2]);
        for (unsigned c = 0; c < in->comps; c++) {
            if (!(mask & (1u << c))) continue;
            const uint32_t *val = slot(r, in->src[0] + c);
            for (unsigned l = 0; l < lanes; l++) {
                if (!act[l]) continue;
                const struct mfcpu_buf *b = buffer(r, idx[l]);
                const uint64_t o = (uint64_t)off[l] + c * size;
                if (b && b->p && o + size <= b->size) store_bits(b->p + o, in->bits, val[l]);
            }
        }
        return true;
    }
    case nir_intrinsic_ssbo_atomic:
    case nir_intrinsic_ssbo_atomic_swap: {
        if (in->bits != 32) return fault(r, "CPU: %u-bit buffer atomic", in->bits);
        const uint32_t *idx = slot(r, in->src[0]), *off = slot(r, in->src[1]), *data = slot(r, in->src[2]);
        const uint32_t *data2 = in->src[3] != ~0u ? slot(r, in->src[3]) : NULL;
        uint32_t *d = slot(r, in->dst);
        for (unsigned l = 0; l < lanes; l++) {
            if (!act[l]) continue;
            const struct mfcpu_buf *b = buffer(r, idx[l]);
            d[l] = 0;
            if (b && b->p && (uint64_t)off[l] + 4 <= b->size && !(off[l] & 3))
                d[l] = atomic32((uint32_t *)(b->p + off[l]), in->imm[3], data[l], data2 ? data2[l] : 0);
        }
        return true;
    }
    case nir_intrinsic_load_shared:
    case nir_intrinsic_load_scratch: {
        const bool shared = in->sub == nir_intrinsic_load_shared;
        const uint32_t *off = slot(r, in->src[0]);
        const unsigned size = in->bits / 8 ? in->bits / 8 : 1;
        const uint32_t limit = shared ? e->shared_size : r->p->scratch_bytes;
        for (unsigned c = 0; c < in->comps; c++) {
            uint32_t *d = slot(r, in->dst + c);
            for (unsigned l = 0; l < lanes; l++) {
                const uint64_t o = (uint64_t)off[l] + in->imm[0] + c * size;
                const uint8_t *base = shared ? e->shared : e->scratch + (size_t)l * r->p->scratch_bytes;
                d[l] = base && o + size <= limit ? load_bits(base + o, in->bits) : 0u;
            }
        }
        return true;
    }
    case nir_intrinsic_store_shared:
    case nir_intrinsic_store_scratch: {
        const bool shared = in->sub == nir_intrinsic_store_shared;
        const uint32_t *off = slot(r, in->src[1]);
        const unsigned size = in->bits / 8, mask = in->imm[2] ? in->imm[2] : 1u;
        const uint32_t limit = shared ? e->shared_size : r->p->scratch_bytes;
        for (unsigned c = 0; c < in->comps; c++) {
            if (!(mask & (1u << c))) continue;
            const uint32_t *val = slot(r, in->src[0] + c);
            for (unsigned l = 0; l < lanes; l++) {
                if (!act[l]) continue;
                const uint64_t o = (uint64_t)off[l] + in->imm[0] + c * size;
                uint8_t *base = shared ? e->shared : e->scratch + (size_t)l * r->p->scratch_bytes;
                if (base && o + size <= limit) store_bits(base + o, in->bits, val[l]);
            }
        }
        return true;
    }
    case nir_intrinsic_shared_atomic:
    case nir_intrinsic_shared_atomic_swap: {
        if (in->bits != 32) return fault(r, "CPU: %u-bit threadgroup atomic", in->bits);
        const uint32_t *off = slot(r, in->src[0]), *data = slot(r, in->src[1]);
        const uint32_t *data2 = in->src[2] != ~0u ? slot(r, in->src[2]) : NULL;
        uint32_t *d = slot(r, in->dst);
        for (unsigned l = 0; l < lanes; l++) {
            if (!act[l]) continue;
            const uint64_t o = (uint64_t)off[l] + in->imm[0];
            d[l] = 0;
            if (e->shared && o + 4 <= e->shared_size && !(o & 3))
                d[l] = atomic32((uint32_t *)(e->shared + o), in->imm[3], data[l], data2 ? data2[l] : 0);
        }
        return true;
    }
    case nir_intrinsic_load_input:
    case nir_intrinsic_load_interpolated_input:
        for (unsigned c = 0; c < in->comps; c++) {
            uint32_t *d = slot(r, in->dst + c);
            const unsigned comp = in->imm[1] + c;
            const uint32_t *s = comp < 4 ? e->inputs[in->imm[0]][comp] : NULL;
            for (unsigned l = 0; l < lanes; l++)
                d[l] = s ? io_in(s[l], in->imm[3]) : 0u;
        }
        return true;
    case nir_intrinsic_store_output: {
        const unsigned mask = in->imm[2] ? in->imm[2] : 1u;
        for (unsigned c = 0; c < in->comps; c++) {
            const unsigned comp = in->imm[1] + c;
            uint32_t *d = comp < 4 ? e->outputs[in->imm[0]][comp] : NULL;
            if (!d || !(mask & (1u << c))) continue;
            const uint32_t *val = slot(r, in->src[0] + c);
            for (unsigned l = 0; l < lanes; l++)
                if (act[l]) d[l] = io_out(val[l], in->imm[3]);
        }
        return true;
    }
    case nir_intrinsic_load_vertex_id:
    case nir_intrinsic_load_vertex_id_zero_base: { const unsigned s[] = {MFCPU_SV_VERTEX_ID}; return sysval(r, in, s, 1); }
    case nir_intrinsic_load_instance_id: { const unsigned s[] = {MFCPU_SV_INSTANCE_ID}; return sysval(r, in, s, 1); }
    case nir_intrinsic_load_base_instance: { const unsigned s[] = {MFCPU_SV_BASE_INSTANCE}; return sysval(r, in, s, 1); }
    case nir_intrinsic_load_base_vertex:
    case nir_intrinsic_load_first_vertex: { const unsigned s[] = {MFCPU_SV_BASE_VERTEX}; return sysval(r, in, s, 1); }
    case nir_intrinsic_load_front_face: { const unsigned s[] = {MFCPU_SV_FRONT_FACE}; return sysval(r, in, s, 1); }
    case nir_intrinsic_load_sample_id: { const unsigned s[] = {MFCPU_SV_SAMPLE_ID}; return sysval(r, in, s, 1); }
    case nir_intrinsic_load_layer_id: { const unsigned s[] = {MFCPU_SV_LAYER}; return sysval(r, in, s, 1); }
    case nir_intrinsic_load_frag_coord: {
        const unsigned s[] = {MFCPU_SV_FRAG_X, MFCPU_SV_FRAG_Y, MFCPU_SV_FRAG_Z, MFCPU_SV_FRAG_W};
        return sysval(r, in, s, 4);
    }
    case nir_intrinsic_load_point_coord: { const unsigned s[] = {MFCPU_SV_POINT_X, MFCPU_SV_POINT_Y}; return sysval(r, in, s, 2); }
    case nir_intrinsic_load_local_invocation_id: {
        const unsigned s[] = {MFCPU_SV_LOCAL_X, MFCPU_SV_LOCAL_Y, MFCPU_SV_LOCAL_Z};
        return sysval(r, in, s, 3);
    }
    case nir_intrinsic_load_local_invocation_index: { const unsigned s[] = {MFCPU_SV_LOCAL_INDEX}; return sysval(r, in, s, 1); }
    case nir_intrinsic_load_global_invocation_id: {
        const unsigned s[] = {MFCPU_SV_GLOBAL_X, MFCPU_SV_GLOBAL_Y, MFCPU_SV_GLOBAL_Z};
        return sysval(r, in, s, 3);
    }
    case nir_intrinsic_load_workgroup_id: return uniform3(r, in, e->workgroup_id);
    case nir_intrinsic_load_workgroup_size: return uniform3(r, in, e->workgroup_size);
    case nir_intrinsic_load_num_workgroups: return uniform3(r, in, e->num_workgroups);
    case nir_intrinsic_load_subgroup_size: {
        uint32_t *d = slot(r, in->dst);
        for (unsigned l = 0; l < lanes; l++)
            d[l] = lanes;
        return true;
    }
    case nir_intrinsic_load_helper_invocation: {
        uint32_t *d = slot(r, in->dst);
        for (unsigned l = 0; l < lanes; l++)
            d[l] = r->demoted[l];
        return true;
    }
    case nir_intrinsic_barrier:
        return true; /* the batch is the whole threadgroup: every lane got here */
    case nir_intrinsic_demote:
    case nir_intrinsic_demote_if:
    case nir_intrinsic_terminate:
    case nir_intrinsic_terminate_if: {
        const bool cond = in->sub == nir_intrinsic_demote_if || in->sub == nir_intrinsic_terminate_if;
        const bool term = in->sub == nir_intrinsic_terminate || in->sub == nir_intrinsic_terminate_if;
        const uint32_t *c = cond ? slot(r, in->src[0]) : NULL;
        for (unsigned l = 0; l < lanes; l++) {
            if (!r->act[l] || (c && !c[l])) continue;
            r->demoted[l] = 1;
            if (term) {
                r->halted[l] = 1;
                r->act[l] = 0;
            }
        }
        return true;
    }
    case nir_intrinsic_ddx:
    case nir_intrinsic_ddx_fine:
    case nir_intrinsic_ddx_coarse:
    case nir_intrinsic_ddy:
    case nir_intrinsic_ddy_fine:
    case nir_intrinsic_ddy_coarse: {
        const bool y = in->sub == nir_intrinsic_ddy || in->sub == nir_intrinsic_ddy_fine ||
                       in->sub == nir_intrinsic_ddy_coarse;
        const bool coarse = in->sub == nir_intrinsic_ddx_coarse || in->sub == nir_intrinsic_ddy_coarse;
        const bool half = in->bits == 16;
        for (unsigned c = 0; c < in->comps; c++) {
            const uint32_t *a = slot(r, in->src[0] + c);
            uint32_t *d = slot(r, in->dst + c);
            if (r->p->stage != MESA_SHADER_FRAGMENT || lanes % 4) {
                memset(d, 0, lanes * 4);
                continue;
            }
            for (unsigned l = 0; l < lanes; l++) {
                const float v = y ? quad_ddy(a, l, coarse, half) : quad_ddx(a, l, coarse, half);
                d[l] = half ? mfcpu_float_to_half(v) : bitsf(v);
            }
        }
        return true;
    }
    case nir_intrinsic_load_tlb_color_brcm: {
        const uint32_t *rt = slot(r, in->src[0]);
        uint32_t *d = slot(r, in->dst);
        for (unsigned l = 0; l < lanes; l++) {
            const unsigned k = rt[l] * 4 + in->imm[1];
            d[l] = k < MFRP_MAX_RTS * 4 && e->fb[k] ? e->fb[k][l] : 0u;
        }
        return true;
    }
    case nir_intrinsic_image_load:
    case nir_intrinsic_image_store:
    case nir_intrinsic_image_size:
    case nir_intrinsic_image_levels:
    case nir_intrinsic_image_samples:
    case nir_intrinsic_image_atomic:
    case nir_intrinsic_image_atomic_swap:
        return mfcpu_exec_image(r, in);
    default:
        return fault(r, "CPU: intrinsic %s not implemented", nir_intrinsic_infos[in->sub].name);
    }
}

bool mfcpu_run(const struct mfcpu_prog *p, struct mfcpu_env *e) {
    const unsigned lanes = e->lanes;
    if (!lanes || lanes > MFCPU_MAX_LANES || !e->vals || !e->active) return false;
    struct run r = {.p = p, .e = e, .v = e->vals, .lanes = lanes};
    const size_t depth = p->max_depth + 1;
    const bool own = !e->work;
    uint8_t *masks = own ? calloc(1, mfcpu_work_bytes(p, lanes)) : e->work;
    if (!masks) return fault(&r, "CPU: out of memory");
    struct frame *stack = (struct frame *)masks;
    masks += depth * sizeof(*stack);
    memset(masks, 0, 3 * (size_t)lanes);
    r.act = masks;
    r.halted = masks + lanes;
    r.demoted = masks + 2 * lanes;
    for (size_t k = 0; k < depth; k++) {
        uint8_t *m = masks + (3 + k * 4) * (size_t)lanes;
        stack[k].saved = m;
        stack[k].other = m + lanes;
        stack[k].brk = m + 2 * (size_t)lanes;
        stack[k].cont = m + 3 * (size_t)lanes;
    }
    r.stack = stack;
    memcpy(r.act, e->active, lanes);
    for (uint32_t k = 0; k < p->consts; k++) {
        uint32_t *d = slot(&r, p->const_slot[k]);
        const uint32_t x = p->const_value[k];
        for (unsigned l = 0; l < lanes; l++)
            d[l] = x;
    }
    uint64_t iterations = 0;
    struct frame *loop = NULL;
    for (uint32_t pc = 0; pc < p->count && !r.failed;) {
        const struct mfcpu_ins *in = &p->code[pc];
        switch (in->op) {
        case MFCPU_OP_ALU:
            mfcpu_alu(in, r.v, lanes);
            pc++;
            break;
        case MFCPU_OP_MOVM: {
            uint32_t *d = slot(&r, in->dst);
            const uint32_t *s = slot(&r, in->src[0]);
            for (unsigned l = 0; l < lanes; l++)
                if (r.act[l]) d[l] = s[l];
            pc++;
            break;
        }
        case MFCPU_OP_INTR:
            intrinsic(&r, in);
            pc++;
            break;
        case MFCPU_OP_TEX:
            mfcpu_exec_tex(&r, in);
            pc++;
            break;
        case MFCPU_OP_IF: {
            struct frame *f = &stack[r.depth++];
            f->loop = 0;
            const uint32_t *c = slot(&r, in->src[0]);
            for (unsigned l = 0; l < lanes; l++) {
                f->saved[l] = r.act[l];
                f->other[l] = r.act[l] && !c[l];
                r.act[l] = r.act[l] && c[l];
            }
            pc = any(r.act, lanes) ? pc + 1 : in->imm[0];
            break;
        }
        case MFCPU_OP_ELSE: {
            struct frame *f = &stack[r.depth - 1];
            memcpy(r.act, f->other, lanes);
            pc = any(r.act, lanes) ? pc + 1 : in->imm[1];
            break;
        }
        case MFCPU_OP_ENDIF: {
            struct frame *f = &stack[--r.depth];
            for (unsigned l = 0; l < lanes; l++)
                r.act[l] = f->saved[l] && !r.halted[l] && !(loop && (loop->brk[l] || loop->cont[l]));
            pc++;
            break;
        }
        case MFCPU_OP_LOOP: {
            struct frame *f = &stack[r.depth++];
            f->loop = 1;
            f->start = pc;
            memcpy(f->saved, r.act, lanes);
            memset(f->brk, 0, lanes);
            memset(f->cont, 0, lanes);
            loop = f;
            pc++;
            break;
        }
        case MFCPU_OP_BREAK:
        case MFCPU_OP_CONTINUE:
            if (!loop) {
                fault(&r, "CPU: %s outside a loop", in->op == MFCPU_OP_BREAK ? "break" : "continue");
                break;
            }
            for (unsigned l = 0; l < lanes; l++)
                if (r.act[l]) {
                    (in->op == MFCPU_OP_BREAK ? loop->brk : loop->cont)[l] = 1;
                    r.act[l] = 0;
                }
            pc++;
            break;
        case MFCPU_OP_ENDLOOP: {
            for (unsigned l = 0; l < lanes; l++) {
                r.act[l] = (r.act[l] || loop->cont[l]) && !r.halted[l];
                loop->cont[l] = 0;
            }
            if (any(r.act, lanes)) {
                if (++iterations > MAX_ITERATIONS) {
                    fault(&r, "CPU: loop in %s did not end after %u iterations", p->name, MAX_ITERATIONS);
                    break;
                }
                pc = loop->start + 1;
                break;
            }
            for (unsigned l = 0; l < lanes; l++)
                r.act[l] = loop->brk[l] && !r.halted[l];
            r.depth--;
            loop = NULL;
            for (int k = (int)r.depth - 1; k >= 0; k--)
                if (stack[k].loop) {
                    loop = &stack[k];
                    break;
                }
            pc++;
            break;
        }
        case MFCPU_OP_HALT:
            for (unsigned l = 0; l < lanes; l++)
                if (r.act[l]) {
                    r.halted[l] = 1;
                    r.demoted[l] = 1;
                    r.act[l] = 0;
                }
            pc++;
            break;
        case MFCPU_OP_END:
            pc = p->count;
            break;
        default:
            fault(&r, "CPU: bad instruction %u", in->op);
            break;
        }
    }
    for (unsigned l = 0; l < lanes; l++)
        e->active[l] = e->active[l] && !r.halted[l] && !r.demoted[l];
    if (own) free(stack);
    return !r.failed;
}

size_t mfcpu_work_bytes(const struct mfcpu_prog *p, unsigned lanes) {
    const size_t depth = p->max_depth + 1;
    return depth * sizeof(struct frame) + (size_t)lanes * (3 + depth * 4);
}
