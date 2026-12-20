/* mfcpu_vertex.c - vertex fetch, binding resolution and vertex shading (CPU back end). */
#include "mfcpu_internal.h"
#include "mfcpu_mem.h"
#include "mfcpu_render.h"

#include <stdlib.h>
#include <string.h>

#include "compiler/shader_enums.h"

#define BATCH 64u

static inline uint32_t bitsf(float f) {
    uint32_t v;
    memcpy(&v, &f, 4);
    return v;
}

bool mfcpu_resolve_buffer(const struct mfcs_buffer *b, struct mfcpu_buf *out) {
    out->p = NULL;
    out->size = 0;
    if (b->bytes && b->bytes_len) {
        out->p = (uint8_t *)b->bytes;
        out->size = b->bytes_len;
        return true;
    }
    if (!b->handle) return false;
    uint64_t avail = 0;
    uint8_t *p = mfcpu_mem_host(b->handle, b->offset, 0, &avail);
    if (!p) return false;
    out->p = p;
    out->size = (uint32_t)(b->size && b->size < avail ? b->size : avail > UINT32_MAX ? UINT32_MAX : avail);
    return true;
}

bool mfcpu_resolve_texture(const struct mfcs_texture *t, struct mfcpu_image *out) {
    memset(out, 0, sizeof(*out));
    if (!t->handle || !t->width) return false;
    uint64_t avail = 0;
    uint8_t *base = mfcpu_mem_host(t->handle, t->offset, 0, &avail);
    if (!base) return false;
    out->base = base;
    out->width = t->width;
    out->height = t->height ? t->height : 1;
    out->pitch = t->pitch;
    out->format = t->pixel_format;
    out->swizzle = t->swizzle;
    out->kind = t->kind;
    out->levels = t->levels ? t->levels : 1;
    if (t->kind == MFCS_TEX_3D) {
        out->depth = t->layers ? t->layers : 1;
        out->layers = 1;
    } else {
        out->depth = 1;
        out->layers = t->layers ? t->layers : 1;
    }
    /* the images of level 0 must fit what the handle maps */
    const uint64_t images = t->kind == MFCS_TEX_3D ? out->depth : out->layers;
    const uint64_t rows = (t->kind == MFCS_TEX_2D_MS ? 2ull : 1ull) * out->height * images;
    if ((uint64_t)out->pitch * rows > avail) {
        out->base = NULL;
        return false;
    }
    for (unsigned l = 1; l < out->levels && l < MFCS_MAX_LEVELS; l++) {
        out->level_base[l] = mfcpu_mem_host(t->handle, t->level_offset[l], 0, NULL);
        out->level_pitch[l] = t->level_pitch[l];
    }
    return true;
}

void mfcpu_resolve_stage(const struct mfrp_stage_bindings *b, const struct mfcs_sampler *inline_samplers,
                         struct mfcpu_buf *bufs, struct mfcpu_image *images, struct mfcs_sampler *samplers) {
    for (unsigned i = 0; i < MFCS_MAX_BUFFERS; i++)
        mfcpu_resolve_buffer(&b->buffers[i], &bufs[i]);
    bufs[MFCS_MAX_BUFFERS] = (struct mfcpu_buf){0}; /* the compute parameter block: none */
    for (unsigned i = 0; i < MFCS_MAX_TEXTURES; i++)
        mfcpu_resolve_texture(&b->textures[i], &images[i]);
    memcpy(samplers, b->samplers, sizeof(b->samplers));
    if (inline_samplers)
        memcpy(samplers + MFCS_MAX_SAMPLERS, inline_samplers, MFCPU_INLINE_SAMPLERS * sizeof(*samplers));
}

/* MTLVertexFormat: component count, and the decoders. */
unsigned mfcpu_vertex_format_comps(uint8_t f) {
    static const uint8_t comps[56] = {
        0, 2, 3, 4, 2, 3, 4, 2, 3, 4, 2, 3, 4, 2, 3, 4, 2, 3, 4, 2, 3, 4, 2, 3, 4, 2, 3, 4,
        1, 2, 3, 4, 1, 2, 3, 4, 1, 2, 3, 4, 4, 4, 4, 0, 0, 1, 1, 1, 1, 1, 1, 1, 1, 1, 3, 3};
    return f < 56 ? comps[f] : 0;
}

