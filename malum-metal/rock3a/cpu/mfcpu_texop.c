/* mfcpu_texop.c - NIR texture instructions and image intrinsics over a lane batch (mfcpu.h). */
#include "mfcpu_internal.h"

#include <math.h>
#include <string.h>

#include "compiler/glsl_types.h"
#include "compiler/nir/nir.h"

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

static uint32_t lane_value(struct mfcpu_run *r, uint32_t s, unsigned comp, unsigned l) {
    return s == ~0u ? 0u : mfcpu_slot(r, s + comp)[l];
}

static const struct mfcpu_image *image_at(struct mfcpu_run *r, uint32_t index) {
    return index < MFCS_MAX_TEXTURES && r->e->images ? &r->e->images[index] : NULL;
}

/* Result components as the instruction's destination holds them. */
static void store_result(struct mfcpu_run *r, const struct mfcpu_ins *in, unsigned l, const uint32_t v[4], bool f) {
    for (unsigned c = 0; c < in->comps && c < 4; c++) {
        uint32_t x = v[c];
        if (in->bits == 16) x = f ? mfcpu_float_to_half(fbits(x)) : x & 0xffffu;
        mfcpu_slot(r, in->dst + c)[l] = x;
    }
}

static unsigned level_size(uint32_t size, unsigned level) {
    return size >> level ? size >> level : 1u;
}

/* The level of detail of lane l from the coordinate derivatives in its quad. */
static float implicit_lod(struct mfcpu_run *r, const struct mfcpu_tex_desc *d, const struct mfcpu_image *im,
                          const struct mfcs_sampler *s, unsigned l, bool explicit_grad) {
    const unsigned n = d->dim == GLSL_SAMPLER_DIM_1D ? 1 : d->dim == GLSL_SAMPLER_DIM_3D ? 3 : 2;
    const float scale[3] = {(float)im->width, (float)(im->height ? im->height : 1),
                            (float)(im->depth ? im->depth : 1)};
    const bool norm = !s || !s->valid || s->normalized;
    float dx2 = 0, dy2 = 0;
    for (unsigned c = 0; c < n; c++) {
        float gx, gy;
        if (explicit_grad) {
            gx = fbits(lane_value(r, d->ddx, c, l));
            gy = fbits(lane_value(r, d->ddy, c, l));
        } else {
            if (r->p->stage != MESA_SHADER_FRAGMENT || r->lanes % 4) return 0.0f;
            const uint32_t *a = mfcpu_slot(r, d->coord + c);
            gx = mfcpu_quad_ddx(a, l, false, false);
            gy = mfcpu_quad_ddy(a, l, false, false);
        }
        const float k = d->dim == GLSL_SAMPLER_DIM_CUBE ? scale[0] * 0.5f : norm ? scale[c] : 1.0f;
        dx2 += gx * gx * k * k;
        dy2 += gy * gy * k * k;
    }
    const float rho2 = dx2 > dy2 ? dx2 : dy2;
    return rho2 > 0 ? 0.5f * log2f(rho2) : -INFINITY;
}

