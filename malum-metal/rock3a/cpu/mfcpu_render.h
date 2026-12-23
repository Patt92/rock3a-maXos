/* mfcpu_render.h - render pipelines and passes of the CPU back end (mfrp in mfcs.h).
 *
 * mfrp_draw records a draw (its state, with setBytes data copied); the pass runs its draws in
 * order when it ends, as a GPU runs a render job: the plug-in uploads buffer mirrors at the end
 * of a pass (rv_mirror_prepare_render) and the draws must read what is there then. Vertices are
 * shaded in batches, primitives are clipped against the near plane, set up and rasterised in
 * 4x4 pixel blocks (the fragment program's 16 lanes), and the fragments are depth/stencil tested,
 * blended and written straight into the attachments' memory. A pass therefore needs no store or
 * resolve job beyond the MSAA resolve at its end, and the tickets of mfrp_enqueue are complete
 * when mfrp_pass_end returns. */
#ifndef MFCPU_RENDER_H
#define MFCPU_RENDER_H

#include "air2nir.h"
#include "mfcpu.h"

#include <pthread.h>

#define MFCPU_MAX_VARYING_COMPS 132 /* 33 locations x 4 */

struct mfmali_program;

struct mfrp_pipeline {
    char name[160];
    /* linked functions and constant pointers are not kept; the bitcode pointers only matter for a
     * deferred pipeline, whose bitcode stays mapped (mfcs.h) */
    struct mfrp_pipeline_desc d;
    int state;                      /* 0 not translated yet, 1 drawable, -1 failed (err) */
    int cpu_state;                  /* the CPU programs vs/fs and what follows from them: 0 not made, 1, -1 (err) */
    bool cpu_wanted;                /* queued for the background translation */
    pthread_mutex_t cpu_lock;       /* held while cpu_state leaves 0 */
    void *own;                      /* copies of the bitcode and names d points to (not deferred, cached GPU program) */
    char err[384];
    bool cached;                    /* a deferred pipeline: shared, kept for the process */
    int refs;                       /* mfrp_pipeline_create's reference and recorded draws' (not cached) */
    struct mfrp_pipeline *next;
    struct mfcs_constants vs_constants, fs_constants;
    bool has_vs_constants, has_fs_constants;
    struct mfcpu_prog *vs, *fs;
    struct mf_air_info vs_info, fs_info;
    struct mfcs_sampler vs_inline[MFCPU_INLINE_SAMPLERS], fs_inline[MFCPU_INLINE_SAMPLERS];
    /* the FS inputs that come from the vertex stage, as (location, component) pairs */
    uint16_t var_loc[MFCPU_MAX_VARYING_COMPS];
    uint8_t var_comp[MFCPU_MAX_VARYING_COMPS], var_interp[MFCPU_MAX_VARYING_COMPS];
    unsigned vars;
    /* the pipeline on the Mali-G52 (MFCPU_WITH_MALI; built with the translation, or for WindowServer's
     * deferred pipelines on a background thread, which stores it once with release), or why it is not */
    struct mfmali_program *mali;
    char mali_err[192];
};

/* A shaded vertex: clip position, point size, layer and the varyings the FS reads (var_loc order). */
struct mfcpu_vertex {
    float pos[4];
    float psize;
    uint32_t layer;
    uint32_t var[MFCPU_MAX_VARYING_COMPS];
};

/* An attachment as memory: one image per pixel, or 2x2 samples per pixel (4x MSAA, rows of
 * 2 * width samples, 2 * height rows). */
struct mfcpu_target {
    uint8_t *p;
    uint32_t pitch, format, width, height, bpp;
    bool ms;
    uint8_t *resolve;
    uint32_t resolve_pitch;
    bool do_resolve;
};

/* A draw mfrp_draw recorded (mfcpu_draw.c): its state, with the setBytes data of both stages and the index
 * bytes copied into `bytes`, which st and dr point into. */
struct mfcpu_recorded_draw {
    struct mfrp_draw_state st;
    struct mfrp_draw dr;
    uint8_t *bytes;
    uint32_t bytes_len;
};

/* One recorded draw for the diagnostic comparison (mfcpu_pass.c): the same, without ownership. */
struct mfcpu_recorded_copy {
    struct mfrp_draw_state st;
    struct mfrp_draw dr;
    const void *bytes;
    uint32_t len;
};
struct mfcpu_recorded_set {
    struct mfcpu_recorded_copy c[MFRP_MAX_RTS];
    uint32_t count;
};

struct mfrp_pass {
    struct mfrp_pass_desc d;
    struct mfcpu_target color[MFRP_MAX_RTS], depth, stencil;
    uint32_t draws, barriers;
    uint64_t fragments, started;
    bool warned_layers;
    bool shot_after; /* diagnostics: write the framebuffer once drawn (mfcpu_pass.c) */
    struct mfrp_output output;
    bool has_output;
    struct mfcpu_recorded_draw *rec; /* the pass's draws, run by mfrp_pass_end */
    uint32_t rec_count, rec_cap;
};

/* mfcpu_draw.c: run the pass's recorded draws in order (false + err when one fails), or drop
 * them (an aborted or failed pass); both release what the draws hold */
