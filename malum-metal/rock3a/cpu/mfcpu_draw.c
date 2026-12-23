/* mfcpu_draw.c - mfrp_draw on the CPU back end. A draw is recorded (state copied, setBytes data
 * copied, a pipeline reference taken) and run when its pass ends, after the plug-in has uploaded
 * the buffer mirrors the draw reads - what a GPU sees when the render job executes. Running a
 * draw: vertex ids, vertex shading, primitive assembly and the rasteriser spread over the CPU
 * threads (row bands; each pixel is drawn by one thread, so the order of the draw's primitives is
 * kept per pixel). */
#include "mfcpu_render.h"
#include "mfcpu_internal.h"

#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define RESTART 0xffffffffu
#define CHUNK 3072u /* vertices shaded and drawn at a time for list primitives */

enum { PRIM_POINT, PRIM_LINE, PRIM_LINE_STRIP, PRIM_TRIANGLE, PRIM_TRIANGLE_STRIP };

struct band_job {
    struct mfrp_pass *pass;
    const struct mfrp_pipeline *pl;
    const struct mfrp_draw_state *st;
    const struct mfcpu_vertex *v;
    const uint32_t (*tri)[3];
    unsigned count, bands;
    bool ok[16];
    char err[16][256];
};

static void band(unsigned i, void *ctx) {
    struct band_job *j = ctx;
    j->ok[i] = mfcpu_draw_triangles(j->pass, j->pl, j->st, j->v, j->tri, j->count, i, j->bands, j->err[i],
                                    sizeof(j->err[i]));
}

static bool raster(struct mfrp_pass *pass, const struct mfrp_pipeline *pl, const struct mfrp_draw_state *st,
                   const struct mfcpu_vertex *v, const uint32_t (*tri)[3], unsigned count, char *err,
                   size_t err_size) {
    if (!count) return true;
    struct band_job *j = calloc(1, sizeof(*j));
    if (!j) {
        snprintf(err, err_size, "CPU: out of memory");
        return false;
    }
    unsigned bands = mfcpu_workers();
    bands = bands > 16 ? 16 : bands;
    if (pass->d.height <= 32) bands = 1;
    *j = (struct band_job){pass, pl, st, v, tri, count, bands, {0}, {{0}}};
    mfcpu_parallel(bands, j, band);
    bool ok = true;
    for (unsigned i = 0; i < bands && ok; i++)
        if (!j->ok[i]) {
            snprintf(err, err_size, "%s", j->err[i][0] ? j->err[i] : "CPU: draw failed");
            ok = false;
        }
    free(j);
    return ok;
}

/* A point as a square of [[point_size]] pixels, a line as a quad 1 pixel wide (clip space). */
static void expand_point(const struct mfrp_draw_state *st, const struct mfcpu_vertex *p, struct mfcpu_vertex q[4]) {
    const float s = p->psize > 0 ? p->psize : 1.0f;
    const float dx = (float)(s / st->viewport[2]) * p->pos[3], dy = (float)(s / st->viewport[3]) * p->pos[3];
    static const float corner[4][2] = {{-1, 1}, {1, 1}, {-1, -1}, {1, -1}};
    for (int k = 0; k < 4; k++) {
        q[k] = *p;
        q[k].pos[0] += corner[k][0] * dx;
        q[k].pos[1] += corner[k][1] * dy;
    }
}

static void expand_line(const struct mfrp_draw_state *st, const struct mfcpu_vertex *a, const struct mfcpu_vertex *b,
                        struct mfcpu_vertex q[4]) {
    const double vw = st->viewport[2], vh = st->viewport[3];
    const double ax = a->pos[0] / a->pos[3] * vw, ay = a->pos[1] / a->pos[3] * vh;
    const double bx = b->pos[0] / b->pos[3] * vw, by = b->pos[1] / b->pos[3] * vh;
    double nx = -(by - ay), ny = bx - ax;
    const double len = __builtin_sqrt(nx * nx + ny * ny);
    if (len > 0) {
        nx /= len;
        ny /= len;
    }
    const struct mfcpu_vertex *e[2] = {a, b};
    for (int k = 0; k < 4; k++) {
        const struct mfcpu_vertex *src = e[k >> 1];
        const float side = (k & 1) ? 1.0f : -1.0f;
        q[k] = *src;
        q[k].pos[0] += side * (float)(nx / vw) * src->pos[3];
        q[k].pos[1] += side * (float)(ny / vh) * src->pos[3];
    }
}