bool mfcpu_exec_tex(struct mfcpu_run *r, const struct mfcpu_ins *in) {
    const struct mfcpu_tex_desc *d = &r->p->tex[in->imm[0]];
    const struct mfcpu_image *im = image_at(r, d->texture);
    const struct mfcs_sampler *smp =
        r->e->samplers && d->sampler < MFCS_MAX_SAMPLERS + MFCPU_INLINE_SAMPLERS ? &r->e->samplers[d->sampler] : NULL;
    const bool float_dest = nir_alu_type_get_base_type(d->dest_type) == nir_type_float;
    static const struct mfcpu_image none;
    if (!im) im = &none;
    const unsigned coords = d->coord_comps - (d->is_array ? 1u : 0u);
    for (unsigned l = 0; l < r->lanes; l++) {
        uint32_t out[4] = {0, 0, 0, 0};
        switch ((nir_texop)in->sub) {
        case nir_texop_txs: {
            const unsigned level = d->lod != ~0u ? lane_value(r, d->lod, 0, l) : 0;
            const uint32_t layers = im->layers ? im->layers : 1;
            out[0] = level_size(im->width, level);
            out[1] = d->dim == GLSL_SAMPLER_DIM_1D ? layers : level_size(im->height, level);
            out[2] = d->dim == GLSL_SAMPLER_DIM_3D ? level_size(im->depth, level)
                     : d->dim == GLSL_SAMPLER_DIM_CUBE ? layers / 6 : layers;
            store_result(r, in, l, out, false);
            continue;
        }
        case nir_texop_query_levels:
            out[0] = im->levels ? im->levels : 1;
            store_result(r, in, l, out, false);
            continue;
        case nir_texop_texture_samples:
            out[0] = im->kind == MFCS_TEX_2D_MS ? 4 : 1;
            store_result(r, in, l, out, false);
            continue;
        case nir_texop_txf:
        case nir_texop_txf_ms: {
            const int x = (int)lane_value(r, d->coord, 0, l);
            const int y = coords > 1 ? (int)lane_value(r, d->coord, 1, l) : 0;
            int z = coords > 2 ? (int)lane_value(r, d->coord, 2, l) : 0;
            if (d->is_array) z = (int)lane_value(r, d->coord, coords, l);
            const unsigned level = d->lod != ~0u ? lane_value(r, d->lod, 0, l) : 0;
            int ox = 0, oy = 0;
            if (d->offset != ~0u) {
                ox = (int)lane_value(r, d->offset, 0, l);
                if (d->offset_comps > 1) oy = (int)lane_value(r, d->offset, 1, l);
            }
            if (im->kind == MFCS_TEX_2D_MS) {
                /* 4 samples per pixel in a 2x2 block of a twice as large image */
                const unsigned sample = d->ms_index != ~0u ? lane_value(r, d->ms_index, 0, l) & 3u : 0u;
                struct mfcpu_image big = *im;
                big.width *= 2;
                big.height *= 2;
                big.kind = MFCS_TEX_2D;
                mfcpu_texel_read(&big, 2 * (x + ox) + (int)(sample & 1), 2 * (y + oy) + (int)(sample >> 1), z, 0, out);
            } else {
                mfcpu_texel_read(im, x + ox, y + oy, z, level, out);
            }
            mfcpu_apply_swizzle(im->swizzle, mfcpu_format_class(im->format), out);
            store_result(r, in, l, out, float_dest);
            continue;
        }
        default:
            break;
        }
        float coord[3] = {0, 0, 0};
        for (unsigned c = 0; c < coords && c < 3; c++)
            coord[c] = fbits(lane_value(r, d->coord, c, l));
        const float array = d->is_array ? fbits(lane_value(r, d->coord, coords, l)) : 0.0f;
        int offset[3] = {0, 0, 0};
        for (unsigned c = 0; d->offset != ~0u && c < d->offset_comps && c < 3; c++)
            offset[c] = (int)lane_value(r, d->offset, c, l);
        float lod = 0.0f;
        switch ((nir_texop)in->sub) {
        case nir_texop_tex:
        case nir_texop_tg4:
            lod = in->sub == nir_texop_tg4 ? 0.0f : implicit_lod(r, d, im, smp, l, false);
            break;
        case nir_texop_txb:
            lod = implicit_lod(r, d, im, smp, l, false) + fbits(lane_value(r, d->bias, 0, l));
            break;
        case nir_texop_txl:
            lod = fbits(lane_value(r, d->lod, 0, l));
            break;
        case nir_texop_txd:
            lod = implicit_lod(r, d, im, smp, l, true);
            break;
        case nir_texop_lod: {
            const float raw = implicit_lod(r, d, im, smp, l, false);
            const float levels = (float)(im->levels ? im->levels - 1 : 0);
            const float clamped = raw < 0 ? 0 : raw > levels ? levels : raw;
            out[0] = bitsf(clamped);
            out[1] = bitsf(raw);
            store_result(r, in, l, out, true);
            continue;
        }
        default:
            return mfcpu_fault(r, "CPU: texture operation %u not implemented", in->sub);
        }
        const float ref = d->comparator != ~0u ? fbits(lane_value(r, d->comparator, 0, l)) : 0.0f;
        mfcpu_sample(im, smp, coord, array, lod, offset, in->sub == nir_texop_tg4 ? (int)d->gather_comp : -1, ref,
                     d->is_shadow, out);
        store_result(r, in, l, out, float_dest);
    }
    return true;
}

