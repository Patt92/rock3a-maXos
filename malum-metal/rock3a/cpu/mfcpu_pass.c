/* mfcpu_pass.c - the mfrp render interface (mfcs.h) on the CPU back end: pipelines, passes, draws.
 *
 * Attachments are the plug-in's own memory (mfcpu_mem.c). A pass's draws are recorded (mfcpu_draw.c);
 * when it ends, it runs on the Mali-G52 if the build has the GPU path (MFCPU_WITH_MALI, mali/mfmali.h)
 * and every draw is supported there, else on the CPU: the clears, then the draws in order writing their
 * fragments straight into the attachments, then the MSAA resolve. A pass is therefore
 * complete when mfrp_pass_end returns; tickets have nothing outstanding. Limitations (documented, logged where they are hit): points are squares
 * without [[point_coord]], lines are 1 pixel wide quads, layered passes draw to layer 0. */
#include "mfcpu_render.h"
#include "mfcpu_internal.h"
#include "mfcpu_mem.h"

#include <pthread.h>
#ifdef __APPLE__
#include <pthread/qos.h>
#endif
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

#include "compiler/shader_enums.h"
#ifdef MFCPU_WITH_MALI
#include "mfmali.h"
#endif

int mfcpu_gpu_ready(void) {
#ifdef MFCPU_WITH_MALI
    return mfmali_dev_ready();
#else
    return 0;
#endif
}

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

#ifdef MFCPU_WITH_MALI
/* Diagnostics: the function constants of the first 32 pipelines the Mali compiler refused, for
 * reproducing their compile on the host (malum-metal/rock3a/mali/mali_pipe_survey.c). File:
 * "MFPIPE02", vs name[64], fs name[64], has_vs, has_fs (u32 each), the colour targets' pixel formats
 * (u32 each, MFRP_MAX_RTS: a fragment function that reads its target is compiled for that format), vs
 * constants, fs constants. */
static void dump_constants_to(const struct mfrp_pipeline *pl, const char *path) {
    FILE *f = fopen(path, "wb");
    if (!f) return;
    char names[2][64] = {{0}};
    snprintf(names[0], sizeof(names[0]), "%s", pl->d.vs_name ? pl->d.vs_name : "");
    snprintf(names[1], sizeof(names[1]), "%s", pl->d.fs_name ? pl->d.fs_name : "");
    const uint32_t has[2] = {pl->has_vs_constants, pl->has_fs_constants};
    uint32_t formats[MFRP_MAX_RTS];
    for (unsigned i = 0; i < MFRP_MAX_RTS; i++)
        formats[i] = pl->d.color[i].pixel_format;
    fwrite("MFPIPE02", 8, 1, f);
    fwrite(names, sizeof(names), 1, f);
    fwrite(has, sizeof(has), 1, f);
    fwrite(formats, sizeof(formats), 1, f);
    fwrite(&pl->vs_constants, sizeof(pl->vs_constants), 1, f);
    fwrite(&pl->fs_constants, sizeof(pl->fs_constants), 1, f);
    fclose(f);
    mfcpu_log("GPU: constants of %s written to %s", pl->name, path);
}

static void dump_constants(const struct mfrp_pipeline *pl) {
    static uint32_t dumped;
    const uint32_t n = __atomic_fetch_add(&dumped, 1, __ATOMIC_RELAXED);
    if (n >= 32) return; /* also the shader cache's input (mfmali_cache.h) */
    char path[64];
    snprintf(path, sizeof(path), "/private/tmp/mfmali-pipe-%u.bin", n);
    dump_constants_to(pl, path);
}

/* Diagnostics (knob X, mfmali_dev.h): the AIR and constants of the pipelines a process builds (its first 64), as
 * the host survey reads them: /private/tmp/mfair/<function>.bc and <vertex>-<fragment>.pipe. Functions an
 * application stitches at run time exist nowhere else. */
