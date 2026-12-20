/* mfcpu_api.c - the mfcs compute interface (mfcs.h) on the CPU back end, plus what its render
 * side shares: the log, the worker threads and AIR -> program translation.
 *
 * The plug-in calls the same entry points it calls on the Pi; here a dispatch runs at once on
 * the CPU cores (threadgroups spread over the workers, each threadgroup one interpreter batch),
 * so it is complete when mfcs_dispatch returns. Every message says "CPU" (AGENTS.md: the CPU path
 * stays identifiable). */
#include "mfcpu_render.h"

#include <pthread.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

#include "compiler/glsl_types.h"
#include "compiler/nir/nir.h"
#include "util/ralloc.h"

/* ---- log ------------------------------------------------------------------- */

#ifdef __APPLE__
#define DEFAULT_LOG "/private/tmp/malum-rock3a-cpu.log"
/* The file belongs to the first process that creates it (WindowServer); sandboxed processes
 * (SecurityAgent, MenuBarAgent, VTDecoderXPCService) may not write it. Their lines also go to the
 * unified log as "[malum:cpu] ..." (log show), the first UNIFIED_CAP of them per process. */
#define UNIFIED_CAP 256u
extern void *mfcpu_os_log_default __asm__("__os_log_default");
extern void _os_log_impl(void *dso, void *log, uint8_t type, const char *format, uint8_t *buf, uint32_t size);
extern char __dso_handle[];
static unsigned unified_lines;

static void unified(const char *msg) {
    if (__atomic_fetch_add(&unified_lines, 1, __ATOMIC_RELAXED) >= UNIFIED_CAP) return;
    struct __attribute__((packed)) {
        uint8_t flags, count, arg_desc, arg_size;
        const char *str;
    } buf = {0x02, 0x01, 0x22, 0x08, msg};
    _os_log_impl(__dso_handle, &mfcpu_os_log_default, 0x00, "[malum:cpu] %{public}s", (uint8_t *)&buf,
                 sizeof(buf));
}
#else
#define DEFAULT_LOG NULL
static void unified(const char *msg) {
    (void)msg;
}
#endif
#define LOG_CAP (1u << 20)

void mfcpu_log(const char *fmt, ...) {
    const char *path = getenv("MFCPU_LOG");
    if (!path) path = DEFAULT_LOG;
    if (!path || !*path) return;
    char line[600];
    va_list ap;
    va_start(ap, fmt);
    int n = vsnprintf(line, sizeof(line) - 1, fmt, ap);
    va_end(ap);
    if (n < 0) return;
    if (n > (int)sizeof(line) - 2) n = (int)sizeof(line) - 2;
    if (strcmp(path, "-")) unified(line);
    line[n++] = '\n';
    if (!strcmp(path, "-")) {
        fwrite(line, 1, (size_t)n, stderr);
        return;
    }
    FILE *f = fopen(path, "a");
    if (!f) return;
    if (ftell(f) < (long)LOG_CAP) fwrite(line, 1, (size_t)n, f);
    fclose(f);
}

void mfcs_log_failure(const char *what) {
    mfcpu_log("CPU failure: %s", what);
}

uint64_t mfcpu_now_us(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint64_t)ts.tv_sec * 1000000u + (uint64_t)ts.tv_nsec / 1000u;
}

/* ---- worker threads ------------------------------------------------------------ */

static pthread_mutex_t pool_lock = PTHREAD_MUTEX_INITIALIZER, call_lock = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t pool_work = PTHREAD_COND_INITIALIZER, pool_done = PTHREAD_COND_INITIALIZER;
static unsigned pool_threads;
static int pool_state; /* 0 not started, 1 running, -1 none (serial) */
static struct {
    uint64_t gen;
    unsigned jobs, next, finished, busy;
    void *ctx;
    void (*job)(unsigned, void *);
} cur;
static __thread int in_worker;

