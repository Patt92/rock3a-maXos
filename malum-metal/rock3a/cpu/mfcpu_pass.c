/* mfcpu_pass.c - the mfrp render interface (mfcs.h) on the CPU back end: pipelines, passes, draws.
 *
 * Attachments are the plug-in's own memory (mfcpu_mem.c): a pass clears what it must clear when
 * it begins; its draws are recorded (mfcpu_draw.c) and run in order when it ends, writing their
 * fragments straight into the attachments, then the MSAA resolve runs. A pass is therefore
 * complete when mfrp_pass_end returns; tickets have nothing outstanding. Limitations (documented, logged where they are hit): points are squares
 * without [[point_coord]], lines are 1 pixel wide quads, layered passes draw to layer 0. */
#include "mfcpu_render.h"
#include "mfcpu_internal.h"
#include "mfcpu_mem.h"

#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "compiler/shader_enums.h"

static pthread_mutex_t translate_lock = PTHREAD_MUTEX_INITIALIZER;
static uint64_t stat_translations;

/* ---- pipelines --------------------------------------------------------------- */

static void to_air_constants(const struct mfcs_constants *in, struct mf_air_constants *out) {
    memset(out, 0, sizeof(*out));
    for (unsigned i = 0; i < MFCS_MAX_FUNCTION_CONSTANTS; i++)
        if (in->set[i / 64] >> (i % 64) & 1) mf_air_constant_set(out, i, in->bytes[i], MF_AIR_FC_BYTES);
}

static bool varying_slot(unsigned loc) {
    return loc != VARYING_SLOT_POS && loc != VARYING_SLOT_FACE && loc != VARYING_SLOT_PNTC &&
           loc != VARYING_SLOT_LAYER && loc != VARYING_SLOT_PRIMITIVE_ID;
}

/* Translate both functions (with the caller's linked functions, which only live for the call). */
static void translate(struct mfrp_pipeline *pl, const struct mfrp_pipeline_desc *d) {
    struct mf_air_varyings varyings;
    memset(&varyings, 0, sizeof(varyings));
    struct mf_air_constants *fc = malloc(sizeof(*fc));
    char err[384] = "";
    const uint64_t t0 = mfcpu_now_us();
    if (!fc) {
        snprintf(pl->err, sizeof(pl->err), "CPU: out of memory");
        pl->state = -1;
        return;
    }
    if (pl->has_vs_constants) to_air_constants(&pl->vs_constants, fc);
    pl->vs = mfcpu_translate(d->vs_bitcode, d->vs_size, d->vs_name, pl->has_vs_constants ? fc : NULL,
                             (const struct mf_air_linked_function *)d->vs_linked, d->vs_linked_count, &varyings,
                             &pl->vs_info, pl->vs_inline, err, sizeof(err));
    if (pl->vs && d->fs_bitcode) {
        if (pl->has_fs_constants) to_air_constants(&pl->fs_constants, fc);
        pl->fs = mfcpu_translate(d->fs_bitcode, d->fs_size, d->fs_name, pl->has_fs_constants ? fc : NULL,
                                 (const struct mf_air_linked_function *)d->fs_linked, d->fs_linked_count,
                                 &varyings, &pl->fs_info, pl->fs_inline, err, sizeof(err));
    }
    free(fc);
    __atomic_fetch_add(&stat_translations, 1, __ATOMIC_RELAXED);
    if (!pl->vs || (d->fs_bitcode && !pl->fs)) {
        snprintf(pl->err, sizeof(pl->err), "%s", err[0] ? err : "CPU: translation failed");
        pl->state = -1;
        mfcpu_log("CPU: pipeline %s not translated: %s", pl->name, pl->err);
        return;
    }
    pl->vars = 0;
    if (pl->fs)
        for (unsigned loc = 0; loc < MFCPU_MAX_IO; loc++) {
            if (!(pl->fs->inputs_read >> loc & 1) || !varying_slot(loc)) continue;
            const unsigned comps = pl->fs->input_comps[loc] ? pl->fs->input_comps[loc] : 4;
            for (unsigned c = 0; c < comps && c < 4; c++) {
                if (pl->vars == MFCPU_MAX_VARYING_COMPS) {
                    snprintf(pl->err, sizeof(pl->err), "CPU: %s reads more than %u varying components", pl->name,
                             MFCPU_MAX_VARYING_COMPS);
                    pl->state = -1;
                    return;
                }
                pl->var_loc[pl->vars] = (uint16_t)loc;
                pl->var_comp[pl->vars] = (uint8_t)c;
                pl->var_interp[pl->vars] = pl->fs->input_interp[loc];
                pl->vars++;
            }
        }
    pl->state = 1;
    mfcpu_log("CPU: pipeline %s ready (vs %u, fs %u instructions, %u varyings, %llu us)", pl->name, pl->vs->count,
              pl->fs ? pl->fs->count : 0, pl->vars, (unsigned long long)(mfcpu_now_us() - t0));
}