/* Primitives of ids[0..n) (shaded into v[0..n)) as triangles; points and lines are expanded into
 * extra vertices at v[n..]. Returns the triangles in tri. */
static unsigned assemble(uint8_t prim, const struct mfrp_draw_state *st, const uint32_t *ids, struct mfcpu_vertex *v,
                         unsigned n, uint32_t (*tri)[3]) {
    unsigned t = 0, extra = n;
    switch (prim) {
    case PRIM_TRIANGLE:
        for (unsigned i = 0; i + 2 < n; i += 3)
            if (ids[i] != RESTART && ids[i + 1] != RESTART && ids[i + 2] != RESTART) {
                tri[t][0] = i;
                tri[t][1] = i + 1;
                tri[t++][2] = i + 2;
            }
        break;
    case PRIM_TRIANGLE_STRIP: {
        unsigned start = 0;
        for (unsigned i = 0; i < n; i++) {
            if (ids[i] == RESTART) {
                start = i + 1;
                continue;
            }
            if (i < start + 2) continue;
            const unsigned k = i - 2;
            /* the provoking (first) vertex stays first; odd triangles turn around */
            tri[t][0] = k;
            tri[t][1] = (k - start) & 1 ? i : k + 1;
            tri[t++][2] = (k - start) & 1 ? k + 1 : i;
        }
        break;
    }
    case PRIM_POINT:
        for (unsigned i = 0; i < n; i++) {
            if (ids[i] == RESTART) continue;
            expand_point(st, &v[i], &v[extra]);
            tri[t][0] = extra;
            tri[t][1] = extra + 1;
            tri[t++][2] = extra + 2;
            tri[t][0] = extra + 2;
            tri[t][1] = extra + 1;
            tri[t++][2] = extra + 3;
            extra += 4;
        }
        break;
    case PRIM_LINE:
    case PRIM_LINE_STRIP: {
        const unsigned step = prim == PRIM_LINE ? 2 : 1;
        for (unsigned i = 0; i + 1 < n; i += step) {
            if (ids[i] == RESTART || ids[i + 1] == RESTART) continue;
            expand_line(st, &v[i], &v[i + 1], &v[extra]);
            tri[t][0] = extra;
            tri[t][1] = extra + 1;
            tri[t++][2] = extra + 2;
            tri[t][0] = extra + 2;
            tri[t][1] = extra + 1;
            tri[t++][2] = extra + 3;
            extra += 4;
        }
        break;
    }
    }
    return t;
}

static bool read_ids(const struct mfrp_draw *dr, uint32_t first, uint32_t n, int32_t base_vertex, uint32_t *ids,
                     char *err, size_t err_size) {
    if (!dr->indexed) {
        for (uint32_t i = 0; i < n; i++)
            ids[i] = first + i;
        return true;
    }
    struct mfcpu_buf ib;
    if (!mfcpu_resolve_buffer(&dr->index, &ib)) {
        snprintf(err, err_size, "CPU: index buffer (handle %u) is not mapped", dr->index.handle);
        return false;
    }
    const unsigned size = dr->index_type ? 4 : 2;
    for (uint32_t i = 0; i < n; i++) {
        const uint64_t off = (uint64_t)(first + i) * size;
        uint32_t x = RESTART;
        if (off + size <= ib.size) {
            if (size == 4) {
                memcpy(&x, ib.p + off, 4);
            } else {
                uint16_t h;
                memcpy(&h, ib.p + off, 2);
                x = h == 0xffff ? RESTART : h;
            }
        }
        ids[i] = x == RESTART ? RESTART : x + (uint32_t)base_vertex;
    }
    return true;
}