static void *worker(void *arg) {
    (void)arg;
    in_worker = 1;
    uint64_t seen = 0;
    pthread_mutex_lock(&pool_lock);
    for (;;) {
        while (cur.gen == seen || cur.next >= cur.jobs)
            pthread_cond_wait(&pool_work, &pool_lock);
        seen = cur.gen;
        cur.busy++;
        while (cur.next < cur.jobs) {
            const unsigned i = cur.next++;
            pthread_mutex_unlock(&pool_lock);
            cur.job(i, cur.ctx);
            pthread_mutex_lock(&pool_lock);
            cur.finished++;
        }
        cur.busy--;
        pthread_cond_broadcast(&pool_done);
    }
    return NULL;
}

unsigned mfcpu_workers(void) {
    pthread_mutex_lock(&pool_lock);
    if (!pool_state) {
        long n = sysconf(_SC_NPROCESSORS_ONLN);
        const char *e = getenv("MFCPU_THREADS");
        if (e && *e) n = strtol(e, NULL, 10);
        if (n < 1) n = 1;
        if (n > 8) n = 8;
        pool_state = -1;
        for (long i = 1; i < n; i++) {
            pthread_t t;
            if (pthread_create(&t, NULL, worker, NULL)) break;
            pthread_detach(t);
            pool_threads++;
            pool_state = 1;
        }
    }
    const unsigned n = pool_threads + 1;
    pthread_mutex_unlock(&pool_lock);
    return n;
}

void mfcpu_parallel(unsigned jobs, void *ctx, void (*job)(unsigned, void *)) {
    if (!jobs) return;
    /* serial when there are no workers, for one job, from inside a job, or while another caller
     * owns the workers (their jobs are never waited on from here: no deadlock) */
    if (jobs == 1 || in_worker || mfcpu_workers() == 1 || pthread_mutex_trylock(&call_lock)) {
        for (unsigned i = 0; i < jobs; i++)
            job(i, ctx);
        return;
    }
    pthread_mutex_lock(&pool_lock);
    cur.jobs = jobs;
    cur.next = 0;
    cur.finished = 0;
    cur.ctx = ctx;
    cur.job = job;
    cur.gen++;
    pthread_cond_broadcast(&pool_work);
    while (cur.next < cur.jobs) {
        const unsigned i = cur.next++;
        pthread_mutex_unlock(&pool_lock);
        in_worker = 1;
        job(i, ctx);
        in_worker = 0;
        pthread_mutex_lock(&pool_lock);
        cur.finished++;
    }
    while (cur.finished < cur.jobs || cur.busy)
        pthread_cond_wait(&pool_done, &pool_lock);
    cur.jobs = 0;
    pthread_mutex_unlock(&pool_lock);
    pthread_mutex_unlock(&call_lock);
}

/* ---- translation ------------------------------------------------------------------ */

static pthread_once_t types_once = PTHREAD_ONCE_INIT;
static void types_init(void) {
    glsl_type_singleton_init_or_ref(); /* NIR's type table, for the life of the process */
}

struct mfcpu_prog *mfcpu_translate(const void *bitcode, size_t size, const char *name,
                                   const struct mf_air_constants *constants,
                                   const struct mf_air_linked_function *linked, unsigned linked_count,
                                   struct mf_air_varyings *varyings, struct mf_air_info *info,
                                   struct mfcs_sampler inline_samplers[MFCPU_INLINE_SAMPLERS], char *err,
                                   size_t err_size) {
    pthread_once(&types_once, types_init);
    memset(info, 0, sizeof(*info));
    nir_shader *s = mf_air_to_nir_linked(NULL, bitcode, size, name, constants, linked, linked_count, varyings, info,
                                         err, err_size);
    if (!s) return NULL;
    mfcpu_prepare(s);
    struct mfcpu_prog *p = mfcpu_compile(s, err, err_size);
    ralloc_free(s);
    if (!p) return NULL;
    snprintf(p->name, sizeof(p->name), "%s", name ? name : "?");
    if (info->inline_sampler_count > MFCPU_INLINE_SAMPLERS) {
        snprintf(err, err_size, "CPU: %s uses %u constexpr samplers (at most %u)", p->name,
                 info->inline_sampler_count, MFCPU_INLINE_SAMPLERS);
        mfcpu_prog_free(p);
        return NULL;
    }
    memset(inline_samplers, 0, MFCPU_INLINE_SAMPLERS * sizeof(*inline_samplers));
    for (unsigned i = 0; i < info->inline_sampler_count; i++)
        mfcpu_inline_sampler(info->inline_sampler_bits[i], &inline_samplers[i]);
    return p;
}

