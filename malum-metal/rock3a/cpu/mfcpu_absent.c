// ROCK 3A bundle built without the CPU shader back end (no Darwin build of LLVM/Mesa/mfcpu yet:
// scripts/build-rock3a-metal-bundle.py links this file only when build/mfcpu/darwin is missing,
// and says so). Every mfcs/mfrp/air_stitch entry point answers "unavailable" exactly as the Pi
// back end does without its GPU, so MalumV3DMetal.m takes its CPU paths and AIR pipelines are
// declined (grey areas). Once the Darwin toolchain is built, rock3a/cpu/mfcpu_*.c replace this.
#include <stdarg.h>
#include "air_stitch.h"
#include "mfcs.h"
#include "mfcpu_mem.h"

extern int snprintf(char *out, unsigned long n, const char *fmt, ...);

static const char kUnavailable[] = "CPU shader back end not built into this bundle (no Darwin mfcpu)";

int mfcpu_gpu_ready(void) { // mfcpu_render.h: no back end, no GPU path
    return 0;
}

static void reason(char *err, size_t err_size) {
    if (err && err_size) snprintf(err, err_size, "%s", kUnavailable);
}

// --- air_stitch (needs LLVM's bitcode reader) ---
int mf_air_stitching_reflection(const void *bitcode, size_t size, const char *function, void **out,
                                size_t *out_size, char *err, size_t err_size) {
    (void)bitcode, (void)size, (void)function;
    if (out) *out = NULL;
    if (out_size) *out_size = 0;
    reason(err, err_size);
    return -1;
}
int mf_air_resolve_constants(const void *bitcode, size_t size, const struct mf_air_fc_value *values, int count,
                             uint64_t set[4], unsigned char bytes[256][16], char *err, size_t err_size) {
    (void)bitcode, (void)size, (void)values, (void)count, (void)bytes;
    if (set) set[0] = set[1] = set[2] = set[3] = 0;
    reason(err, err_size);
    return -1;
}

// --- memory registry (cpu_bo.c): nothing to register for, so nothing is accepted ---
uint32_t mfcpu_mem_register(void *host, uint64_t length, uint32_t *va) {
    (void)host, (void)length;
    if (va) *va = 0;
    return 0;
}
void mfcpu_mem_unregister(uint32_t handle) { (void)handle; }
uint8_t *mfcpu_mem_host(uint32_t handle, uint64_t offset, uint64_t need, uint64_t *avail) {
    (void)handle, (void)offset, (void)need;
    if (avail) *avail = 0;
    return NULL;
}

// --- mfcs: AIR compute ---
int mfcs_init(uint32_t conn) {
    (void)conn;
    return 0;
}
void mfcs_bind_depth_plane(struct mfcs_texture *tex) { (void)tex; }
int mfcs_dispatch(struct mfcs_pipeline *p, const struct mfcs_bindings *bind, const uint32_t threadgroups[3],
                  const uint32_t threads_per_group[3], const uint32_t *grid, char *err, size_t err_size) {
    (void)p, (void)bind, (void)threadgroups, (void)threads_per_group, (void)grid;
    reason(err, err_size);
    return 0;
}
void mfcs_invalidate_bo(uint32_t handle) { (void)handle; }
void mfcs_log_failure(const char *what) { (void)what; }
void mfcs_perf_add_sync(uint64_t ns, uint64_t synced_bytes, uint64_t skipped_bytes, uint32_t calls,
                        uint32_t skipped) {
    (void)ns, (void)synced_bytes, (void)skipped_bytes, (void)calls, (void)skipped;
}
void mfcs_perf_scanout(uint64_t acquire_ns, int slot, int fresh, int full, int fused, int same_source,
                       int other_slot, int lost, int remapped) {
    (void)acquire_ns, (void)slot, (void)fresh, (void)full, (void)fused, (void)same_source, (void)other_slot,
        (void)lost, (void)remapped;
}
void mfcs_perf_take(struct mfcs_perf_frame *out) {
    if (out) *out = (struct mfcs_perf_frame){0};
}
struct mfcs_pipeline *mfcs_pipeline_create(const void *bitcode, size_t size, const char *name,
                                           const struct mf_air_constants *constants, char *err,
                                           size_t err_size) {
    (void)bitcode, (void)size, (void)name, (void)constants;
    reason(err, err_size);
    return NULL;
}
struct mfcs_pipeline *mfcs_pipeline_create_linked(const void *bitcode, size_t size, const char *name,
                                                  const struct mf_air_constants *constants,
                                                  const struct mfrp_linked_function *linked,
                                                  unsigned linked_count, char *err, size_t err_size) {
    (void)bitcode, (void)size, (void)name, (void)constants, (void)linked, (void)linked_count;
    reason(err, err_size);
    return NULL;
}
struct mfcs_pipeline *mfcs_pipeline_create_raw(const void *bitcode, size_t size, const char *name,
                                               const uint64_t fc_set[MFCS_FC_WORDS],
                                               const uint8_t fc_bytes[MFCS_MAX_FUNCTION_CONSTANTS][16], char *err,
                                               size_t err_size) {
    (void)bitcode, (void)size, (void)name, (void)fc_set, (void)fc_bytes;
    reason(err, err_size);
    return NULL;
}
void mfcs_pipeline_destroy(struct mfcs_pipeline *p) { (void)p; }
uint32_t mfcs_pipeline_imageblock_pixel_bytes(const struct mfcs_pipeline *p) { (void)p; return 0; }
uint32_t mfcs_pipeline_max_threads(const struct mfcs_pipeline *p) { (void)p; return 0; }
uint32_t mfcs_pipeline_most_threads(const struct mfcs_pipeline *p) { (void)p; return 0; }
void mfcs_pipeline_set_exact_sampling(struct mfcs_pipeline *p, uint32_t tex_mask) { (void)p, (void)tex_mask; }
uint32_t mfcs_pipeline_static_shared(const struct mfcs_pipeline *p) { (void)p; return 0; }
uint32_t mfcs_pipeline_tex_write_mask(const struct mfcs_pipeline *p) { (void)p; return 0; }
uint32_t mfcs_pipeline_tile_rt_mask(const struct mfcs_pipeline *p) { (void)p; return 0; }