/* Diagnostics: the first empty draw's vertex function input to /private/tmp/mfcpu-empty.bin for
 * tests/mfcpu/vs_diff.c. Layout: "MFEMPTY1", vs/fs names (64 each), has vs constants (u32), the constants,
 * vertex start/count, base vertex, indexed (u32 each), then per bound buffer: slot, bytes (u32), bytes. */
static void dump_empty_draw(const struct mfrp_pipeline *pl, const struct mfrp_draw_state *st, const struct mfrp_draw *dr) {
    static uint32_t dumped;
    if (__atomic_fetch_add(&dumped, 1, __ATOMIC_RELAXED)) return;
    FILE *f = fopen("/private/tmp/mfcpu-empty.bin", "wb");
    if (!f) return;
    char names[2][64] = {{0}};
    snprintf(names[0], sizeof(names[0]), "%s", pl->d.vs_name ? pl->d.vs_name : "");
    snprintf(names[1], sizeof(names[1]), "%s", pl->d.fs_name ? pl->d.fs_name : "");
    const uint32_t has = pl->has_vs_constants;
    const uint32_t params[4] = {dr->vertex_start, dr->vertex_count, (uint32_t)dr->base_vertex, dr->indexed};
    fwrite("MFEMPTY1", 8, 1, f);
    fwrite(names, sizeof(names), 1, f);
    fwrite(&has, 4, 1, f);
    fwrite(&pl->vs_constants, sizeof(pl->vs_constants), 1, f);
    fwrite(params, sizeof(params), 1, f);
    for (uint32_t i = 0; i < MFCS_MAX_BUFFERS; i++) {
        struct mfcpu_buf r;
        if ((!st->vs.buffers[i].handle && !st->vs.buffers[i].bytes) || !mfcpu_resolve_buffer(&st->vs.buffers[i], &r) ||
            !r.p)
            continue;
        const uint32_t bytes = r.size < 65536u ? r.size : 65536u;
        fwrite(&i, 4, 1, f);
        fwrite(&bytes, 4, 1, f);
        fwrite(r.p, bytes, 1, f);
    }
    fclose(f);
    mfcpu_log("CPU: empty draw input written to /private/tmp/mfcpu-empty.bin");
}

bool mfcpu_draw_extent(const struct mfrp_pass *pass, const struct mfrp_draw_state *st, const struct mfrp_draw *dr,
                       uint32_t r[4]) {
    enum { kMaxVertices = 1024, kMaxInstances = 16, kMargin = 2 };
    const struct mfrp_pipeline *pl = st->pipeline;
    r[0] = r[1] = r[2] = r[3] = 0;
    if (!dr->vertex_count || !dr->instance_count) return true;
    if ((dr->primitive != PRIM_TRIANGLE && dr->primitive != PRIM_TRIANGLE_STRIP) || !pl ||
        dr->vertex_count > kMaxVertices || dr->instance_count > kMaxInstances)
        return false;
    if (!mfcpu_pipeline_has_cpu(pl)) {
        mfcpu_pipeline_want_cpu(st->pipeline); /* known for later passes */
        return false;
    }
    uint32_t *ids = malloc((size_t)dr->vertex_count * 4);
    struct mfcpu_vertex *v = malloc((size_t)dr->vertex_count * sizeof(*v));
    char err[160];
    const double ox = st->viewport[0], oy = st->viewport[1], vw = st->viewport[2], vh = st->viewport[3];
    double x0 = 1e9, y0 = 1e9, x1 = -1e9, y1 = -1e9;
    bool ok = ids && v && read_ids(dr, dr->vertex_start, dr->vertex_count, dr->indexed ? dr->base_vertex : 0, ids, err,
                                   sizeof(err));
    for (uint32_t inst = 0; ok && inst < dr->instance_count; inst++) {
        ok = mfcpu_shade_vertices(pl, st, ids, dr->vertex_count, inst, dr->base_instance, dr->base_vertex, v, err,
                                  sizeof(err));
        for (uint32_t i = 0; ok && i < dr->vertex_count; i++) {
            const double w = v[i].pos[3];
            /* at or behind w = 0 the clipped edge lies elsewhere; NaN fails every comparison */
            if (!(w > 1e-6)) ok = false;
            const double x = ox + (v[i].pos[0] / w + 1) * vw * 0.5, y = oy + (1 - v[i].pos[1] / w) * vh * 0.5;
            if (!(fabs(x) < 1e7 && fabs(y) < 1e7)) ok = false;
            x0 = x < x0 ? x : x0, x1 = x > x1 ? x : x1;
            y0 = y < y0 ? y : y0, y1 = y > y1 ? y : y1;
        }
    }
    free(ids);
    free(v);
    if (!ok) return false;
    const double w = pass->d.width, h = pass->d.height;
    x0 = floor(x0) - kMargin, y0 = floor(y0) - kMargin, x1 = ceil(x1) + kMargin, y1 = ceil(y1) + kMargin;
    r[0] = (uint32_t)(x0 < 0 ? 0 : x0 > w ? w : x0);
    r[1] = (uint32_t)(y0 < 0 ? 0 : y0 > h ? h : y0);
    r[2] = (uint32_t)(x1 < 0 ? 0 : x1 > w ? w : x1);
    r[3] = (uint32_t)(y1 < 0 ? 0 : y1 > h ? h : y1);
    return true;
}

