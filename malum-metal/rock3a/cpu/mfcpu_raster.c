/* mfcpu_raster.c - triangle clipping, setup, rasterisation and the output merger (CPU back end).
 *
 * Window coordinates are snapped to 1/256 pixel, so the edge functions are exact integers:
 * the top-left rule then gives every pixel on an edge shared by two triangles to exactly one of
 * them (no double blending along seams). Fragments are shaded in 4x4 blocks (four 2x2 quads)
 * at pixel centres; uncovered lanes of a quad run as helpers so derivatives are complete (their
 * buffer stores are not suppressed: documented limitation, UI fragment shaders do not store).
 * 4x multisampled attachments get the pixel's value in all four samples (no per-sample
 * coverage: edges are not antialiased; documented limitation). */
#include "mfcpu_internal.h"
#include "mfcpu_render.h"

#include <math.h>
#include <stdlib.h>
#include <string.h>

#include "compiler/shader_enums.h"

#define SUB 256

static inline uint32_t bitsf(float f) {
    uint32_t v;
    memcpy(&v, &f, 4);
    return v;
}
static inline float fbits(uint32_t v) {
    float f;
    memcpy(&f, &v, 4);
    return f;
}

/* ---- attachment memory ------------------------------------------------------ */

static uint8_t *at(const struct mfcpu_target *t, uint32_t x, uint32_t y, unsigned sample) {
    if (!t->p) return NULL;
    if (t->ms) return t->p + (uint64_t)(2 * y + (sample >> 1)) * t->pitch + (uint64_t)(2 * x + (sample & 1)) * t->bpp;
    return t->p + (uint64_t)y * t->pitch + (uint64_t)x * t->bpp;
}

static void write_all(const struct mfcpu_target *t, uint32_t x, uint32_t y, const uint8_t *texel) {
    for (unsigned s = 0; s < (t->ms ? 4u : 1u); s++)
        memcpy(at(t, x, y, s), texel, t->bpp);
}

static float depth_read(const struct mfcpu_target *t, uint32_t x, uint32_t y) {
    const uint8_t *p = at(t, x, y, 0);
    if (!p) return 0;
    if (t->format == 250) {
        uint16_t v;
        memcpy(&v, p, 2);
        return v / 65535.0f;
    }
    if (t->format == 255) {
        uint32_t v;
        memcpy(&v, p, 4);
        return (v & 0xffffffu) / 16777215.0f;
    }
    float f;
    memcpy(&f, p, 4);
    return f;
}
static void depth_write(const struct mfcpu_target *t, uint32_t x, uint32_t y, float z) {
    for (unsigned s = 0; s < (t->ms ? 4u : 1u); s++) {
        uint8_t *p = at(t, x, y, s);
        if (!p) return;
        z = z < 0 ? 0 : z > 1 ? 1 : z;
        if (t->format == 250) {
            const uint16_t v = (uint16_t)lrintf(z * 65535.0f);
            memcpy(p, &v, 2);
        } else if (t->format == 255) {
            uint32_t v;
            memcpy(&v, p, 4);
            v = (v & 0xff000000u) | (uint32_t)lrintf(z * 16777215.0f);
            memcpy(p, &v, 4);
        } else {
            memcpy(p, &z, 4);
        }
    }
}
static unsigned stencil_byte(const struct mfcpu_target *t) {
    return t->format == 260 || t->format == 261 ? 4 : t->format == 255 ? 3 : 0;
}
static uint8_t stencil_read(const struct mfcpu_target *t, uint32_t x, uint32_t y) {
    const uint8_t *p = at(t, x, y, 0);
    return p ? p[stencil_byte(t)] : 0;
}
static void stencil_write(const struct mfcpu_target *t, uint32_t x, uint32_t y, uint8_t v) {
    for (unsigned s = 0; s < (t->ms ? 4u : 1u); s++) {
        uint8_t *p = at(t, x, y, s);
        if (p) p[stencil_byte(t)] = v;
    }
}