static void dump_air(const struct mfrp_pipeline *pl, const struct mfrp_pipeline_desc *d) {
    static uint32_t dumped;
    if (!mfmali_knob('X') || __atomic_fetch_add(&dumped, 1, __ATOMIC_RELAXED) >= 64) return;
    mkdir("/private/tmp/mfair", 0777);
    const char *names[2] = {d->vs_name, d->fs_name};
    const void *code[2] = {d->vs_bitcode, d->fs_bitcode};
    const size_t size[2] = {d->vs_size, d->fs_size};
    char path[224];
    for (unsigned i = 0; i < 2; i++) {
        if (!names[i] || !code[i] || strchr(names[i], '/')) continue;
        snprintf(path, sizeof(path), "/private/tmp/mfair/%.80s.bc", names[i]);
        FILE *f = access(path, F_OK) ? fopen(path, "wb") : NULL;
        if (!f) continue;
        fwrite(code[i], size[i], 1, f);
        fclose(f);
    }
    snprintf(path, sizeof(path), "/private/tmp/mfair/%.80s-%.80s.pipe", d->vs_name ? d->vs_name : "", d->fs_name ? d->fs_name : "");
    if (!strchr(path + 19, '/') && access(path, F_OK)) dump_constants_to(pl, path);
    mfcpu_log("GPU: AIR of %s in /private/tmp/mfair (%u + %u linked functions)", pl->name, d->vs_linked_count,
              d->fs_linked_count);
}
#endif

#ifdef MFCPU_WITH_MALI
/* GPU programs of WindowServer's (deferred) pipelines are compiled on one background thread: QuartzCore's
 * largest fixed_frag_lph_cpf specialisations take minutes in the Bifrost compiler on the A55 (19 s and
 * 520 MB on the host), and translate() runs on the drawing thread. Until a program is there its draws stay on
 * the CPU (mfmali_draw.c reads pl->mali with acquire). Deferred pipelines live for the process and their
 * bitcode stays mapped, so the job needs no copies. */
struct mali_job {
    struct mali_job *next;
    struct mfrp_pipeline *pl;
};
static pthread_mutex_t mali_jobs_lock = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t mali_jobs_cond = PTHREAD_COND_INITIALIZER;
static struct mali_job *mali_jobs, **mali_jobs_tail = &mali_jobs;
static bool mali_worker_running;

static void build_mali(struct mfrp_pipeline *pl, const struct mfrp_pipeline_desc *d, bool background) {
    struct mf_air_constants *vfc = calloc(1, sizeof(*vfc)), *ffc = calloc(1, sizeof(*ffc));
    char err[sizeof(pl->mali_err)] = "";
    const uint64_t t0 = mfcpu_now_us();
    struct mfmali_program *p = NULL;
    if (vfc && ffc) {
        if (pl->has_vs_constants) to_air_constants(&pl->vs_constants, vfc);
        if (pl->has_fs_constants) to_air_constants(&pl->fs_constants, ffc);
        p = mfmali_program_build(d, pl->has_vs_constants ? vfc : NULL, pl->has_fs_constants ? ffc : NULL, err,
                                 sizeof(err));
    } else {
        snprintf(err, sizeof(err), "GPU: out of memory");
    }
    free(vfc);
    free(ffc);
    dump_air(pl, d);
    if (!p) {
        memcpy(pl->mali_err, err, sizeof(err));
        mfcpu_log("CPU: pipeline %s stays on the CPU: %s", pl->name, err);
        dump_constants(pl);
    } else {
        __atomic_store_n(&pl->mali, p, __ATOMIC_RELEASE);
        mfcpu_log("GPU: pipeline %s compiled for the Mali-G52%s (%llu us)", pl->name,
                  background ? " in the background" : "", (unsigned long long)(mfcpu_now_us() - t0));
    }
}

static void *mali_worker(void *arg) {
    (void)arg;
#ifdef __APPLE__
    pthread_setname_np("mfmali compile");
    pthread_set_qos_class_self_np(QOS_CLASS_UTILITY, 0); /* below the drawing threads */
#endif
    for (;;) {
        pthread_mutex_lock(&mali_jobs_lock);
        while (!mali_jobs)
            pthread_cond_wait(&mali_jobs_cond, &mali_jobs_lock);
        struct mali_job *job = mali_jobs;
        mali_jobs = job->next;
        if (!mali_jobs) mali_jobs_tail = &mali_jobs;
        pthread_mutex_unlock(&mali_jobs_lock);
        build_mali(job->pl, &job->pl->d, true);
        free(job);
    }
    return NULL;
}