/* ---- compute ------------------------------------------------------------------------ */

struct mfcs_pipeline {
    struct mfcpu_prog *prog;
    struct mf_air_info info;
    struct mfcs_sampler inline_samplers[MFCPU_INLINE_SAMPLERS];
};

int mfcs_init(uint32_t conn) {
    (void)conn;
    static int logged;
    if (!logged) {
        logged = 1;
        mfcpu_log("CPU: Metal compute and render on the CPU back end (mfcpu, %u threads)", mfcpu_workers());
    }
    return 1;
}

int mfcs_set_shader_cache_dir(const char *dir) {
    (void)dir;
    return 1; /* nothing is cached on disk: programs are made from the AIR in milliseconds */
}

struct mfcs_pipeline *mfcs_pipeline_create_linked(const void *bitcode, size_t size, const char *name,
                                                  const struct mf_air_constants *constants,
                                                  const struct mfrp_linked_function *linked,
                                                  unsigned linked_count, char *err, size_t err_size) {
    struct mfcs_pipeline *p = calloc(1, sizeof(*p));
    if (!p) {
        snprintf(err, err_size, "CPU: out of memory");
        return NULL;
    }
    struct mf_air_varyings varyings = {0};
    const uint64_t t0 = mfcpu_now_us();
    p->prog = mfcpu_translate(bitcode, size, name, constants, (const struct mf_air_linked_function *)linked,
                              linked_count, &varyings, &p->info, p->inline_samplers, err, err_size);
    if (!p->prog) {
        mfcpu_log("CPU: kernel %s not translated: %s", name ? name : "?", err);
        free(p);
        return NULL;
    }
    mfcpu_log("CPU: kernel %s ready (%u instructions, %u slots, %llu us)", p->prog->name, p->prog->count,
              p->prog->slots, (unsigned long long)(mfcpu_now_us() - t0));
    return p;
}

struct mfcs_pipeline *mfcs_pipeline_create(const void *bitcode, size_t size, const char *name,
                                           const struct mf_air_constants *constants, char *err,
                                           size_t err_size) {
    return mfcs_pipeline_create_linked(bitcode, size, name, constants, NULL, 0, err, err_size);
}

struct mfcs_pipeline *mfcs_pipeline_create_raw(const void *bitcode, size_t size, const char *name,
                                               const uint64_t fc_set[MFCS_FC_WORDS],
                                               const uint8_t fc_bytes[MFCS_MAX_FUNCTION_CONSTANTS][16], char *err,
                                               size_t err_size) {
    _Static_assert(MF_AIR_MAX_FUNCTION_CONSTANTS == MFCS_MAX_FUNCTION_CONSTANTS && MF_AIR_FC_BYTES == 16, "fc layout");
    struct mf_air_constants *c = calloc(1, sizeof(*c));
    if (!c) return NULL;
    for (unsigned i = 0; i < MFCS_MAX_FUNCTION_CONSTANTS; i++)
        if (fc_set && fc_set[i / 64] >> (i % 64) & 1) mf_air_constant_set(c, i, fc_bytes[i], MF_AIR_FC_BYTES);
    struct mfcs_pipeline *p = mfcs_pipeline_create_linked(bitcode, size, name, fc_set ? c : NULL, NULL, 0, err,
                                                          err_size);
    free(c);
    return p;
}

struct mfcs_pipeline *mfcs_pipeline_create_fc(const void *bitcode, size_t size, const char *name,
                                              const uint64_t fc_set[MFCS_FC_WORDS],
                                              const uint32_t fc_val[MFCS_MAX_FUNCTION_CONSTANTS], char *err,
                                              size_t err_size) {
    uint8_t(*bytes)[16] = calloc(MFCS_MAX_FUNCTION_CONSTANTS, 16);
    if (!bytes) return NULL;
    for (unsigned i = 0; i < MFCS_MAX_FUNCTION_CONSTANTS; i++)
        memcpy(bytes[i], &fc_val[i], 4);
    struct mfcs_pipeline *p = mfcs_pipeline_create_raw(bitcode, size, name, fc_set, (const uint8_t(*)[16])bytes,
                                                       err, err_size);
    free(bytes);
    return p;
}