static bool run_draw(struct mfrp_pass *pass, const struct mfrp_draw_state *st, const struct mfrp_draw *dr, char *err,
                     size_t err_size) {
    const struct mfrp_pipeline *pl = st->pipeline;
    if (!mfcpu_pipeline_cpu(st->pipeline, err, err_size)) return false;
    const bool strip = dr->primitive == PRIM_TRIANGLE_STRIP || dr->primitive == PRIM_LINE_STRIP;
    const unsigned per = dr->primitive == PRIM_TRIANGLE ? 3 : dr->primitive == PRIM_LINE ? 2 : 1;
    const uint32_t chunk = strip ? dr->vertex_count : CHUNK - CHUNK % per;
    const uint32_t cap = chunk < dr->vertex_count ? chunk : dr->vertex_count;
    const bool expands = dr->primitive == PRIM_POINT || dr->primitive == PRIM_LINE || dr->primitive == PRIM_LINE_STRIP;
    uint32_t *ids = malloc((size_t)cap * 4);
    struct mfcpu_vertex *v = malloc((size_t)(expands ? cap * 5 : cap) * sizeof(*v));
    uint32_t(*tri)[3] = malloc((size_t)(cap * 2 + 2) * sizeof(*tri));
    bool ok = ids && v && tri;
    if (!ok) snprintf(err, err_size, "CPU: out of memory for a draw of %u vertices", dr->vertex_count);
    const bool draws = pl->d.rasterization_enabled && (pl->fs || pass->depth.p || pass->stencil.p);
    const uint64_t fragments_before = __atomic_load_n(&pass->fragments, __ATOMIC_RELAXED);
    float first_pos[3][4] = {{0}};
    unsigned first_tris = 0;
    for (uint32_t inst = 0; ok && inst < dr->instance_count; inst++)
        for (uint32_t first = 0; ok && first < dr->vertex_count; first += chunk) {
            const uint32_t n = dr->vertex_count - first < chunk ? dr->vertex_count - first : chunk;
            ok = read_ids(dr, dr->vertex_start + first, n, dr->indexed ? dr->base_vertex : 0, ids, err, err_size);
            ok = ok && mfcpu_shade_vertices(pl, st, ids, n, inst, dr->base_instance, dr->base_vertex, v, err, err_size);
            if (!ok || !draws) continue;
            const unsigned t = assemble(dr->primitive, st, ids, v, n, tri);
            if (!inst && !first && n)
                for (unsigned k = 0; k < 3 && k < n; k++)
                    memcpy(first_pos[k], v[k].pos, sizeof(first_pos[k]));
            if (!inst && !first) first_tris = t;
            ok = raster(pass, pl, st, v, (const uint32_t(*)[3])tri, t, err, err_size);
        }
    free(ids);
    free(v);
    free(tri);
    if (!ok) mfcpu_log("CPU: draw with %s failed: %s", pl->name, err);
    /* diagnostics: a draw that rasterises nothing (the login wallpaper's draw did), the first 16 */
    static uint32_t empty_logged;
    if (ok && draws && dr->vertex_count && __atomic_load_n(&pass->fragments, __ATOMIC_RELAXED) == fragments_before &&
        __atomic_add_fetch(&empty_logged, 1, __ATOMIC_RELAXED) <= 16)
        mfcpu_log("CPU: empty draw %s in %ux%u: prim %u, %u vertices%s, %u triangles; viewport %.0f,%.0f %.0fx%.0f "
                  "z %.2f..%.2f; scissor %u %u,%u %ux%u; v0 (%g %g %g %g) v1 (%g %g %g %g) v2 (%g %g %g %g)",
                  pl->name, pass->d.width, pass->d.height, dr->primitive, dr->vertex_count,
                  dr->indexed ? " indexed" : "", first_tris, st->viewport[0], st->viewport[1], st->viewport[2],
                  st->viewport[3], st->viewport[4], st->viewport[5], st->has_scissor, st->scissor[0], st->scissor[1],
                  st->scissor[2], st->scissor[3], first_pos[0][0], first_pos[0][1], first_pos[0][2], first_pos[0][3],
                  first_pos[1][0], first_pos[1][1], first_pos[1][2], first_pos[1][3], first_pos[2][0], first_pos[2][1],
                  first_pos[2][2], first_pos[2][3]);
    if (ok && draws && dr->vertex_count && __atomic_load_n(&pass->fragments, __ATOMIC_RELAXED) == fragments_before &&
        empty_logged <= 4) {
        dump_empty_draw(pl, st, dr);
        /* the vertex function's buffers as it read them: binding and the first 8 words at the binding */
        for (unsigned i = 0; i < MFCS_MAX_BUFFERS; i++) {
            const struct mfcs_buffer *b = &st->vs.buffers[i];
            struct mfcpu_buf r;
            if ((!b->handle && !b->bytes) || !mfcpu_resolve_buffer(b, &r) || !r.p) continue;
            float w[8] = {0};
            memcpy(w, r.p, r.size < sizeof(w) ? r.size : sizeof(w));
            mfcpu_log("CPU:   vs buffer %u: handle %u offset %u size %u bytes %u -> %u bytes: %g %g %g %g %g %g %g %g", i,
                      b->handle, b->offset, b->size, b->bytes_len, r.size, w[0], w[1], w[2], w[3], w[4], w[5], w[6],
                      w[7]);
        }
    }
    return ok;
}