bool mfcpu_pass_run_draws(struct mfrp_pass *pass, char *err, size_t err_size);
bool mfcpu_pass_run_first(struct mfrp_pass *pass, uint32_t n, char *err, size_t err_size);
void mfcpu_pass_drop_draws(struct mfrp_pass *pass);
/* mfcpu_draw.c: a pass's recording as mfcpu_pass.c keeps it (compare_save); its pipeline references are
 * released with mfcpu_record_release. */
void mfcpu_record_copy(const struct mfrp_pass *pass, struct mfcpu_recorded_set *out);
void mfcpu_record_release(const struct mfcpu_recorded_set *set);
/* mfcpu_pipeline.c: a pipeline reference for a recorded draw (released by mfrp_pipeline_destroy) */
void mfcpu_pipeline_retain(struct mfrp_pipeline *p);
/* The CPU programs of a drawable pipeline: made now if they are missing (false + err when they cannot be),
 * whether they are there, and a request to make them in the background. */
bool mfcpu_pipeline_cpu(struct mfrp_pipeline *pl, char *err, size_t err_size);
bool mfcpu_pipeline_has_cpu(const struct mfrp_pipeline *pl);
void mfcpu_pipeline_want_cpu(struct mfrp_pipeline *pl);

/* mfcpu_vertex.c */
unsigned mfcpu_vertex_format_comps(uint8_t format);
/* Decode one vertex attribute (MTLVertexFormat) into 4 components (float or int bits). */
void mfcpu_vertex_fetch(uint8_t format, const uint8_t *p, uint32_t out[4]);
/* Shade 'count' vertices with vertex ids ids[] of one instance; NULL + err on failure. */
bool mfcpu_shade_vertices(const struct mfrp_pipeline *pl, const struct mfrp_draw_state *st, const uint32_t *ids,
                          unsigned count, uint32_t instance, uint32_t base_instance, int32_t base_vertex,
                          struct mfcpu_vertex *out, char *err, size_t err_size);
/* mfcpu_draw.c: the pixels a triangle draw can touch as x0, y0, x1, y1 (x1, y1 exclusive, inside the pass;
 * all 0 for a draw without vertices), from its vertices shaded here, with a margin of 2 pixels for the
 * difference to another vertex stage (the Mali-G52's). The draw's scissor is not applied. false when that is
 * not known: other primitives, more than 1024 vertices or 16 instances, a vertex at or behind w = 0 (clipping
 * moves the edge), a position that is not finite, or vertices that cannot be shaded. */
bool mfcpu_draw_extent(const struct mfrp_pass *pass, const struct mfrp_draw_state *st, const struct mfrp_draw *dr,
                       uint32_t r[4]);
/* Resolve a stage's bindings to host memory. */
void mfcpu_resolve_stage(const struct mfrp_stage_bindings *b, const struct mfcs_sampler *inline_samplers,
                         struct mfcpu_buf *bufs, struct mfcpu_image *images, struct mfcs_sampler *samplers);
bool mfcpu_resolve_buffer(const struct mfcs_buffer *b, struct mfcpu_buf *out);
bool mfcpu_resolve_texture(const struct mfcs_texture *t, struct mfcpu_image *out);

/* mfcpu_raster.c */
/* Rasterise 'count' triangles (indices into v). Only the 16-row bands b with b % bands == band
 * are drawn, so 'bands' callers can share a draw (each pixel is drawn by one of them, in order). */
bool mfcpu_draw_triangles(struct mfrp_pass *pass, const struct mfrp_pipeline *pl, const struct mfrp_draw_state *st,
                          const struct mfcpu_vertex *v, const uint32_t (*tri)[3], unsigned count, unsigned band,
                          unsigned bands, char *err, size_t err_size);
void mfcpu_clear_target(const struct mfcpu_target *t, uint32_t w, uint32_t h, const double clear[4], bool depth,
                        bool stencil);
void mfcpu_resolve_target(const struct mfcpu_target *t, uint32_t w, uint32_t h);

/* mfcpu_api.c */
void mfcpu_log(const char *fmt, ...) __attribute__((format(printf, 1, 2)));
/* Whether this process draws passes on the Mali-G52 (mfmali_dev_ready; 0 in a build without the GPU path).
 * CpuDevice.m asks before WindowServer makes its first pipeline. */
int mfcpu_gpu_ready(void);
uint64_t mfcpu_now_us(void);
/* The CPU threads that run work (the caller and the workers). */
unsigned mfcpu_workers(void);
/* Run 'jobs' jobs on the CPU workers (job(i, ctx) for i < jobs) and wait for them. */
void mfcpu_parallel(unsigned jobs, void *ctx, void (*job)(unsigned, void *));
/* AIR function -> program; NULL and a message if it does not translate or compile. */
struct mfcpu_prog *mfcpu_translate(const void *bitcode, size_t size, const char *name,
                                   const struct mf_air_constants *constants,
                                   const struct mf_air_linked_function *linked, unsigned linked_count,
                                   struct mf_air_varyings *varyings, struct mf_air_info *info,
                                   struct mfcs_sampler inline_samplers[MFCPU_INLINE_SAMPLERS], char *err,
                                   size_t err_size);

#endif