/* Deferred pipelines with the same description are one pipeline (mfcs.h); kept for the process. */
static struct mfrp_pipeline *deferred;

static bool same_desc(const struct mfrp_pipeline *pl, const struct mfrp_pipeline_desc *d) {
    struct mfrp_pipeline_desc a = pl->d, b = *d;
    a.vs_constants = a.fs_constants = b.vs_constants = b.fs_constants = NULL;
    if (memcmp(&a, &b, sizeof(a))) return false;
    if (!!d->vs_constants != pl->has_vs_constants || !!d->fs_constants != pl->has_fs_constants) return false;
    if (d->vs_constants && memcmp(d->vs_constants, &pl->vs_constants, sizeof(pl->vs_constants))) return false;
    if (d->fs_constants && memcmp(d->fs_constants, &pl->fs_constants, sizeof(pl->fs_constants))) return false;
    return true;
}

struct mfrp_pipeline *mfrp_pipeline_create(const struct mfrp_pipeline_desc *d, char *err, size_t err_size) {
    if (!d || !d->vs_bitcode) {
        snprintf(err, err_size, "CPU: pipeline without a vertex function");
        return NULL;
    }
    for (unsigned i = 0; i < MFRP_MAX_RTS; i++) {
        const struct mfrp_color_desc *c = &d->color[i];
        if (!c->pixel_format) continue;
        if (!mfcpu_format_supported(c->pixel_format)) {
            snprintf(err, err_size, "CPU: colour attachment %u format %u not supported", i, c->pixel_format);
            return NULL;
        }
        if (c->blend && (c->src_rgb > 14 || c->dst_rgb > 14 || c->src_a > 14 || c->dst_a > 14)) {
            snprintf(err, err_size, "CPU: dual-source blending is not supported");
            return NULL;
        }
    }
    if (d->defer_translation) {
        pthread_mutex_lock(&translate_lock);
        for (struct mfrp_pipeline *p = deferred; p; p = p->next)
            if (same_desc(p, d)) {
                pthread_mutex_unlock(&translate_lock);
                return p;
            }
        pthread_mutex_unlock(&translate_lock);
    }
    struct mfrp_pipeline *pl = calloc(1, sizeof(*pl));
    if (!pl) {
        snprintf(err, err_size, "CPU: out of memory");
        return NULL;
    }
    pl->d = *d;
    pl->refs = 1;
    pl->d.vs_linked = pl->d.fs_linked = NULL;
    pl->d.vs_linked_count = pl->d.fs_linked_count = 0;
    pl->d.vs_constants = pl->d.fs_constants = NULL;
    snprintf(pl->name, sizeof(pl->name), "%s/%s", d->vs_name ? d->vs_name : "?", d->fs_name ? d->fs_name : "-");
    if (d->vs_constants) {
        pl->vs_constants = *d->vs_constants;
        pl->has_vs_constants = true;
    }
    if (d->fs_constants) {
        pl->fs_constants = *d->fs_constants;
        pl->has_fs_constants = true;
    }
    if (d->defer_translation) {
        /* translated at its first draw (the bitcode stays mapped; linked functions are not taken) */
        pl->cached = true;
        pthread_mutex_lock(&translate_lock);
        pl->next = deferred;
        deferred = pl;
        pthread_mutex_unlock(&translate_lock);
        return pl;
    }
    translate(pl, d);
    if (pl->state < 0) {
        snprintf(err, err_size, "%s", pl->err);
        pl->cached = false;
        mfrp_pipeline_destroy(pl);
        return NULL;
    }
    return pl;
}

void mfcpu_pipeline_retain(struct mfrp_pipeline *p) {
    if (p && !p->cached) __atomic_add_fetch(&p->refs, 1, __ATOMIC_RELAXED);
}

void mfrp_pipeline_destroy(struct mfrp_pipeline *p) {
    if (!p || p->cached || __atomic_sub_fetch(&p->refs, 1, __ATOMIC_ACQ_REL) > 0) return;
    mfcpu_prog_free(p->vs);
    mfcpu_prog_free(p->fs);
    free(p);
}

static bool ready(struct mfrp_pipeline *pl, char *err, size_t err_size) {
    if (!pl) {
        snprintf(err, err_size, "CPU: draw without a pipeline");
        return false;
    }
    if (__atomic_load_n(&pl->state, __ATOMIC_ACQUIRE) == 0) {
        pthread_mutex_lock(&translate_lock);
        if (pl->state == 0) translate(pl, &pl->d);
        pthread_mutex_unlock(&translate_lock);
    }
    if (pl->state < 0) {
        snprintf(err, err_size, "%s", pl->err);
        return false;
    }
    return true;
}