/* Queue pl's GPU program; false when no job or thread could be made (the caller compiles it then). */
static bool queue_mali(struct mfrp_pipeline *pl) {
    struct mali_job *job = calloc(1, sizeof(*job));
    if (!job) return false;
    job->pl = pl;
    snprintf(pl->mali_err, sizeof(pl->mali_err), "GPU: %s is still being compiled for the Mali-G52", pl->name);
    pthread_mutex_lock(&mali_jobs_lock);
    if (!mali_worker_running) {
        pthread_t t;
        pthread_attr_t attr;
        pthread_attr_init(&attr);
        pthread_attr_setdetachstate(&attr, PTHREAD_CREATE_DETACHED);
        pthread_attr_setstacksize(&attr, 8u << 20); /* the compiler recurses deeply on large shaders */
        mali_worker_running = pthread_create(&t, &attr, mali_worker, NULL) == 0;
        pthread_attr_destroy(&attr);
        if (!mali_worker_running) {
            pthread_mutex_unlock(&mali_jobs_lock);
            free(job);
            return false;
        }
    }
    *mali_jobs_tail = job;
    mali_jobs_tail = &job->next;
    pthread_cond_signal(&mali_jobs_cond);
    pthread_mutex_unlock(&mali_jobs_lock);
    return true;
}
#endif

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
#ifdef MFCPU_WITH_MALI
    /* deferred pipelines (WindowServer) in the background; others, with linked functions that only live for
     * this call, here */
    if (pl->vs && mfmali_dev_ready() &&
        !(pl->cached && !d->vs_linked_count && !d->fs_linked_count && queue_mali(pl)))
        build_mali(pl, d, false);
#endif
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
#ifdef MFCPU_WITH_MALI
    mfmali_program_free(p->mali);
#endif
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

/* The load actions' clears, done when the pass runs on the CPU (nothing reads the attachments before). */
static void clear_targets(struct mfrp_pass *pass) {
    const struct mfrp_pass_desc *d = &pass->d;
    const uint32_t w = d->width, h = d->height;
    for (unsigned i = 0; i < MFRP_MAX_RTS; i++)
        if (pass->color[i].p && d->color[i].load == 2) mfcpu_clear_target(&pass->color[i], w, h, d->color[i].clear, false, false);
    const bool zs_shared = pass->depth.p && pass->depth.p == pass->stencil.p;
    if (pass->depth.p && d->depth.load == 2) mfcpu_clear_target(&pass->depth, w, h, d->depth.clear, true, false);
    if (pass->stencil.p && d->stencil.load == 2)
        mfcpu_clear_target(&pass->stencil, w, h, d->stencil.clear, false, true);
    else if (zs_shared && pass->stencil.p && d->depth.load == 2 && d->stencil.load == 0)
        mfcpu_clear_target(&pass->stencil, w, h, d->depth.clear, false, true);
}

#ifdef MFCPU_WITH_MALI
static uint64_t stat_gpu_passes, stat_cpu_passes;

/* 1 the GPU drew the pass, 0 the CPU must draw it. A failed fragment job is logged (the first 16) and the
 * pass drawn again on the CPU: tiles the GPU wrote before it failed may then be blended twice, a visible
 * error that is still better than a pass left half drawn. Logs every 256th pass and each new reason. */
/* Diagnostics: the first draw of each pipeline into each target width - target, primitive, vertices and the
 * first two textures (to find which pipeline draws what, e.g. the wallpaper). At most 160 lines. */
static void note_first_draws(const struct mfrp_pass *pass) {
    static const void *seen[160];
    static uint32_t seen_w[160], nseen;
    for (uint32_t i = 0; i < pass->rec_count && nseen < 160; ++i) {
        const struct mfcpu_recorded_draw *r = &pass->rec[i];
        bool known = false;
        for (uint32_t k = 0; k < nseen && !known; ++k)
            known = seen[k] == r->st.pipeline && seen_w[k] == pass->d.width;
        if (known) continue;
        seen[nseen] = r->st.pipeline;
        seen_w[nseen++] = pass->d.width;
        char tex[160] = "";
        int n = 0;
        for (unsigned k = 0; k < MFCS_MAX_TEXTURES && n >= 0 && (size_t)n < sizeof(tex); ++k) {
            const struct mfcs_texture *t = &r->st.fs.textures[k];
            if (t->handle)
                n += snprintf(tex + n, sizeof(tex) - (size_t)n, " tex%u %ux%u fmt %u", k, t->width, t->height,
                              t->pixel_format);
        }
        mfcpu_log("GPU: first draw of %s into %ux%u fmt %u: prim %u, %u vertices;%s%s", r->st.pipeline->name,
                  pass->d.width, pass->d.height, pass->d.color[0].pixel_format, r->dr.primitive, r->dr.vertex_count,
                  tex[0] ? tex : " no textures",
                  __atomic_load_n(&r->st.pipeline->mali, __ATOMIC_ACQUIRE) ? "" : " (no GPU program yet)");
    }
}