void mfcpu_clear_target(const struct mfcpu_target *t, uint32_t w, uint32_t h, const double clear[4], bool depth,
                        bool stencil) {
    if (!t->p) return;
    uint8_t texel[16];
    if (!depth && !stencil) {
        uint32_t c[4];
        const int cls = mfcpu_format_class(t->format);
        for (int i = 0; i < 4; i++)
            c[i] = cls == MFCPU_TEX_FLOAT ? bitsf((float)clear[i]) : (uint32_t)(int64_t)clear[i];
        memset(texel, 0, sizeof(texel));
        mfcpu_encode(t->format, texel, c);
    }
    for (uint32_t y = 0; y < h && y < t->height; y++)
        for (uint32_t x = 0; x < w && x < t->width; x++) {
            if (depth) depth_write(t, x, y, (float)clear[0]);
            if (stencil) stencil_write(t, x, y, (uint8_t)clear[1]);
            if (!depth && !stencil) write_all(t, x, y, texel);
        }
}

void mfcpu_resolve_target(const struct mfcpu_target *t, uint32_t w, uint32_t h) {
    if (!t->ms || !t->resolve || !t->do_resolve) return;
    for (uint32_t y = 0; y < h && y < t->height; y++)
        for (uint32_t x = 0; x < w && x < t->width; x++) {
            float sum[4] = {0, 0, 0, 0};
            uint32_t c[4];
            for (unsigned s = 0; s < 4; s++) {
                mfcpu_decode(t->format, at(t, x, y, s), c);
                for (int i = 0; i < 4; i++)
                    sum[i] += fbits(c[i]);
            }
            for (int i = 0; i < 4; i++)
                c[i] = bitsf(sum[i] * 0.25f);
            if (mfcpu_format_class(t->format) != MFCPU_TEX_FLOAT) mfcpu_decode(t->format, at(t, x, y, 0), c);
            mfcpu_encode(t->format, t->resolve + (uint64_t)y * t->resolve_pitch + (uint64_t)x * t->bpp, c);
        }
}

/* ---- fixed function ---------------------------------------------------------- */

static bool compare(unsigned fn, float a, float b) {
    switch (fn) {
    case 0: return false;
    case 1: return a < b;
    case 2: return a == b;
    case 3: return a <= b;
    case 4: return a > b;
    case 5: return a != b;
    case 6: return a >= b;
    default: return true;
    }
}

static uint8_t stencil_op(unsigned op, uint8_t cur, uint8_t ref) {
    switch (op) {
    case 1: return 0;
    case 2: return ref;
    case 3: return cur == 255 ? 255 : cur + 1;
    case 4: return cur == 0 ? 0 : cur - 1;
    case 5: return (uint8_t)~cur;
    case 6: return (uint8_t)(cur + 1);
    case 7: return (uint8_t)(cur - 1);
    default: return cur;
    }
}

static float factor(unsigned f, int ch, const float s[4], const float d[4], const float bc[4]) {
    switch (f) {
    case 0: return 0;
    case 1: return 1;
    case 2: return s[ch];
    case 3: return 1 - s[ch];
    case 4: return s[3];
    case 5: return 1 - s[3];
    case 6: return d[ch];
    case 7: return 1 - d[ch];
    case 8: return d[3];
    case 9: return 1 - d[3];
    case 10: return ch == 3 ? 1 : (s[3] < 1 - d[3] ? s[3] : 1 - d[3]);
    case 11: return bc[ch];
    case 12: return 1 - bc[ch];
    case 13: return bc[3];
    case 14: return 1 - bc[3];
    default: return 0; /* dual-source factors are refused at pipeline creation */
    }
}

static float blend_op(unsigned op, float s, float sf, float d, float df) {
    switch (op) {
    case 1: return s * sf - d * df;
    case 2: return d * df - s * sf;
    case 3: return s < d ? s : d;
    case 4: return s > d ? s : d;
    default: return s * sf + d * df;
    }
}