/* ---- recording -------------------------------------------------------------- */

static void release(struct mfcpu_recorded_draw *r) {
    mfrp_pipeline_destroy(r->st.pipeline);
    free(r->bytes);
}

static bool record(struct mfrp_pass *pass, const struct mfcpu_recorded_copy *c, char *err, size_t err_size);

int mfrp_draw(struct mfrp_pass *pass, const struct mfrp_draw_state *st, const struct mfrp_draw *dr, char *err,
              size_t err_size) {
    if (!pass || !st || !dr) {
        snprintf(err, err_size, "CPU: draw without a pass");
        return 0;
    }
    if (mfrp_draw_ready(st, err, err_size) != 1) return 0;
    pass->draws++;
    if (dr->primitive > PRIM_TRIANGLE_STRIP) {
        snprintf(err, err_size, "CPU: primitive type %u", dr->primitive);
        return 0;
    }
    if (!dr->vertex_count || !dr->instance_count) return 1;
    struct mfcpu_recorded_copy c = {.st = *st, .dr = *dr};
    return record(pass, &c, err, err_size) ? 1 : 0;
}

/* One draw into the pass's recording: its state, its draw, and every setBytes buffer copied into one block
 * that the bindings point into. */
static bool record(struct mfrp_pass *pass, const struct mfcpu_recorded_copy *c, char *err, size_t err_size) {
    if (pass->rec_count == pass->rec_cap) {
        const uint32_t cap = pass->rec_cap ? pass->rec_cap * 2 : 16;
        struct mfcpu_recorded_draw *rec = realloc(pass->rec, (size_t)cap * sizeof(*rec));
        if (!rec) {
            snprintf(err, err_size, "CPU: out of memory recording a draw");
            return false;
        }
        pass->rec = rec;
        pass->rec_cap = cap;
    }
    struct mfcpu_recorded_draw *r = &pass->rec[pass->rec_count];
    r->st = c->st;
    r->dr = c->dr;
    r->bytes = NULL;
    r->bytes_len = 0;
    struct mfcs_buffer *copied[2 * MFCS_MAX_BUFFERS + 1];
    unsigned n = 0;
    size_t total = 0;
    for (unsigned i = 0; i < 2 * MFCS_MAX_BUFFERS + 1; i++) {
        struct mfcs_buffer *b = i == 2 * MFCS_MAX_BUFFERS ? &r->dr.index
                                : i < MFCS_MAX_BUFFERS    ? &r->st.vs.buffers[i]
                                                          : &r->st.fs.buffers[i - MFCS_MAX_BUFFERS];
        if (!b->bytes || !b->bytes_len) continue;
        copied[n++] = b;
        total += (b->bytes_len + 15u) & ~15u;
    }
    if (total) {
        r->bytes = malloc(total);
        r->bytes_len = (uint32_t)total;
        if (!r->bytes) {
            snprintf(err, err_size, "CPU: out of memory for %zu bytes of setBytes data", total);
            return false;
        }
        size_t at = 0;
        for (unsigned i = 0; i < n; i++) {
            memcpy(r->bytes + at, copied[i]->bytes, copied[i]->bytes_len);
            copied[i]->bytes = r->bytes + at;
            at += (copied[i]->bytes_len + 15u) & ~15u;
        }
    }
    mfcpu_pipeline_retain(r->st.pipeline);
    pass->rec_count++;
    return true;
}