/* Diagnostics: the first 40 passes that sample a texture of at least 3840 pixels (the login wallpaper's
 * YCbCr planes): target, draws, the first such draw's scissor and where the pass ran (result: 1 GPU, 0 CPU, -1
 * GPU failed and drawn again). For the first two every draw is logged and the framebuffer is written once drawn
 * (returns true then). */
static bool note_wallpaper_pass(const struct mfrp_pass *pass, int result) {
    static uint32_t noted;
    if (noted >= 40) return false;
    for (uint32_t i = 0; i < pass->rec_count; ++i)
        for (unsigned k = 0; k < MFCS_MAX_TEXTURES; ++k)
            if (pass->rec[i].st.fs.textures[k].handle && pass->rec[i].st.fs.textures[k].width >= 3840) {
                const uint32_t *sc = pass->rec[i].st.scissor;
                mfcpu_log("GPU: wallpaper pass %u: %ux%u format %u load %u, %u draws, draw %u scissor %u %u,%u %ux%u, "
                          "result %d", noted, pass->d.width, pass->d.height, pass->d.color[0].pixel_format,
                          pass->d.color[0].load, pass->rec_count, i, pass->rec[i].st.has_scissor, sc[0], sc[1], sc[2],
                          sc[3], result);
                if (noted++ >= 2) return false;
                for (uint32_t j = 0; j < pass->rec_count && j < 64; ++j) {
                    const struct mfcpu_recorded_draw *r = &pass->rec[j];
                    const struct mfrp_color_desc *c = &r->st.pipeline->d.color[0];
                    char tex[160] = "";
                    int n = 0;
                    for (unsigned t = 0; t < MFCS_MAX_TEXTURES && n >= 0 && (size_t)n < sizeof(tex); ++t) {
                        const struct mfcs_texture *x = &r->st.fs.textures[t];
                        if (x->handle && x->width > 1)
                            n += snprintf(tex + n, sizeof(tex) - (size_t)n, " tex%u %ux%u/%u", t, x->width, x->height,
                                          x->pixel_format);
                    }
                    mfcpu_log("GPU:   draw %u %s: %u vertices, scissor %u,%u %ux%u, blend %u (%u %u %u / %u %u %u) "
                              "mask %u;%s", j, r->st.pipeline->name, r->dr.vertex_count, r->st.scissor[0],
                              r->st.scissor[1], r->st.scissor[2], r->st.scissor[3], c->blend, c->src_rgb, c->dst_rgb,
                              c->op_rgb, c->src_a, c->dst_a, c->op_a, c->write_mask, tex);
                }
                return true;
            }
    return false;
}

static int run_on_gpu(struct mfrp_pass *pass) {
    static uint32_t failures;
    static char last_reason[768];
    char why[768] = "";
    note_first_draws(pass);
    const uint64_t t0 = mfcpu_now_us();
    const int r = mfmali_pass_run(pass, why, sizeof(why));
    pass->shot_after |= note_wallpaper_pass(pass, r);
    if (r == 1 && !stat_gpu_passes)
        mfcpu_log("GPU: first pass on the Mali-G52: %ux%u, %u draws, %llu us", pass->d.width, pass->d.height,
                  pass->rec_count, (unsigned long long)(mfcpu_now_us() - t0));
    const uint64_t gpu = r == 1 ? __atomic_add_fetch(&stat_gpu_passes, 1, __ATOMIC_RELAXED) : stat_gpu_passes;
    const uint64_t cpu = r == 0 ? __atomic_add_fetch(&stat_cpu_passes, 1, __ATOMIC_RELAXED) : stat_cpu_passes;
    if (r == 0 && strcmp(why, last_reason)) {
        snprintf(last_reason, sizeof(last_reason), "%s", why);
        mfcpu_log("CPU: pass %ux%u with %u draws on the CPU: %s", pass->d.width, pass->d.height, pass->rec_count, why);
    }
    if (r < 0 && __atomic_add_fetch(&failures, 1, __ATOMIC_RELAXED) <= 16) mfcpu_log("%s; CPU: drawn again", why);
    if (((gpu + cpu) & 255u) == 0 && r >= 0)
        mfcpu_log("GPU: %llu passes on the Mali-G52, CPU: %llu passes, %u GPU failures", (unsigned long long)gpu,
                  (unsigned long long)cpu, failures);
    return r == 1;
}
#endif