void mfcs_pipeline_destroy(struct mfcs_pipeline *p) {
    if (!p) return;
    mfcpu_prog_free(p->prog);
    free(p);
}

uint32_t mfcs_pipeline_most_threads(const struct mfcs_pipeline *p) {
    return p ? MFCPU_MAX_LANES : 0;
}
uint32_t mfcs_pipeline_max_threads(const struct mfcs_pipeline *p) {
    return p ? MFCPU_MAX_LANES : 0;
}
uint32_t mfcs_pipeline_static_shared(const struct mfcs_pipeline *p) {
    return p ? p->prog->shared_bytes : 0;
}
uint32_t mfcs_pipeline_tg_buffer_mask(const struct mfcs_pipeline *p) {
    return p ? p->info.tg_buffer_mask : 0;
}
uint32_t mfcs_pipeline_tg_buffer_size(const struct mfcs_pipeline *p, unsigned n) {
    return p && n < MF_AIR_MAX_TG_BUFFERS ? p->info.tg_buffer_size[n] : 0;
}
uint32_t mfcs_pipeline_imageblock_pixel_bytes(const struct mfcs_pipeline *p) {
    return p ? p->info.imageblock_pixel_bytes : 0;
}
uint32_t mfcs_pipeline_tile_rt_mask(const struct mfcs_pipeline *p) {
    return p ? p->info.tile_rt_mask : 0;
}
/* Which textures a dispatch may write: the program writes images, so every bound texture slot it
 * declares (conservative: the plug-in only uses this to mark contents as changed). */
uint32_t mfcs_pipeline_tex_write_mask(const struct mfcs_pipeline *p) {
    return p ? p->info.texture_mask : 0;
}
void mfcs_pipeline_set_exact_sampling(struct mfcs_pipeline *p, uint32_t tex_mask) {
    (void)p, (void)tex_mask; /* the CPU always samples in fp32 */
}
void mfcs_bind_depth_plane(struct mfcs_texture *tex) {
    (void)tex; /* Depth32Float_Stencil8 texels are 8 bytes, depth first: read in place */
}
void mfcs_invalidate_bo(uint32_t handle) {
    (void)handle; /* no copies are kept */
}

/* the parameter block (buffer slot MF_AIR_IB_PARAM_UBO): imageblock size, threadgroup buffer offsets */
#define PARAM_BYTES (MF_AIR_TG_PARAM_OFF + 4 * MF_AIR_MAX_TG_BUFFERS)

struct dispatch {
    const struct mfcs_pipeline *p;
    struct mfcpu_buf bufs[MFCPU_MAX_BUFFERS];
    struct mfcpu_image images[MFCS_MAX_TEXTURES];
    struct mfcs_sampler samplers[MFCS_MAX_SAMPLERS + MFCPU_INLINE_SAMPLERS];
    uint8_t params[PARAM_BYTES];
    uint32_t groups[3], tpg[3], grid[3], lanes, shared_size, total, chunk;
    bool has_grid, failed;
    char err[256];
    pthread_mutex_t lock;
};