bool mfcpu_pass_run_draws(struct mfrp_pass *pass, char *err, size_t err_size) {
    bool ok = true;
    for (uint32_t i = 0; i < pass->rec_count; i++) {
        struct mfcpu_recorded_draw *r = &pass->rec[i];
        if (ok) ok = run_draw(pass, &r->st, &r->dr, err, err_size);
        release(r);
    }
    free(pass->rec);
    pass->rec = NULL;
    pass->rec_count = pass->rec_cap = 0;
    return ok;
}
/* Diagnostics: the first n recorded draws, the recording kept (mfcpu_pass.c compares them with the GPU's). */
bool mfcpu_pass_run_first(struct mfrp_pass *pass, uint32_t n, char *err, size_t err_size) {
    bool ok = true;
    for (uint32_t i = 0; ok && i < n && i < pass->rec_count; i++)
        ok = run_draw(pass, &pass->rec[i].st, &pass->rec[i].dr, err, err_size);
    return ok;
}

void mfcpu_pass_drop_draws(struct mfrp_pass *pass) {
    for (uint32_t i = 0; i < pass->rec_count; i++)
        release(&pass->rec[i]);
    free(pass->rec);
    pass->rec = NULL;
    pass->rec_count = pass->rec_cap = 0;
}

void mfcpu_record_copy(const struct mfrp_pass *pass, struct mfcpu_recorded_set *out) {
    out->count = 0;
    for (uint32_t i = 0; i < pass->rec_count; i++) {
        const struct mfcpu_recorded_draw *r = &pass->rec[i];
        out->c[out->count] = (struct mfcpu_recorded_copy){.st = r->st, .dr = r->dr, .bytes = r->bytes,
                                                          .len = r->bytes_len};
        out->count++;
    }
}

void mfcpu_record_release(const struct mfcpu_recorded_set *set) {
    for (uint32_t i = 0; i < set->count; i++) mfrp_pipeline_destroy(set->c[i].st.pipeline);
}