static void merge_color(const struct mfcpu_target *t, const struct mfrp_color_desc *cd, const float bc[4],
                        uint32_t x, uint32_t y, const uint32_t src_bits[4]) {
    uint8_t *p = at(t, x, y, 0);
    if (!p || !cd->write_mask) return;
    const int cls = mfcpu_format_class(t->format);
    uint32_t dst_bits[4], outb[4];
    const bool all = (cd->write_mask & 15) == 15;
    if (!all || (cd->blend && cls == MFCPU_TEX_FLOAT)) mfcpu_decode(t->format, p, dst_bits);
    if (cd->blend && cls == MFCPU_TEX_FLOAT) {
        float s[4], d[4];
        for (int i = 0; i < 4; i++) {
            s[i] = fbits(src_bits[i]);
            d[i] = fbits(dst_bits[i]);
        }
        for (int ch = 0; ch < 4; ch++) {
            const bool alpha = ch == 3;
            const float sf = factor(alpha ? cd->src_a : cd->src_rgb, ch, s, d, bc);
            const float df = factor(alpha ? cd->dst_a : cd->dst_rgb, ch, s, d, bc);
            outb[ch] = bitsf(blend_op(alpha ? cd->op_a : cd->op_rgb, s[ch], sf, d[ch], df));
        }
    } else {
        memcpy(outb, src_bits, 16);
    }
    /* MTLColorWriteMask: red 8, green 4, blue 2, alpha 1 */
    for (int ch = 0; ch < 4; ch++)
        if (!(cd->write_mask & (8u >> ch))) outb[ch] = dst_bits[ch];
    uint8_t texel[16];
    memset(texel, 0, sizeof(texel));
    memcpy(texel, p, t->bpp);
    mfcpu_encode(t->format, texel, outb);
    write_all(t, x, y, texel);
}

/* ---- rasterisation ---------------------------------------------------------- */

struct wvert {            /* a vertex in window space */
    int64_t x, y;         /* 1/SUB pixel */
    float fx, fy, z, invw;
    const struct mfcpu_vertex *v;
};

struct ctx {
    struct mfrp_pass *pass;
    const struct mfrp_pipeline *pl;
    const struct mfrp_draw_state *st;
    const struct mfcpu_prog *fs;
    struct mfcpu_buf bufs[MFCPU_MAX_BUFFERS];
    struct mfcpu_image images[MFCS_MAX_TEXTURES];
    struct mfcs_sampler samplers[MFCS_MAX_SAMPLERS + MFCPU_INLINE_SAMPLERS];
    uint32_t *vals, *io;
    uint8_t *work, *scratch;
    int32_t sx0, sy0, sx1, sy1; /* scissor (exclusive end) */
    float bc[4];
    char *err;
    size_t err_size;
    unsigned band, bands;
    bool failed;
};

#define L MFCPU_FRAG_LANES