/* Diagnostics (knob C, mfmali_dev.h): a pass of at most 512x512 with a second colour attachment or a stencil
 * attachment is drawn on the GPU and then again on the CPU from the same start. The colour attachments are
 * compared, the CPU's result stays, the first 12 such passes are logged in full and the first 6 that differ
 * are written to /private/tmp/mfcmp-N.bin: "MFCMP001", width, height, attachments; per attachment format,
 * pitch, bytes (u32 each); then per attachment its rows before the pass, after the GPU and after the CPU. */
struct compare {
    uint8_t *before[MFRP_MAX_RTS], *gpu[MFRP_MAX_RTS];
    size_t bytes[MFRP_MAX_RTS];
    uint32_t serial;
    bool on;
};

static void compare_free(struct compare *c) {
    for (unsigned i = 0; i < MFRP_MAX_RTS; i++) {
        free(c->before[i]);
        free(c->gpu[i]);
    }
    memset(c, 0, sizeof(*c));
}

static void compare_begin(const struct mfrp_pass *pass, struct compare *c) {
    memset(c, 0, sizeof(*c));
#ifdef MFCPU_WITH_MALI
    static uint32_t serial;
    if (!mfmali_knob('C') || pass->d.width > 512 || pass->d.height > 512 ||
        (!pass->color[1].p && !pass->d.stencil.pixel_format))
        return;
    for (unsigned i = 0; i < MFRP_MAX_RTS; i++) {
        if (!pass->color[i].p) continue;
        c->bytes[i] = (size_t)pass->d.color[i].pitch * pass->d.height;
        c->before[i] = malloc(c->bytes[i]);
        c->gpu[i] = malloc(c->bytes[i]);
        if (!c->before[i] || !c->gpu[i]) {
            compare_free(c);
            return;
        }
        memcpy(c->before[i], pass->color[i].p, c->bytes[i]);
    }
    c->serial = __atomic_add_fetch(&serial, 1, __ATOMIC_RELAXED);
    c->on = true;
    if (c->serial <= 12) {
        char what[32];
        snprintf(what, sizeof(what), "compared #%u", c->serial);
        mfmali_log_pass(pass, what);
    }
#endif
}

/* The GPU drew the pass: its result is kept aside and the attachments are put back for the CPU. */
static void compare_gpu_done(const struct mfrp_pass *pass, struct compare *c) {
    for (unsigned i = 0; i < MFRP_MAX_RTS; i++) {
        if (!c->before[i]) continue;
        memcpy(c->gpu[i], pass->color[i].p, c->bytes[i]);
        memcpy(pass->color[i].p, c->before[i], c->bytes[i]);
    }
}

static float half_value(uint16_t h) {
    const int e = h >> 10 & 31, m = h & 1023;
    const float v = e == 0 ? (float)m / 16777216.0f : e == 31 ? 65536.0f : (float)(m + 1024) * (float)(1u << e) / 33554432.0f;
    return h & 0x8000 ? -v : v;
}