void mfcpu_vertex_fetch(uint8_t f, const uint8_t *p, uint32_t o[4]) {
    const unsigned n = mfcpu_vertex_format_comps(f);
    bool is_float = true;
    float c[4] = {0, 0, 0, 1};
    uint32_t u[4] = {0, 0, 0, 1};
    switch (f) {
    case 1: case 2: case 3: case 45: is_float = false; for (unsigned i = 0; i < n; i++) u[i] = p[i]; break;
    case 4: case 5: case 6: case 46: is_float = false; for (unsigned i = 0; i < n; i++) u[i] = (uint32_t)(int8_t)p[i]; break;
    case 7: case 8: case 9: case 47: for (unsigned i = 0; i < n; i++) c[i] = p[i] / 255.0f; break;
    case 10: case 11: case 12: case 48:
        for (unsigned i = 0; i < n; i++) { const float x = (int8_t)p[i] / 127.0f; c[i] = x < -1 ? -1 : x; }
        break;
    case 13: case 14: case 15: case 49: is_float = false;
        for (unsigned i = 0; i < n; i++) { uint16_t x; memcpy(&x, p + 2 * i, 2); u[i] = x; }
        break;
    case 16: case 17: case 18: case 50: is_float = false;
        for (unsigned i = 0; i < n; i++) { int16_t x; memcpy(&x, p + 2 * i, 2); u[i] = (uint32_t)(int32_t)x; }
        break;
    case 19: case 20: case 21: case 51:
        for (unsigned i = 0; i < n; i++) { uint16_t x; memcpy(&x, p + 2 * i, 2); c[i] = x / 65535.0f; }
        break;
    case 22: case 23: case 24: case 52:
        for (unsigned i = 0; i < n; i++) { int16_t x; memcpy(&x, p + 2 * i, 2); const float y = x / 32767.0f; c[i] = y < -1 ? -1 : y; }
        break;
    case 25: case 26: case 27: case 53:
        for (unsigned i = 0; i < n; i++) { uint16_t x; memcpy(&x, p + 2 * i, 2); c[i] = mfcpu_half_to_float(x); }
        break;
    case 28: case 29: case 30: case 31: memcpy(c, p, 4 * n); break;
    case 32: case 33: case 34: case 35: case 36: case 37: case 38: case 39:
        is_float = false;
        memcpy(u, p, 4 * n);
        break;
    case 40: {
        uint32_t x;
        memcpy(&x, p, 4);
        for (unsigned i = 0; i < 3; i++) {
            const int32_t s = (int32_t)(x << (22 - 10 * i)) >> 22;
            c[i] = s / 511.0f < -1 ? -1 : s / 511.0f;
        }
        c[3] = (float)((int32_t)x >> 30);
        c[3] = c[3] < -1 ? -1 : c[3];
        break;
    }
    case 41: {
        uint32_t x;
        memcpy(&x, p, 4);
        for (unsigned i = 0; i < 3; i++)
            c[i] = (x >> (10 * i) & 1023) / 1023.0f;
        c[3] = (x >> 30) / 3.0f;
        break;
    }
    case 42: c[0] = p[2] / 255.0f; c[1] = p[1] / 255.0f; c[2] = p[0] / 255.0f; c[3] = p[3] / 255.0f; break;
    case 54: case 55: {
        uint32_t t[4];
        mfcpu_decode(f == 54 ? 92 : 93, p, t);
        memcpy(o, t, 12);
        o[3] = bitsf(1.0f);
        return;
    }
    default: break;
    }
    for (unsigned i = 0; i < 4; i++)
        o[i] = is_float ? bitsf(c[i]) : u[i];
}

static unsigned vertex_format_bytes(uint8_t f) {
    switch (f) {
    case 1: case 4: case 7: case 10: return 2;
    case 2: case 5: case 8: case 11: return 3;
    case 3: case 6: case 9: case 12: case 13: case 16: case 19: case 22: case 25: case 28: case 32: case 36: case 40:
    case 41: case 42: case 54: case 55: return 4;
    case 14: case 17: case 20: case 23: case 26: return 6;
    case 15: case 18: case 21: case 24: case 27: case 29: case 33: case 37: return 8;
    case 30: case 34: case 38: return 12;
    case 31: case 35: case 39: return 16;
    case 45: case 46: case 47: case 48: return 1;
    case 49: case 50: case 51: case 52: case 53: return 2;
    default: return 0;
    }
}