static void shade_block(struct ctx *c, const struct wvert *w[3], double inv_area, bool front, int bx, int by,
                        const float zslope) {
    const struct mfrp_pipeline *pl = c->pl;
    const struct mfrp_draw_state *st = c->st;
    uint8_t cover[L], active[L];
    int px[L], py[L];
    float b[3][L];
    bool any = false;
    for (unsigned l = 0; l < L; l++) {
        const unsigned q = l >> 2, s = l & 3;
        px[l] = bx + (int)((q & 1) * 2 + (s & 1));
        py[l] = by + (int)((q >> 1) * 2 + (s >> 1));
        const int64_t cx = (int64_t)px[l] * SUB + SUB / 2, cy = (int64_t)py[l] * SUB + SUB / 2;
        bool in = px[l] >= c->sx0 && px[l] < c->sx1 && py[l] >= c->sy0 && py[l] < c->sy1;
        for (int e = 0; e < 3; e++) {
            const struct wvert *a = w[(e + 1) % 3], *bb = w[(e + 2) % 3];
            const int64_t dx = bb->x - a->x, dy = bb->y - a->y;
            const int64_t ev = dx * (cy - a->y) - dy * (cx - a->x);
            b[e][l] = (float)((double)ev * inv_area);
            if (ev < 0 || (ev == 0 && !(dy > 0 || (dy == 0 && dx < 0)))) in = false;
        }
        cover[l] = in;
        any |= in;
    }
    if (!any) return;
    /* whole quads run (uncovered lanes as helpers, for derivatives); only covered lanes write */
    for (unsigned l = 0; l < L; l++)
        active[l] = cover[l & ~3u] | cover[(l & ~3u) + 1] | cover[(l & ~3u) + 2] | cover[(l & ~3u) + 3];
    const struct mfcpu_prog *fs = c->fs;
    struct mfcpu_env env;
    memset(&env, 0, sizeof(env));
    env.lanes = L;
    env.buffers = c->bufs;
    env.images = c->images;
    env.samplers = c->samplers;
    env.vals = c->vals;
    env.work = c->work;
    env.scratch = c->scratch;
    env.err = c->err;
    env.err_size = c->err_size;
    env.active = active;
    uint32_t *io = c->io;
    unsigned next = 0;
    uint32_t *fx = io + L * next++, *fy = io + L * next++, *fz = io + L * next++, *fw = io + L * next++;
    uint32_t *ff = io + L * next++, *zero = io + L * next++;
    float z[L];
    for (unsigned l = 0; l < L; l++) {
        const float invw = b[0][l] * w[0]->invw + b[1][l] * w[1]->invw + b[2][l] * w[2]->invw;
        z[l] = b[0][l] * w[0]->z + b[1][l] * w[1]->z + b[2][l] * w[2]->z + st->depth_bias + st->depth_slope * zslope;
        fx[l] = bitsf(px[l] + 0.5f);
        fy[l] = bitsf(py[l] + 0.5f);
        fz[l] = bitsf(z[l]);
        fw[l] = bitsf(invw);
        ff[l] = front;
        zero[l] = 0;
    }
    env.sv[MFCPU_SV_FRAG_X] = fx;
    env.sv[MFCPU_SV_FRAG_Y] = fy;
    env.sv[MFCPU_SV_FRAG_Z] = fz;
    env.sv[MFCPU_SV_FRAG_W] = fw;
    env.sv[MFCPU_SV_FRONT_FACE] = ff;
    env.sv[MFCPU_SV_SAMPLE_ID] = zero;
    env.sv[MFCPU_SV_LAYER] = zero;
    env.inputs[VARYING_SLOT_POS][0] = fx;
    env.inputs[VARYING_SLOT_POS][1] = fy;
    env.inputs[VARYING_SLOT_POS][2] = fz;
    env.inputs[VARYING_SLOT_POS][3] = fw;
    for (unsigned k = 0; k < pl->vars; k++) {
        uint32_t *d = io + L * next++;
        env.inputs[pl->var_loc[k]][pl->var_comp[k]] = d;
        const unsigned mode = pl->var_interp[k];
        for (unsigned l = 0; l < L; l++) {
            if (mode == INTERP_MODE_FLAT) {
                d[l] = w[0]->v->var[k];
                continue;
            }
            const float a0 = fbits(w[0]->v->var[k]), a1 = fbits(w[1]->v->var[k]), a2 = fbits(w[2]->v->var[k]);
            if (mode == INTERP_MODE_NOPERSPECTIVE) {
                d[l] = bitsf(b[0][l] * a0 + b[1][l] * a1 + b[2][l] * a2);
            } else {
                const float p0 = b[0][l] * w[0]->invw, p1 = b[1][l] * w[1]->invw, p2 = b[2][l] * w[2]->invw;
                const float sum = p0 + p1 + p2;
                d[l] = bitsf(sum != 0 ? (p0 * a0 + p1 * a1 + p2 * a2) / sum : a0);
            }
        }
    }
    const struct mfcpu_target *ds = &c->pass->depth, *ss = &c->pass->stencil;
    const bool depth_on = ds->p && (st->depth_compare != 7 || st->depth_write);
    const bool stencil_on = ss->p && st->stencil_enabled;
    const struct mfrp_stencil_face *sf = front ? &st->stencil_front : &st->stencil_back;
    const uint32_t sref = front ? st->stencil_ref_front : st->stencil_ref_back;
    /* early test: covered lanes that will certainly fail become helpers (the test is repeated below) */
    if (depth_on && !(fs && fs->writes_depth) && !stencil_on)
        for (unsigned l = 0; l < L; l++)
            if (cover[l] && !compare(st->depth_compare, z[l], depth_read(ds, (uint32_t)px[l], (uint32_t)py[l])))
                cover[l] = 0;
    uint32_t *outs[MFRP_MAX_RTS][4];
    for (unsigned rt = 0; rt < MFRP_MAX_RTS; rt++)
        for (unsigned ch = 0; ch < 4; ch++) {
            outs[rt][ch] = NULL;
            if (!fs || !pl->d.color[rt].pixel_format || !c->pass->color[rt].p) continue;
            outs[rt][ch] = io + L * next++;
            memset(outs[rt][ch], 0, L * 4);
            env.outputs[FRAG_RESULT_DATA0 + rt][ch] = outs[rt][ch];
        }
    uint32_t *depth_out = io + L * next++, *mask_out = io + L * next++;
    const bool writes_depth = fs && fs->writes_depth, writes_mask = fs && fs->writes_sample_mask;
    if (writes_depth) {
        memcpy(depth_out, fz, L * 4);
        env.outputs[FRAG_RESULT_DEPTH][0] = depth_out;
    }
    if (writes_mask) {
        memset(mask_out, 0xff, L * 4);
        env.outputs[FRAG_RESULT_SAMPLE_MASK][0] = mask_out;
    }
    if (fs && fs->reads_fb)
        for (unsigned rt = 0; rt < MFRP_MAX_RTS; rt++) {
            if (!c->pass->color[rt].p) continue;
            uint32_t *fb[4];
            for (unsigned ch = 0; ch < 4; ch++)
                env.fb[rt * 4 + ch] = fb[ch] = io + L * next++;
            for (unsigned l = 0; l < L; l++) {
                uint32_t v[4] = {0, 0, 0, 0};
                const uint8_t *p = px[l] < (int)c->pass->color[rt].width && py[l] < (int)c->pass->color[rt].height
                                       ? at(&c->pass->color[rt], (uint32_t)px[l], (uint32_t)py[l], 0)
                                       : NULL;
                if (p) mfcpu_decode(c->pass->color[rt].format, p, v);
                for (unsigned ch = 0; ch < 4; ch++)
                    fb[ch][l] = v[ch];
            }
        }
    bool run_any = false;
    for (unsigned l = 0; l < L; l++)
        run_any |= cover[l];
    if (!run_any) return;
    if (fs && !mfcpu_run(fs, &env)) {
        c->failed = true;
        return;
    }
    __atomic_fetch_add(&c->pass->fragments, L, __ATOMIC_RELAXED);
    for (unsigned l = 0; l < L; l++) {
        if (!cover[l] || !active[l]) continue; /* active: cleared for discarded lanes */
        const uint32_t x = (uint32_t)px[l], y = (uint32_t)py[l];
        if (writes_mask && !(mask_out[l] & 1)) continue;
        float zz = writes_depth ? fbits(depth_out[l]) : z[l];
        if (st->depth_clamp) zz = zz < 0 ? 0 : zz > 1 ? 1 : zz;
        else if (zz < 0 || zz > 1) continue;
        if (pl->d.alpha_to_coverage && outs[0][3] && fbits(outs[0][3][l]) < 0.5f) continue;
        if (stencil_on) {
            const uint8_t cur = stencil_read(ss, x, y);
            const bool spass = compare(sf->compare, (float)(sref & sf->read_mask), (float)(cur & sf->read_mask));
            const bool dpass = !depth_on || compare(st->depth_compare, zz, depth_read(ds, x, y));
            const unsigned op = !spass ? sf->fail : !dpass ? sf->depth_fail : sf->pass;
            const uint8_t next_s = stencil_op(op, cur, (uint8_t)sref);
            if (next_s != cur) stencil_write(ss, x, y, (uint8_t)((cur & ~sf->write_mask) | (next_s & sf->write_mask)));
            if (!spass || !dpass) continue;
        } else if (depth_on && !compare(st->depth_compare, zz, depth_read(ds, x, y))) {
            continue;
        }
        if (depth_on && st->depth_write) depth_write(ds, x, y, zz);
        for (unsigned rt = 0; rt < MFRP_MAX_RTS; rt++) {
            if (!outs[rt][0] || x >= c->pass->color[rt].width || y >= c->pass->color[rt].height) continue;
            uint32_t s[4] = {outs[rt][0][l], outs[rt][1][l], outs[rt][2][l], outs[rt][3][l]};
            if (pl->d.alpha_to_one) s[3] = bitsf(1.0f);
            merge_color(&c->pass->color[rt], &pl->d.color[rt], c->bc, x, y, s);
        }
    }
}

