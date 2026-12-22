/* mfmali_emit.h - what mfmali_draw.c (one draw's jobs and descriptors) and mfmali_pass.c (the pass around
 * them) share while a pass is turned into a job chain. Internal to the Mali path; compiled with PAN_ARCH 7. */
#ifndef MFMALI_EMIT_H
#define MFMALI_EMIT_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "mfcpu_render.h"
#include "mfmali_dev.h"
#include "mfmali_frag.h"
#include "mfmali_pipe.h"
#include "util/format/u_formats.h"

#define RESTART 0xffffffffu
enum {
    kHierarchyMask = 0x82, /* TILER_FEATURES 0x209: 2 levels (M7) */
    kMaxJobs = 4096,
    kMaxVertices = 1u << 20,
    kMaxFlushed = 64,
    kMaxInstances = 1024, /* of one draw: each is a vertex and a tiler job of its own */
    kPrimTriangles = 3,
    kPrimStrip = 4,
};

struct job {
    uint8_t *host;
    uint64_t va;
    uint8_t type; /* MALI_JOB_TYPE_* */
    uint16_t index, dep1, dep2;
};

struct flushed {
    uint32_t object;
    uint64_t offset, bytes;
};

struct emit {
    struct mfrp_pass *pass;
    struct mfmali_region *r;
    uint32_t serial;
    char *err;
    size_t err_size;
    uint64_t tls_va, tiler_va;
    uint64_t null_surfaces_va, null_texel_va, zero_page_va;
    enum pipe_format rt_format[MFMALI_MAX_TARGETS]; /* the pass's colour attachments 0 .. targets - 1 */
    unsigned targets;
    bool stencil; /* the pass has a stencil attachment (in the tile buffer only, mfmali_frag.h) */
    struct job jobs[kMaxJobs];
    unsigned njobs;
    uint16_t last_tiler;
    struct flushed flushed[kMaxFlushed];
    unsigned nflushed;
};

struct draw {
    const struct mfrp_pipeline *pl;
    struct mfmali_program *prog;
    const struct mfrp_draw_state *st;
    uint8_t primitive;
    uint32_t count;        /* vertices (or indices) the tiler walks */
    uint32_t first, verts; /* the vertex job's range: ids first .. first + verts - 1 */
    uint32_t instances;    /* the draw's instance count */
    uint32_t instance;     /* the one mfmali_draw_emit draws */
    int32_t base_vertex_offset;
    unsigned index_type;   /* MALI_INDEX_TYPE_* */
    uint64_t indices_va;
};

/* Bindings the preload brings itself instead of draw state. */
struct own_bindings {
    uint64_t attr, attr_bufs, fs_tex, fs_smp;
    const uint8_t *blend; /* MFMALI_MAX_TARGETS BLEND descriptors */
    uint32_t written;     /* the colour attachments they write (bit k: attachment k) */
};

/* mfmali_draw.c */
/* Zeroed memory of the pass region; NULL + e->err when the pass's descriptors do not fit. */
void *mfmali_emit_alloc(struct emit *e, uint32_t bytes, uint32_t align, uint64_t *va);
/* The CPU cache lines of [offset, offset + bytes) of a plug-in object are written back (and dropped), once
 * per pass, before the GPU reads the range. */
void mfmali_emit_flush(struct emit *e, uint32_t object, uint64_t offset, uint64_t bytes);
/* Whether the GPU path draws this recorded draw (false + e->err); fills d. */
bool mfmali_draw_supported(struct emit *e, const struct mfcpu_recorded_draw *r, struct draw *d);
/* Vertex job + tiler job of instance d->instance of one draw (an instanced draw is one call per instance:
 * the instance reaches the functions through the push uniforms, per-instance attributes through their
 * buffer's address); own: bindings the caller brings instead of the draw state's. */
bool mfmali_draw_emit(struct emit *e, const struct draw *d, uint64_t viewport_va, const float vp[6],
                      const struct own_bindings *own);
/* Metal's viewport (origin, size, near, far) as the push uniforms' scale and offset (y down). */
void mfmali_viewport_words(const double v[6], float out[6]);

#endif