bool mfcpu_shade_vertices(const struct mfrp_pipeline *pl, const struct mfrp_draw_state *st, const uint32_t *ids,
                          unsigned count, uint32_t instance, uint32_t base_instance, int32_t base_vertex,
                          struct mfcpu_vertex *out, char *err, size_t err_size) {
    const struct mfcpu_prog *vs = pl->vs;
    struct mfcpu_buf bufs[MFCPU_MAX_BUFFERS];
    struct mfcpu_image images[MFCS_MAX_TEXTURES];
    struct mfcs_sampler samplers[MFCS_MAX_SAMPLERS + MFCPU_INLINE_SAMPLERS];
    mfcpu_resolve_stage(&st->vs, pl->vs_inline, bufs, images, samplers);
    const size_t vals_bytes = (size_t)vs->slots * BATCH * 4;
    uint32_t *vals = malloc(vals_bytes + 1);
    uint8_t *scratch = vs->scratch_bytes ? calloc(BATCH, vs->scratch_bytes) : NULL;
    /* attribute inputs, then outputs: position, point size, layer, varyings */
    static const unsigned max_io = 16 * 4 + 6 * 4 + MFCPU_MAX_VARYING_COMPS;
    uint32_t *io = malloc((size_t)max_io * BATCH * 4);
    if (!vals || !io || (vs->scratch_bytes && !scratch)) {
        free(vals);
        free(io);
        free(scratch);
        snprintf(err, err_size, "CPU: out of memory shading vertices");
        return false;
    }
    bool ok = true;
    uint32_t vid[BATCH], iid[BATCH], bi[BATCH], bv[BATCH];
    for (unsigned first = 0; first < count && ok; first += BATCH) {
        const unsigned lanes = count - first < BATCH ? count - first : BATCH;
        struct mfcpu_env env;
        memset(&env, 0, sizeof(env));
        env.lanes = lanes;
        env.buffers = bufs;
        env.images = images;
        env.samplers = samplers;
        env.vals = vals;
        env.scratch = scratch;
        env.err = err;
        env.err_size = err_size;
        uint8_t active[BATCH];
        memset(active, 1, lanes);
        env.active = active;
        for (unsigned l = 0; l < lanes; l++) {
            vid[l] = ids[first + l];
            iid[l] = base_instance + instance;
            bi[l] = base_instance;
            bv[l] = (uint32_t)base_vertex;
        }
        env.sv[MFCPU_SV_VERTEX_ID] = vid;
        env.sv[MFCPU_SV_INSTANCE_ID] = iid;
        env.sv[MFCPU_SV_BASE_INSTANCE] = bi;
        env.sv[MFCPU_SV_BASE_VERTEX] = bv;
        unsigned next = 0;
        /* attributes of the vertex descriptor */
        for (unsigned a = 0; pl->d.has_vertex_desc && a < MFRP_MAX_ATTRS; a++) {
            const struct mfrp_vertex_attr *at = &pl->d.attr[a];
            const unsigned loc = VERT_ATTRIB_GENERIC0 + a;
            if (!at->format || loc >= MFCPU_MAX_IO || !(vs->inputs_read & (1ull << loc))) continue;
            uint32_t *dst[4];
            for (unsigned c = 0; c < 4; c++)
                dst[c] = env.inputs[loc][c] = io + (size_t)(next++) * BATCH;
            const struct mfcpu_buf *b = at->buffer < MFCS_MAX_BUFFERS ? &bufs[at->buffer] : NULL;
            const struct mfrp_vertex_layout *lay = at->buffer < MFCS_MAX_BUFFERS ? &pl->d.layout[at->buffer] : NULL;
            const uint32_t stride = !lay ? 0 : lay->stride == MFRP_STRIDE_DYNAMIC ? st->vs.buffers[at->buffer].attr_stride
                                                                                  : lay->stride;
            const unsigned size = vertex_format_bytes(at->format);
            for (unsigned l = 0; l < lanes; l++) {
                uint64_t index = 0;
                if (lay && lay->step_function == 1)
                    index = vid[l];
                else if (lay && lay->step_function == 2)
                    index = instance / (lay->step_rate ? lay->step_rate : 1) + base_instance;
                const uint64_t off = at->offset + index * stride;
                uint32_t v[4] = {0, 0, 0, 0};
                if (b && b->p && size && off + size <= b->size) mfcpu_vertex_fetch(at->format, b->p + off, v);
                for (unsigned c = 0; c < 4; c++)
                    dst[c][l] = v[c];
            }
        }
        uint32_t *pos[4], *psize, *layer;
        for (unsigned c = 0; c < 4; c++)
            pos[c] = env.outputs[VARYING_SLOT_POS][c] = io + (size_t)(next++) * BATCH;
        psize = env.outputs[VARYING_SLOT_PSIZ][0] = io + (size_t)(next++) * BATCH;
        layer = env.outputs[VARYING_SLOT_LAYER][0] = io + (size_t)(next++) * BATCH;
        for (unsigned l = 0; l < lanes; l++) {
            pos[0][l] = pos[1][l] = pos[2][l] = 0;
            pos[3][l] = bitsf(1.0f);
            psize[l] = bitsf(1.0f);
            layer[l] = 0;
        }
        uint32_t *var[MFCPU_MAX_VARYING_COMPS];
        for (unsigned k = 0; k < pl->vars; k++) {
            var[k] = io + (size_t)(next++) * BATCH;
            memset(var[k], 0, lanes * 4);
            if (pl->var_loc[k] < MFCPU_MAX_IO) env.outputs[pl->var_loc[k]][pl->var_comp[k]] = var[k];
        }
        if (!mfcpu_run(vs, &env)) {
            ok = false;
            break;
        }
        for (unsigned l = 0; l < lanes; l++) {
            struct mfcpu_vertex *o = &out[first + l];
            memcpy(o->pos, (float[4]){0}, 16);
            for (unsigned c = 0; c < 4; c++)
                memcpy(&o->pos[c], &pos[c][l], 4);
            memcpy(&o->psize, &psize[l], 4);
            o->layer = layer[l];
            for (unsigned k = 0; k < pl->vars; k++)
                o->var[k] = var[k][l];
        }
    }
    free(vals);
    free(io);
    free(scratch);
    return ok;
}