static void raster_triangle(struct ctx *c, const struct mfcpu_vertex *v[3]) {
    const struct mfrp_draw_state *st = c->st;
    const double ox = st->viewport[0], oy = st->viewport[1], vw = st->viewport[2], vh = st->viewport[3];
    const double zn = st->viewport[4], zf = st->viewport[5];
    struct wvert wv[3];
    for (int i = 0; i < 3; i++) {
        const float w = v[i]->pos[3];
        const double nx = v[i]->pos[0] / w, ny = v[i]->pos[1] / w, nz = v[i]->pos[2] / w;
        const double x = ox + (nx + 1) * vw * 0.5, y = oy + (1 - ny) * vh * 0.5;
        if (!(fabs(x) < 1e7 && fabs(y) < 1e7)) return;
        wv[i].fx = (float)x;
        wv[i].fy = (float)y;
        wv[i].x = llround(x * SUB);
        wv[i].y = llround(y * SUB);
        wv[i].z = (float)(zn + nz * (zf - zn));
        wv[i].invw = 1.0f / w;
        wv[i].v = v[i];
    }
    int64_t area = (wv[2].x - wv[1].x) * (wv[0].y - wv[1].y) - (wv[2].y - wv[1].y) * (wv[0].x - wv[1].x);
    if (area == 0) return;
    /* MTLWinding: clockwise (0) in window coordinates (y down) is a positive area here */
    const bool front = (area > 0) == (st->winding == 0);
    if ((st->cull_mode == 1 && front) || (st->cull_mode == 2 && !front)) return;
    const struct wvert *w[3] = {&wv[0], &wv[1], &wv[2]};
    if (area < 0) {
        /* keep vertex 0 (the provoking vertex) and turn the other two around */
        w[1] = &wv[2];
        w[2] = &wv[1];
        area = -area;
    }
    float zslope = 0;
    if (st->depth_slope != 0) {
        const float x1 = wv[1].fx - wv[0].fx, y1 = wv[1].fy - wv[0].fy, x2 = wv[2].fx - wv[0].fx, y2 = wv[2].fy - wv[0].fy;
        const float z1 = wv[1].z - wv[0].z, z2 = wv[2].z - wv[0].z, det = x1 * y2 - x2 * y1;
        if (det != 0) {
            const float dzdx = (z1 * y2 - z2 * y1) / det, dzdy = (x1 * z2 - x2 * z1) / det;
            zslope = fabsf(dzdx) > fabsf(dzdy) ? fabsf(dzdx) : fabsf(dzdy);
        }
    }
    int64_t minx = wv[0].x, maxx = wv[0].x, miny = wv[0].y, maxy = wv[0].y;
    for (int i = 1; i < 3; i++) {
        minx = wv[i].x < minx ? wv[i].x : minx;
        maxx = wv[i].x > maxx ? wv[i].x : maxx;
        miny = wv[i].y < miny ? wv[i].y : miny;
        maxy = wv[i].y > maxy ? wv[i].y : maxy;
    }
    int x0 = (int)(minx / SUB) - 1, x1 = (int)(maxx / SUB) + 1, y0 = (int)(miny / SUB) - 1, y1 = (int)(maxy / SUB) + 1;
    x0 = x0 < c->sx0 ? c->sx0 : x0;
    y0 = y0 < c->sy0 ? c->sy0 : y0;
    x1 = x1 >= c->sx1 ? c->sx1 - 1 : x1;
    y1 = y1 >= c->sy1 ? c->sy1 - 1 : y1;
    if (x0 > x1 || y0 > y1) return;
    const double inv_area = 1.0 / (double)area; /* barycentrics: edge value times this, per lane */
    for (int by = y0 & ~3; by <= y1 && !c->failed; by += 4) {
        if ((unsigned)(by >> 4) % c->bands != c->band) continue;
        for (int bx = x0 & ~3; bx <= x1 && !c->failed; bx += 4)
            shade_block(c, w, inv_area, front, bx, by, zslope);
    }
}