bool mfcpu_exec_image(struct mfcpu_run *r, const struct mfcpu_ins *in) {
    const unsigned dim = in->imm[4] & 0xff;
    const bool array = (in->imm[4] >> 8) & 1;
    for (unsigned l = 0; l < r->lanes; l++) {
        const struct mfcpu_image *im = image_at(r, lane_value(r, in->src[0], 0, l));
        uint32_t v[4] = {0, 0, 0, 0};
        if (in->sub == nir_intrinsic_image_size) {
            if (im) {
                const unsigned level = lane_value(r, in->src[1], 0, l);
                const uint32_t layers = im->layers ? im->layers : 1;
                v[0] = level_size(im->width, level);
                v[1] = dim == GLSL_SAMPLER_DIM_1D ? layers : level_size(im->height, level);
                v[2] = dim == GLSL_SAMPLER_DIM_3D ? level_size(im->depth, level) : layers;
            }
            store_result(r, in, l, v, false);
            continue;
        }
        if (in->sub == nir_intrinsic_image_levels || in->sub == nir_intrinsic_image_samples) {
            v[0] = !im ? 0 : in->sub == nir_intrinsic_image_levels ? (im->levels ? im->levels : 1)
                                                                    : (im->kind == MFCS_TEX_2D_MS ? 4 : 1);
            store_result(r, in, l, v, false);
            continue;
        }
        if (!im) {
            if (in->sub != nir_intrinsic_image_store) store_result(r, in, l, v, false);
            continue;
        }
        const int x = (int)lane_value(r, in->src[1], 0, l);
        int y = (int)lane_value(r, in->src[1], 1, l), z = (int)lane_value(r, in->src[1], 2, l);
        if (dim == GLSL_SAMPLER_DIM_1D && array) {
            z = y;
            y = 0;
        } else if (dim == GLSL_SAMPLER_DIM_1D) {
            y = z = 0;
        } else if (dim == GLSL_SAMPLER_DIM_2D && !array) {
            z = 0;
        }
        const unsigned level = in->sub == nir_intrinsic_image_store ? lane_value(r, in->src[4], 0, l)
                               : in->sub == nir_intrinsic_image_load ? lane_value(r, in->src[3], 0, l)
                                                                     : 0;
        const int cls = mfcpu_format_class(im->format);
        if (in->sub == nir_intrinsic_image_store) {
            if (!r->act[l]) continue;
            for (unsigned c = 0; c < 4; c++) {
                uint32_t x32 = lane_value(r, in->src[3], c < in->comps ? c : 0, l);
                if (c >= in->comps) x32 = c == 3 ? (cls == MFCPU_TEX_FLOAT ? bitsf(1.0f) : 1u) : 0u;
                else if (in->bits == 16)
                    x32 = cls == MFCPU_TEX_FLOAT ? bitsf(mfcpu_half_to_float(x32))
                          : cls == MFCPU_TEX_INT ? (uint32_t)(int32_t)(int16_t)x32 : x32 & 0xffffu;
                v[c] = x32;
            }
            mfcpu_texel_write(im, x, y, z, level, v);
            continue;
        }
        if (in->sub == nir_intrinsic_image_load) {
            mfcpu_texel_read(im, x, y, z, level, v);
            mfcpu_apply_swizzle(im->swizzle, cls, v);
            store_result(r, in, l, v, cls == MFCPU_TEX_FLOAT);
            continue;
        }
        return mfcpu_fault(r, "CPU: image atomics not implemented");
    }
    return true;
}