int mfrp_draw_ready(const struct mfrp_draw_state *st, char *err, size_t err_size) {
    return st && ready(st->pipeline, err, err_size) ? 1 : -1;
}

int mfrp_can_join(struct mfrp_pipeline *pipeline) {
    (void)pipeline;
    return 0;
}

void mfrp_set_compile_threads(unsigned n) {
    (void)n; /* translation happens on the drawing thread: it takes milliseconds on the CPU path */
}
unsigned mfrp_cancel_background(void) {
    return 0;
}
void mfrp_debug_counts(uint64_t *translations, uint64_t *compiles, uint32_t *queued, uint32_t *threads) {
    if (translations) *translations = stat_translations;
    if (compiles) *compiles = stat_translations;
    if (queued) *queued = 0;
    if (threads) *threads = 0;
}
uint32_t mfrp_debug_pipeline_state(struct mfrp_pipeline *p, int *translated) {
    if (translated) *translated = p ? p->state : -1;
    return p && p->state > 0;
}

/* Depth32Float_Stencil8: 8-byte texels, depth (float) then stencil, in one plane. */
uint32_t mfrp_zs_pitch(uint32_t width, uint32_t height) {
    (void)height;
    return width * 8u;
}

/* ---- passes ----------------------------------------------------------------- */

static bool target(const struct mfrp_attachment *a, const struct mfrp_pass_desc *d, struct mfcpu_target *t,
                   const char *what, char *err, size_t err_size) {
    memset(t, 0, sizeof(*t));
    if (!a->pixel_format || !a->handle) return true;
    t->format = a->pixel_format;
    t->bpp = mfcpu_format_bytes(a->pixel_format);
    if (!t->bpp) {
        snprintf(err, err_size, "CPU: %s attachment format %u not supported", what, a->pixel_format);
        return false;
    }
    t->width = a->width ? a->width : d->width;
    t->height = a->height ? a->height : d->height;
    t->pitch = a->pitch;
    t->ms = d->samples == 4;
    const uint64_t rows = (uint64_t)t->height * (t->ms ? 2u : 1u);
    t->p = mfcpu_mem_host(a->handle, a->offset, rows * t->pitch, NULL);
    if (!t->p || t->pitch < t->width * t->bpp * (t->ms ? 2u : 1u)) {
        snprintf(err, err_size, "CPU: %s attachment (handle %u, %ux%u pitch %u) is not mapped", what, a->handle,
                 t->width, t->height, t->pitch);
        return false;
    }
    if (t->ms && a->resolve_handle) {
        t->resolve = mfcpu_mem_host(a->resolve_handle, a->resolve_offset, (uint64_t)a->resolve_pitch * t->height,
                                    NULL);
        t->resolve_pitch = a->resolve_pitch;
        t->do_resolve = a->resolve && t->resolve;
    }
    return true;
}

struct mfrp_pass *mfrp_pass_begin(const struct mfrp_pass_desc *d, char *err, size_t err_size) {
    struct mfrp_pass *pass = calloc(1, sizeof(*pass));
    if (!pass) {
        snprintf(err, err_size, "CPU: out of memory");
        return NULL;
    }
    pass->d = *d;
    pass->started = mfcpu_now_us();
    if (d->samples > 1 && d->samples != 4) {
        snprintf(err, err_size, "CPU: %u samples per pixel (1 or 4)", d->samples);
        free(pass);
        return NULL;
    }
    bool ok = true;
    static const char *names[] = {"colour 0", "colour 1", "colour 2", "colour 3"};
    for (unsigned i = 0; ok && i < MFRP_MAX_RTS; i++)
        ok = target(&d->color[i], d, &pass->color[i], names[i], err, err_size);
    ok = ok && target(&d->depth, d, &pass->depth, "depth", err, err_size);
    ok = ok && target(&d->stencil, d, &pass->stencil, "stencil", err, err_size);
    if (!ok) {
        mfcpu_log("CPU: pass not begun: %s", err);
        free(pass);
        return NULL;
    }
    /* the render area cannot be larger than an attachment */
    const struct mfcpu_target *all[] = {&pass->color[0], &pass->color[1], &pass->color[2], &pass->color[3],
                                        &pass->depth, &pass->stencil};
    for (unsigned i = 0; i < 6; i++) {
        if (!all[i]->p) continue;
        if (all[i]->width < pass->d.width) pass->d.width = all[i]->width;
        if (all[i]->height < pass->d.height) pass->d.height = all[i]->height;
    }
    const uint32_t w = pass->d.width, h = pass->d.height;
    for (unsigned i = 0; i < MFRP_MAX_RTS; i++)
        if (pass->color[i].p && d->color[i].load == 2) mfcpu_clear_target(&pass->color[i], w, h, d->color[i].clear, false, false);
    const bool zs_shared = pass->depth.p && pass->depth.p == pass->stencil.p;
    if (pass->depth.p && d->depth.load == 2) mfcpu_clear_target(&pass->depth, w, h, d->depth.clear, true, false);
    if (pass->stencil.p && d->stencil.load == 2)
        mfcpu_clear_target(&pass->stencil, w, h, d->stencil.clear, false, true);
    else if (zs_shared && pass->stencil.p && d->depth.load == 2 && d->stencil.load == 0)
        mfcpu_clear_target(&pass->stencil, w, h, d->depth.clear, false, true);
    if (d->layers > 1 && !pass->warned_layers) {
        pass->warned_layers = true;
        mfcpu_log("CPU: layered pass (%u layers) drawn to layer 0", d->layers);
    }
    return pass;
}