/* Clip against w > 0 and z >= 0 (Metal clip space: 0 <= z <= w). Up to 9 output vertices. */
static unsigned clip_near(const struct mfcpu_vertex *in[3], unsigned vars, struct mfcpu_vertex *out) {
    struct mfcpu_vertex poly[2][9];
    unsigned n = 3;
    for (int i = 0; i < 3; i++)
        poly[0][i] = *in[i];
    int cur = 0;
    for (int plane = 0; plane < 2; plane++) {
        unsigned m = 0;
        for (unsigned i = 0; i < n; i++) {
            const struct mfcpu_vertex *a = &poly[cur][i], *b = &poly[cur][(i + 1) % n];
            const float da = plane ? a->pos[2] : a->pos[3] - 1e-6f, db = plane ? b->pos[2] : b->pos[3] - 1e-6f;
            if (da >= 0) poly[!cur][m++] = *a;
            if ((da >= 0) != (db >= 0) && m < 9) {
                const float t = da / (da - db);
                struct mfcpu_vertex *o = &poly[!cur][m++];
                *o = *a;
                for (int k = 0; k < 4; k++)
                    o->pos[k] = a->pos[k] + t * (b->pos[k] - a->pos[k]);
                for (unsigned k = 0; k < vars; k++)
                    o->var[k] = bitsf(fbits(a->var[k]) + t * (fbits(b->var[k]) - fbits(a->var[k])));
            }
        }
        n = m;
        cur = !cur;
        if (n < 3) return 0;
    }
    for (unsigned i = 0; i < n; i++)
        out[i] = poly[cur][i];
    return n;
}