/* The largest channel difference of two pixels, in thousandths of the channel's range (floats: of 1.0). */
static uint32_t pixel_delta(uint32_t format, unsigned bpp, const uint8_t *a, const uint8_t *b) {
    uint32_t worst = 0;
    if (format == 115 || format == 65 || format == 25) { /* RGBA16Float, RG16Float, R16Float */
        for (unsigned k = 0; k + 2 <= bpp; k += 2) {
            uint16_t x, y;
            memcpy(&x, a + k, 2);
            memcpy(&y, b + k, 2);
            const float d = half_value(x) - half_value(y);
            const uint32_t t = (uint32_t)((d < 0 ? -d : d) * 1000.0f);
            if (t > worst) worst = t;
        }
    } else if ((format == 94 || format == 90) && bpp == 4) { /* 10-bit colour, 2-bit alpha */
        uint32_t x, y;
        memcpy(&x, a, 4);
        memcpy(&y, b, 4);
        for (unsigned k = 0; k < 4; k++) {
            const int range = k < 3 ? 1023 : 3;
            const int d = (int)(x >> (10 * k) & (uint32_t)range) - (int)(y >> (10 * k) & (uint32_t)range);
            const uint32_t t = (uint32_t)(d < 0 ? -d : d) * 1000u / (uint32_t)range;
            if (t > worst) worst = t;
        }
    } else {
        for (unsigned k = 0; k < bpp; k++) {
            const int d = (int)a[k] - (int)b[k];
            const uint32_t t = (uint32_t)(d < 0 ? -d : d) * 1000u / 255u;
            if (t > worst) worst = t;
        }
    }
    return worst;
}

/* c->gpu against the attachments as they are now (the CPU's result); true if a pixel differs. `what` names
 * the comparison in the log line. */
static bool compare_targets(const struct mfrp_pass *pass, const struct compare *c, const char *what) {
    bool differs = false;
    for (unsigned i = 0; i < MFRP_MAX_RTS; i++) {
        if (!c->before[i]) continue;
        const struct mfrp_attachment *a = &pass->d.color[i];
        const unsigned bpp = pass->color[i].bpp ? pass->color[i].bpp : 4;
        static const uint8_t zero[16];
        uint32_t off = 0, worst = 0, gpu_set = 0, cpu_set = 0;
        for (uint32_t y = 0; y < pass->d.height; y++)
            for (uint32_t x = 0; x < pass->d.width; x++) {
                const size_t at = (size_t)y * a->pitch + (size_t)x * bpp;
                const uint8_t *g = c->gpu[i] + at, *p = pass->color[i].p + at;
                const uint32_t d = pixel_delta(a->pixel_format, bpp, g, p);
                off += d > 8;
                if (d > worst) worst = d;
                gpu_set += bpp <= 16 && memcmp(g, zero, bpp) != 0;
                cpu_set += bpp <= 16 && memcmp(p, zero, bpp) != 0;
            }
        differs |= off != 0;
        mfcpu_log("CMP: #%u %s, pass %ux%u colour %u format %u load %u: %u of %u pixels differ between GPU and CPU "
                  "(largest %u/1000); not zero: GPU %u, CPU %u", c->serial, what, pass->d.width, pass->d.height, i,
                  a->pixel_format, a->load, off, pass->d.width * pass->d.height, worst, gpu_set, cpu_set);
    }
    return differs;
}

/* The dump: `start` (the attachments the compared draws began from), c->gpu, the attachments now. */
static void compare_write(const struct mfrp_pass *pass, const struct compare *c, uint8_t *const start[MFRP_MAX_RTS],
                          const char *suffix) {
    static uint32_t written;
    if (__atomic_add_fetch(&written, 1, __ATOMIC_RELAXED) > 8) return;
    char path[64];
    snprintf(path, sizeof(path), "/private/tmp/mfcmp-%u%s.bin", c->serial, suffix);
    FILE *f = fopen(path, "wb");
    if (!f) return;
    uint32_t n = 0;
    for (unsigned i = 0; i < MFRP_MAX_RTS; i++)
        n += c->before[i] != NULL;
    const uint32_t head[3] = {pass->d.width, pass->d.height, n};
    fwrite("MFCMP001", 8, 1, f);
    fwrite(head, sizeof(head), 1, f);
    for (unsigned i = 0; i < MFRP_MAX_RTS; i++) {
        const uint32_t t[3] = {pass->d.color[i].pixel_format, pass->d.color[i].pitch, (uint32_t)c->bytes[i]};
        if (c->before[i]) fwrite(t, sizeof(t), 1, f);
    }
    for (unsigned i = 0; i < MFRP_MAX_RTS; i++) {
        if (!c->before[i]) continue;
        fwrite(start[i], c->bytes[i], 1, f);
        fwrite(c->gpu[i], c->bytes[i], 1, f);
        fwrite(pass->color[i].p, c->bytes[i], 1, f);
    }
    fclose(f);
    mfcpu_log("CMP: #%u written to %s", c->serial, path);
}