// --- mfrp: AIR render passes ---
int mfrp_can_join(struct mfrp_pipeline *pipeline) { (void)pipeline; return 0; }
unsigned mfrp_cancel_background(void) { return 0; }
void mfrp_debug_counts(uint64_t *translations, uint64_t *compiles, uint32_t *queued, uint32_t *threads) {
    if (translations) *translations = 0;
    if (compiles) *compiles = 0;
    if (queued) *queued = 0;
    if (threads) *threads = 0;
}
void mfrp_desktop_barrier(void) {}
int mfrp_draw(struct mfrp_pass *pass, const struct mfrp_draw_state *st, const struct mfrp_draw *dr, char *err,
              size_t err_size) {
    (void)pass, (void)st, (void)dr;
    reason(err, err_size);
    return 0;
}
int mfrp_draw_ready(const struct mfrp_draw_state *st, char *err, size_t err_size) {
    (void)st;
    reason(err, err_size);
    return 0;
}
void mfrp_enqueue(struct mfrp_pass *pass, struct mfrp_ticket *ticket) { (void)pass, (void)ticket; }
int mfrp_finish(struct mfrp_ticket *ticket) { (void)ticket; return 1; } // nothing was ever enqueued
void mfrp_pass_abort(struct mfrp_pass *pass) { (void)pass; }
int mfrp_pass_barrier(struct mfrp_pass *pass, char *err, size_t err_size) {
    (void)pass;
    reason(err, err_size);
    return 0;
}
struct mfrp_pass *mfrp_pass_begin(const struct mfrp_pass_desc *d, char *err, size_t err_size) {
    (void)d;
    reason(err, err_size);
    return NULL;
}
int mfrp_pass_end_mip(struct mfrp_pass *pass, const struct mfcs_texture *root, uint64_t next_gen,
                      uint64_t *gpu_us, char *err, size_t err_size) {
    (void)pass, (void)root, (void)next_gen;
    if (gpu_us) *gpu_us = 0;
    reason(err, err_size);
    return 0;
}
int mfrp_pass_set_color_store(struct mfrp_pass *pass, unsigned index, uint8_t store, uint8_t resolve, char *err,
                              size_t err_size) {
    (void)pass, (void)index, (void)store, (void)resolve;
    reason(err, err_size);
    return 0;
}
void mfrp_pass_set_prepare_split(struct mfrp_pass *pass, void (*prepare)(void *), void *ctx) {
    (void)pass, (void)prepare, (void)ctx;
}
int mfrp_pass_set_zs_store(struct mfrp_pass *pass, uint8_t stencil, uint8_t store) {
    (void)pass, (void)stencil, (void)store;
    return 0;
}
struct mfrp_pipeline *mfrp_pipeline_create(const struct mfrp_pipeline_desc *d, char *err, size_t err_size) {
    (void)d;
    reason(err, err_size);
    return NULL;
}
void mfrp_pipeline_destroy(struct mfrp_pipeline *p) { (void)p; }
void mfrp_set_compile_threads(unsigned n) { (void)n; }
void mfrp_track_output(struct mfrp_pass *pass, struct mfrp_output output) { (void)pass, (void)output; }
void mfrp_wait_resource(uint32_t handle) { (void)handle; }
void mfrp_ws_bound_draws(struct mfrp_pass *pass, mfrp_ws_lookup lookup, void *ctx) {
    (void)pass, (void)lookup, (void)ctx;
}
uint32_t mfrp_zs_pitch(uint32_t width, uint32_t height) { (void)width, (void)height; return 0; }