static void dispatch_job(unsigned job, void *ctx) {
    struct dispatch *d = ctx;
    const struct mfcpu_prog *prog = d->p->prog;
    const unsigned lanes = d->lanes;
    uint32_t *vals = malloc((size_t)prog->slots * lanes * 4 + 4);
    uint8_t *work = malloc(mfcpu_work_bytes(prog, lanes));
    uint8_t *scratch = prog->scratch_bytes ? calloc(lanes, prog->scratch_bytes) : NULL;
    uint8_t *shared = calloc(1, d->shared_size + 16);
    uint32_t *sv = malloc((size_t)lanes * 4 * 7);
    uint8_t *active = malloc(lanes);
    char err[256] = "";
    bool ok = vals && work && shared && sv && active && (!prog->scratch_bytes || scratch);
    if (!ok) snprintf(err, sizeof(err), "CPU: out of memory in %s", prog->name);
    uint32_t *lx = sv, *ly = sv + lanes, *lz = sv + 2 * lanes, *li = sv + 3 * lanes;
    uint32_t *gx = sv + 4 * lanes, *gy = sv + 5 * lanes, *gz = sv + 6 * lanes;
    for (unsigned l = 0; ok && l < lanes; l++) {
        lx[l] = l % d->tpg[0];
        ly[l] = l / d->tpg[0] % d->tpg[1];
        lz[l] = l / (d->tpg[0] * d->tpg[1]);
        li[l] = l;
    }
    const uint32_t first = job * d->chunk, last = first + d->chunk < d->total ? first + d->chunk : d->total;
    for (uint32_t g = first; ok && g < last; g++) {
        struct mfcpu_env env;
        memset(&env, 0, sizeof(env));
        env.workgroup_id[0] = g % d->groups[0];
        env.workgroup_id[1] = g / d->groups[0] % d->groups[1];
        env.workgroup_id[2] = g / (d->groups[0] * d->groups[1]);
        bool any = false;
        for (unsigned l = 0; l < lanes; l++) {
            gx[l] = env.workgroup_id[0] * d->tpg[0] + lx[l];
            gy[l] = env.workgroup_id[1] * d->tpg[1] + ly[l];
            gz[l] = env.workgroup_id[2] * d->tpg[2] + lz[l];
            active[l] = !d->has_grid || (gx[l] < d->grid[0] && gy[l] < d->grid[1] && gz[l] < d->grid[2]);
            any |= active[l];
        }
        if (!any) continue;
        for (int k = 0; k < 3; k++) {
            env.workgroup_size[k] = d->tpg[k];
            env.num_workgroups[k] = d->groups[k];
        }
        env.lanes = lanes;
        env.buffers = d->bufs;
        env.images = d->images;
        env.samplers = d->samplers;
        env.sv[MFCPU_SV_LOCAL_X] = lx;
        env.sv[MFCPU_SV_LOCAL_Y] = ly;
        env.sv[MFCPU_SV_LOCAL_Z] = lz;
        env.sv[MFCPU_SV_LOCAL_INDEX] = li;
        env.sv[MFCPU_SV_GLOBAL_X] = gx;
        env.sv[MFCPU_SV_GLOBAL_Y] = gy;
        env.sv[MFCPU_SV_GLOBAL_Z] = gz;
        env.shared = shared;
        env.shared_size = d->shared_size;
        env.scratch = scratch;
        env.active = active;
        env.vals = vals;
        env.work = work;
        env.err = err;
        env.err_size = sizeof(err);
        ok = mfcpu_run(prog, &env);
    }
    if (!ok) {
        pthread_mutex_lock(&d->lock);
        if (!d->failed) snprintf(d->err, sizeof(d->err), "%s", err[0] ? err : "CPU: dispatch failed");
        d->failed = true;
        pthread_mutex_unlock(&d->lock);
    }
    free(vals);
    free(work);
    free(scratch);
    free(shared);
    free(sv);
    free(active);
}

static uint32_t align16(uint32_t v) {
    return (v + 15u) & ~15u;
}