static void compare_restore(const struct mfrp_pass *pass, uint8_t *const from[MFRP_MAX_RTS], const struct compare *c) {
    for (unsigned i = 0; i < MFRP_MAX_RTS; i++)
        if (c->before[i]) memcpy(pass->color[i].p, from[i], c->bytes[i]);
}

#ifdef MFCPU_WITH_MALI

/* The first three compared passes of a process: the first 0, 1, 2, .. draws on the GPU and on the CPU, each from
 * the pass's start, until the results differ; that draw is named and the attachments before it, after it on
 * the GPU and after it on the CPU are written to /private/tmp/mfcmp-N-draw.bin. Leaves the attachments as
 * they were. */
static void compare_bisect(struct mfrp_pass *pass, struct compare *c) {
    const uint32_t count = pass->rec_count;
    uint8_t *prev[MFRP_MAX_RTS] = {0};
    bool ok = true;
    for (unsigned i = 0; i < MFRP_MAX_RTS; i++)
        if (c->before[i]) {
            prev[i] = malloc(c->bytes[i]);
            ok = ok && prev[i];
            if (prev[i]) memcpy(prev[i], c->before[i], c->bytes[i]);
        }
    for (uint32_t n = 0; ok && n <= count; n++) { /* 0: the load and store actions alone */
        char why[512] = "", what[48];
        snprintf(what, sizeof(what), "first %u of %u draws", n, count);
        compare_restore(pass, c->before, c);
        pass->rec_count = n;
        const int r = mfmali_pass_run(pass, why, sizeof(why));
        pass->rec_count = count;
        if (r != 1) {
            mfcpu_log("CMP: #%u %s: not on the GPU (%d): %s", c->serial, what, r, why);
            break;
        }
        compare_gpu_done(pass, c);
        clear_targets(pass);
        if (!mfcpu_pass_run_first(pass, n, why, sizeof(why))) {
            mfcpu_log("CMP: #%u %s: the CPU failed: %s", c->serial, what, why);
            break;
        }
        if (compare_targets(pass, c, what)) {
            if (n)
                mfcpu_log("CMP: #%u the GPU and the CPU differ from draw %u (%s)", c->serial, n - 1u,
                          pass->rec[n - 1u].st.pipeline->name);
            else
                mfcpu_log("CMP: #%u the GPU and the CPU differ without a draw (load and store actions)", c->serial);
            compare_write(pass, c, prev, "-draw");
            for (unsigned t = 0; n && t < 4; t++) { /* the draw's first fragment textures: w, h, pitch, format, rows */
                const struct mfcs_texture *x = &pass->rec[n - 1u].st.fs.textures[t];
                const uint64_t bytes = (uint64_t)x->pitch * x->height;
                const uint8_t *p = x->handle && bytes && bytes < (16u << 20) ? mfcpu_mem_host(x->handle, x->offset, bytes, NULL) : NULL;
                snprintf(why, sizeof(why), "/private/tmp/mfcmp-%u-tex%u.raw", c->serial, t);
                FILE *f = p ? fopen(why, "wb") : NULL;
                if (!f) continue;
                const uint32_t head[4] = {x->width, x->height, x->pitch, x->pixel_format};
                fwrite(head, sizeof(head), 1, f);
                fwrite(p, bytes, 1, f);
                fclose(f);
            }
            break;
        }
        for (unsigned i = 0; i < MFRP_MAX_RTS; i++)
            if (prev[i]) memcpy(prev[i], pass->color[i].p, c->bytes[i]);
    }
    compare_restore(pass, c->before, c);
    for (unsigned i = 0; i < MFRP_MAX_RTS; i++)
        free(prev[i]);
}
#endif

/* The CPU drew the pass too: compare, log, write the first passes that differ. */
static void compare_end(const struct mfrp_pass *pass, struct compare *c) {
    if (compare_targets(pass, c, "whole pass")) compare_write(pass, c, c->before, "");
    compare_free(c);
}

/* Diagnostics: a screenshot of WindowServer's framebuffer. Each time /private/tmp/malum_shot changes (touch it),
 * the next pass into an output surface at least 1000 pixels wide logs its draws (before they run and are
 * released) and, once drawn, is written to /private/tmp/malum-shot.raw: "MFSHOT01", width, height, pitch,
 * MTLPixelFormat (u32 each), then the rows. */