bool mfcpu_draw_triangles(struct mfrp_pass *pass, const struct mfrp_pipeline *pl, const struct mfrp_draw_state *st,
                          const struct mfcpu_vertex *v, const uint32_t (*tri)[3], unsigned count, unsigned band,
                          unsigned bands, char *err, size_t err_size) {
    struct ctx *c = calloc(1, sizeof(*c));
    if (!c) return false;
    c->pass = pass;
    c->pl = pl;
    c->st = st;
    c->fs = pl->fs;
    c->err = err;
    c->err_size = err_size;
    c->band = band;
    c->bands = bands ? bands : 1;
    mfcpu_resolve_stage(&st->fs, pl->fs_inline, c->bufs, c->images, c->samplers);
    for (int i = 0; i < 4; i++)
        c->bc[i] = st->has_blend_color ? st->blend_color[i] : 0;
    c->sx0 = 0;
    c->sy0 = 0;
    c->sx1 = (int32_t)pass->d.width;
    c->sy1 = (int32_t)pass->d.height;
    if (st->has_scissor) {
        const int32_t x = (int32_t)st->scissor[0], y = (int32_t)st->scissor[1];
        c->sx0 = x > 0 ? x : 0;
        c->sy0 = y > 0 ? y : 0;
        c->sx1 = x + (int32_t)st->scissor[2] < c->sx1 ? x + (int32_t)st->scissor[2] : c->sx1;
        c->sy1 = y + (int32_t)st->scissor[3] < c->sy1 ? y + (int32_t)st->scissor[3] : c->sy1;
    }
    const unsigned io_arrays = 8 + pl->vars + MFRP_MAX_RTS * 8 + 4;
    const struct mfcpu_prog *fs = c->fs;
    c->vals = malloc((size_t)(fs ? fs->slots : 0) * L * 4 + 4);
    c->io = malloc((size_t)io_arrays * L * 4);
    c->work = fs ? malloc(mfcpu_work_bytes(fs, L)) : NULL;
    c->scratch = fs && fs->scratch_bytes ? calloc(L, fs->scratch_bytes) : NULL;
    bool ok = c->vals && c->io && (!fs || c->work) && (!fs || !fs->scratch_bytes || c->scratch);
    if (!ok) snprintf(err, err_size, "CPU: out of memory drawing");
    for (unsigned t = 0; ok && t < count && !c->failed; t++) {
        const struct mfcpu_vertex *tv[3] = {&v[tri[t][0]], &v[tri[t][1]], &v[tri[t][2]]};
        const bool inside = tv[0]->pos[3] > 1e-6f && tv[1]->pos[3] > 1e-6f && tv[2]->pos[3] > 1e-6f &&
                            tv[0]->pos[2] >= 0 && tv[1]->pos[2] >= 0 && tv[2]->pos[2] >= 0;
        if (inside || st->depth_clamp) {
            if (tv[0]->pos[3] > 1e-6f && tv[1]->pos[3] > 1e-6f && tv[2]->pos[3] > 1e-6f) raster_triangle(c, tv);
            continue;
        }
        struct mfcpu_vertex clipped[9];
        const unsigned n = clip_near(tv, pl->vars, clipped);
        for (unsigned i = 1; i + 1 < n; i++) {
            const struct mfcpu_vertex *fan[3] = {&clipped[0], &clipped[i], &clipped[i + 1]};
            raster_triangle(c, fan);
        }
    }
    ok = ok && !c->failed;
    free(c->vals);
    free(c->io);
    free(c->work);
    free(c->scratch);
    free(c);
    return ok;
}