int mfcs_dispatch(struct mfcs_pipeline *p, const struct mfcs_bindings *bind, const uint32_t threadgroups[3],
                  const uint32_t threads_per_group[3], const uint32_t *grid, char *err, size_t err_size) {
    if (!p || !bind) {
        snprintf(err, err_size, "CPU: dispatch without a pipeline");
        return 0;
    }
    const uint64_t t0 = mfcpu_now_us();
    struct dispatch *d = calloc(1, sizeof(*d));
    if (!d) {
        snprintf(err, err_size, "CPU: out of memory");
        return 0;
    }
    d->p = p;
    pthread_mutex_init(&d->lock, NULL);
    uint64_t lanes = 1, total = 1;
    for (int k = 0; k < 3; k++) {
        d->tpg[k] = threads_per_group[k] ? threads_per_group[k] : 1;
        d->groups[k] = threadgroups[k];
        lanes *= d->tpg[k];
        total *= threadgroups[k];
        if (grid) d->grid[k] = grid[k];
    }
    d->has_grid = grid != NULL;
    int ok = 1;
    if (lanes > MFCPU_MAX_LANES) {
        snprintf(err, err_size, "CPU: %s: threadgroup of %llu threads (at most %u)", p->prog->name,
                 (unsigned long long)lanes, MFCPU_MAX_LANES);
        ok = 0;
    }
    if (ok && total && total <= UINT32_MAX) {
        d->lanes = (uint32_t)lanes;
        d->total = (uint32_t)total;
        for (unsigned i = 0; i < MFCS_MAX_BUFFERS; i++)
            mfcpu_resolve_buffer(&bind->buffers[i], &d->bufs[i]);
        for (unsigned i = 0; i < MFCS_MAX_TEXTURES; i++)
            mfcpu_resolve_texture(&bind->textures[i], &d->images[i]);
        memcpy(d->samplers, bind->samplers, sizeof(bind->samplers));
        memcpy(d->samplers + MFCS_MAX_SAMPLERS, p->inline_samplers, sizeof(p->inline_samplers));
        /* threadgroup memory: the kernel's own, its imageblock, then [[threadgroup(n)]] buffers */
        const uint32_t ibw = bind->imageblock_width ? bind->imageblock_width : d->tpg[0];
        const uint32_t ibh = bind->imageblock_height ? bind->imageblock_height : d->tpg[1];
        memcpy(d->params + MF_AIR_IB_PARAM_OFF, &ibw, 4);
        memcpy(d->params + MF_AIR_IB_PARAM_OFF + 4, &ibh, 4);
        uint32_t end = p->prog->shared_bytes;
        if (p->info.imageblock_pixel_bytes) {
            const uint32_t ib_end = p->info.imageblock_shared_base + ibw * ibh * p->info.imageblock_pixel_bytes;
            end = ib_end > end ? ib_end : end;
        }
        end = align16(end);
        for (unsigned n = 0; n < MF_AIR_MAX_TG_BUFFERS; n++) {
            if (!(p->info.tg_buffer_mask >> n & 1)) continue;
            uint32_t len = n < MFCS_MAX_TG_BUFFERS ? bind->threadgroup_length[n] : 0;
            len = len > p->info.tg_buffer_size[n] ? len : p->info.tg_buffer_size[n];
            memcpy(d->params + MF_AIR_TG_PARAM_OFF + 4 * n, &end, 4);
            end = align16(end + len);
        }
        d->shared_size = end;
        d->bufs[MF_AIR_IB_PARAM_UBO] = (struct mfcpu_buf){d->params, PARAM_BYTES};
        const unsigned workers = mfcpu_workers();
        unsigned jobs = d->total < workers * 4u ? d->total : workers * 4u;
        d->chunk = (d->total + jobs - 1) / jobs;
        jobs = (d->total + d->chunk - 1) / d->chunk;
        mfcpu_parallel(jobs, d, dispatch_job);
        if (d->failed) {
            snprintf(err, err_size, "%s", d->err);
            mfcpu_log("CPU: dispatch of %s failed: %s", p->prog->name, d->err);
            ok = 0;
        }
    }
    const uint64_t us = mfcpu_now_us() - t0;
    if (us > 50000)
        mfcpu_log("CPU: slow dispatch %s %ux%ux%u x %ux%ux%u: %llu us", p->prog->name, d->groups[0], d->groups[1],
                  d->groups[2], d->tpg[0], d->tpg[1], d->tpg[2], (unsigned long long)us);
    pthread_mutex_destroy(&d->lock);
    free(d);
    return ok;
}

/* ---- statistics the plug-in reads (no GPU phases on the ROCK 3A) ----------------------- */

void mfcs_perf_take(struct mfcs_perf_frame *out) {
    if (out) memset(out, 0, sizeof(*out));
}
void mfcs_perf_scanout(uint64_t acquire_ns, int slot, int fresh, int full, int fused, int same_source,
                       int other_slot, int lost, int remapped) {
    (void)acquire_ns, (void)slot, (void)fresh, (void)full, (void)fused, (void)same_source, (void)other_slot,
        (void)lost, (void)remapped;
}
void mfcs_perf_add_sync(uint64_t ns, uint64_t synced_bytes, uint64_t skipped_bytes, uint32_t calls,
                        uint32_t skipped) {
    (void)ns, (void)synced_bytes, (void)skipped_bytes, (void)calls, (void)skipped;
}