static bool screenshot_due(const struct mfrp_pass *pass) {
    static long long last;
    struct stat st;
    if (!pass->has_output || pass->d.width < 1000 || stat("/private/tmp/malum_shot", &st) != 0 ||
        (long long)st.st_mtime == last)
        return false;
    last = (long long)st.st_mtime;
    mfcpu_log("CPU: screenshot pass %ux%u format %u load %u, %u draws", pass->d.width, pass->d.height,
              pass->d.color[0].pixel_format, pass->d.color[0].load, pass->rec_count);
    for (uint32_t i = 0; i < pass->rec_count && i < 64; ++i) { /* at most 64 lines */
        const struct mfcpu_recorded_draw *r = &pass->rec[i];
        char tex[160] = "";
        int n = 0;
        for (unsigned k = 0; k < MFCS_MAX_TEXTURES && n >= 0 && (size_t)n < sizeof(tex); ++k) {
            const struct mfcs_texture *t = &r->st.fs.textures[k];
            if (t->handle && t->width > 1)
                n += snprintf(tex + n, sizeof(tex) - (size_t)n, " tex%u %ux%u/%u h%u", k, t->width, t->height,
                              t->pixel_format, t->handle);
        }
        const uint32_t *sc = r->st.scissor;
        mfcpu_log("CPU:   draw %u %s: %u vertices, scissor %u %u,%u %ux%u;%s", i, r->st.pipeline->name,
                  r->dr.vertex_count, r->st.has_scissor, sc[0], sc[1], sc[2], sc[3], tex);
    }
    return true;
}

static void write_screenshot(const struct mfrp_pass *pass, const char *path) {
    const struct mfrp_attachment *a = &pass->d.color[0];
    const uint64_t bytes = (uint64_t)a->pitch * pass->d.height;
    const uint8_t *p = mfcpu_mem_host(a->handle, a->offset, bytes, NULL);
    char part[96];
    snprintf(part, sizeof(part), "%s.part", path);
    FILE *f = p ? fopen(part, "wb") : NULL;
    if (!f) return;
    const uint32_t head[4] = {pass->d.width, pass->d.height, a->pitch, a->pixel_format};
    const bool ok = fwrite("MFSHOT01", 8, 1, f) == 1 && fwrite(head, sizeof(head), 1, f) == 1 &&
                    fwrite(p, bytes, 1, f) == 1;
    if (fclose(f) == 0 && ok && rename(part, path) == 0) mfcpu_log("CPU: framebuffer written to %s", path);
}

int mfrp_pass_end_mip(struct mfrp_pass *pass, const struct mfcs_texture *root, uint64_t next_gen,
                      uint64_t *gpu_us, char *err, size_t err_size) {
    (void)root, (void)next_gen;
    if (!pass) return 0;
    const bool shot = screenshot_due(pass);
    int on_gpu = 0;
    struct compare cmp;
    compare_begin(pass, &cmp);
#ifdef MFCPU_WITH_MALI
    if (cmp.on && cmp.serial <= 3) compare_bisect(pass, &cmp);
    on_gpu = run_on_gpu(pass);
#endif
    if (on_gpu && cmp.on) { /* diagnostics: the CPU draws it again */
        compare_gpu_done(pass, &cmp);
        on_gpu = 0;
    } else {
        compare_free(&cmp);
    }
    if (on_gpu) {
        mfcpu_pass_drop_draws(pass);
    } else {
        clear_targets(pass);
        if (!mfcpu_pass_run_draws(pass, err, err_size)) {
            compare_free(&cmp);
            free(pass);
            return 0;
        }
        for (unsigned i = 0; i < MFRP_MAX_RTS; i++)
            mfcpu_resolve_target(&pass->color[i], pass->d.width, pass->d.height);
        if (cmp.on) compare_end(pass, &cmp);
    }
    if (shot) write_screenshot(pass, "/private/tmp/malum-shot.raw");
    if (pass->shot_after) {
        static unsigned autos;
        char path[64];
        snprintf(path, sizeof(path), "/private/tmp/malum-shot-wall%u.raw", autos++);
        write_screenshot(pass, path);
    }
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