void mfrp_track_output(struct mfrp_pass *pass, struct mfrp_output output) {
    if (!pass) return;
    pass->output = output;
    pass->has_output = output.mark != NULL;
}
void mfrp_pass_set_prepare_split(struct mfrp_pass *pass, void (*prepare)(void *), void *ctx) {
    (void)pass, (void)prepare, (void)ctx; /* a CPU pass never splits into jobs */
}
void mfrp_ws_bound_draws(struct mfrp_pass *pass, mfrp_ws_lookup lookup, void *ctx) {
    (void)pass, (void)lookup, (void)ctx;
}

int mfrp_pass_set_color_store(struct mfrp_pass *pass, unsigned index, uint8_t store, uint8_t resolve, char *err,
                              size_t err_size) {
    (void)store;
    if (!pass || index >= MFRP_MAX_RTS || !pass->color[index].p) {
        snprintf(err, err_size, "CPU: the pass has no colour attachment %u", index);
        return 0;
    }
    if (resolve && !pass->color[index].resolve) {
        snprintf(err, err_size, "CPU: colour attachment %u has no resolve texture", index);
        return 0;
    }
    pass->color[index].do_resolve = resolve && pass->color[index].ms;
    return 1;
}
int mfrp_pass_set_zs_store(struct mfrp_pass *pass, uint8_t stencil, uint8_t store) {
    (void)pass, (void)stencil, (void)store; /* depth and stencil are always in memory */
    return 1;
}
int mfrp_pass_barrier(struct mfrp_pass *pass, char *err, size_t err_size) {
    (void)err, (void)err_size;
    if (pass) pass->barriers++; /* every draw is in memory when it returns */
    return 1;
}
uint32_t mfrp_debug_pass_barriers(const struct mfrp_pass *pass) {
    return pass ? pass->barriers : 0;
}

void mfrp_enqueue(struct mfrp_pass *pass, struct mfrp_ticket *ticket) {
    (void)pass, (void)ticket; /* the pass is done when mfrp_pass_end returns */
}
int mfrp_finish(struct mfrp_ticket *ticket) {
    return !ticket || !ticket->failed;
}
void mfrp_wait_resource(uint32_t handle) {
    (void)handle;
}
void mfrp_desktop_barrier(void) {}

void mfrp_pass_abort(struct mfrp_pass *pass) {
    if (!pass) return;
    mfcpu_pass_drop_draws(pass);
    free(pass);
}

int mfrp_pass_end_mip(struct mfrp_pass *pass, const struct mfcs_texture *root, uint64_t next_gen,
                      uint64_t *gpu_us, char *err, size_t err_size) {
    (void)root, (void)next_gen;
    if (!pass) return 0;
    if (!mfcpu_pass_run_draws(pass, err, err_size)) {
        free(pass);
        return 0;
    }
    for (unsigned i = 0; i < MFRP_MAX_RTS; i++)
        mfcpu_resolve_target(&pass->color[i], pass->d.width, pass->d.height);
    if (pass->has_output)
        pass->output.mark(pass->output.sid, pass->output.width, pass->output.height, 0, 0, pass->output.width,
                          pass->output.height);
    const uint64_t us = mfcpu_now_us() - pass->started;
    if (gpu_us) *gpu_us = us;
    if (us > 100000)
        mfcpu_log("CPU: slow pass %ux%u: %u draws, %llu fragments, %llu us", pass->d.width, pass->d.height,
                  pass->draws, (unsigned long long)pass->fragments, (unsigned long long)us);
    free(pass);
    return 1;
}

int mfrp_pass_end(struct mfrp_pass *pass, uint64_t *gpu_us, char *err, size_t err_size) {
    return mfrp_pass_end_mip(pass, NULL, 0, gpu_us, err, err_size);
}

uint32_t mfrp_debug_last_vb_stride(void) {
    return 0;
}
