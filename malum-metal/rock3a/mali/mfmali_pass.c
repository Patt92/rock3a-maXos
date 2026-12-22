/* mfmali_pass.c - a pass's job chain on the Mali-G52 (mfmali_draw.h): which passes the GPU path draws, the
 * pixels a pass can change, the load action, the framebuffer and fragment job around the draws of
 * mfmali_draw.c, running the chain and what a failed pass is dumped as. Compiled with PAN_ARCH 7. */
#define PAN_ARCH 7
#include "genxml/gen_macros.h"

#include "lib/pan_blend.h"
#include "lib/pan_encoder.h"
#include "lib/pan_shader.h"
#include "mfcpu_mem.h"
#include "mfcpu_render.h"
#include "mfmali_blend.h"
#include "mfmali_desc.h"
#include "mfmali_dev.h"
#include "mfmali_draw.h"
#include "mfmali_emit.h"
#include "mfmali_frag.h"
#include "mfmali_nir.h"
#include "mfmali_pipe.h"
#include "util/format/u_format.h"

#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

/* A draw's scissor inside the pass as x0, y0, x1, y1 (x1, y1 exclusive); the whole pass without a scissor. */
static void scissor_rect(const struct mfrp_pass *pass, const struct mfrp_draw_state *st, uint32_t r[4]) {
    const uint32_t w = pass->d.width, h = pass->d.height;
    r[0] = 0, r[1] = 0, r[2] = w, r[3] = h;
    if (st && st->has_scissor) {
        r[0] = MIN2(st->scissor[0], w);
        r[1] = MIN2(st->scissor[1], h);
        r[2] = (uint32_t)MIN2(st->scissor[0] + (uint64_t)st->scissor[2], w);
        r[3] = (uint32_t)MIN2(st->scissor[1] + (uint64_t)st->scissor[3], h);
    }
}

/* The pixels a pass can change, as x0, y0, x1, y1 on 16-pixel tile edges: the union over its draws of the
 * scissor cut to where the draw's triangles lie (mfcpu_draw_extent; the scissor alone where that is not
 * known). A pass that loads its target leaves every other tile alone, so the fragment job, the load and the
 * cache maintenance of the attachment are limited to these tiles (WindowServer redraws a 2x16 text caret in
 * a 1920x1080 pass 30 times a second, between two draws with a full-screen scissor). A clear of any colour
 * attachment, a pass whose draws are all empty and the diagnostic knob F cover the target. */
static bool clears_colour(const struct mfrp_pass *pass) {
    for (unsigned i = 0; i < MFRP_MAX_RTS; ++i)
        if (pass->d.color[i].pixel_format && pass->d.color[i].load == 2) return true;
    return false;
}

static void pass_bounds(const struct mfrp_pass *pass, uint32_t b[4]) {
    const uint32_t w = pass->d.width, h = pass->d.height;
    uint32_t u[4] = {w, h, 0, 0};
    const bool whole = clears_colour(pass) || mfmali_knob('F');
    for (uint32_t i = 0; i < pass->rec_count && !whole; ++i) {
        uint32_t r[4], x[4];
        scissor_rect(pass, &pass->rec[i].st, r);
        if (mfcpu_draw_extent(pass, &pass->rec[i].st, &pass->rec[i].dr, x)) {
            r[0] = MAX2(r[0], x[0]), r[1] = MAX2(r[1], x[1]);
            r[2] = MIN2(r[2], x[2]), r[3] = MIN2(r[3], x[3]);
        }
        if (r[0] >= r[2] || r[1] >= r[3]) continue;
        u[0] = MIN2(u[0], r[0]), u[1] = MIN2(u[1], r[1]);
        u[2] = MAX2(u[2], r[2]), u[3] = MAX2(u[3], r[3]);
    }
    if (u[0] >= u[2] || u[1] >= u[3]) u[0] = 0, u[1] = 0, u[2] = w, u[3] = h;
    b[0] = u[0] & ~15u;
    b[1] = u[1] & ~15u;
    b[2] = MIN2((u[2] + 15u) & ~15u, w);
    b[3] = MIN2((u[3] + 15u) & ~15u, h);
}

/* The VIEWPORT descriptor for the scissor r (scissor_rect); *va 0 when it is empty (the draw is skipped). */
static bool viewport_desc(struct emit *e, const uint32_t r[4], uint64_t *va) {
    *va = 0;
    if (r[0] >= r[2] || r[1] >= r[3]) return true;
    uint8_t *p = mfmali_emit_alloc(e, pan_size(VIEWPORT), 64, va);
    if (!p) return false;
    pan_cast_and_pack(p, VIEWPORT, cfg) {
        cfg.scissor_minimum_x = r[0];
        cfg.scissor_minimum_y = r[1];
        cfg.scissor_maximum_x = r[2] - 1;
        cfg.scissor_maximum_y = r[3] - 1;
    }
    return true;
}

/* The load action of colour attachment k: the attachment as texture 0 under a triangle that covers the
 * pass, scissored to the pass's bounds; the other attachments are left alone. */
static bool emit_preload(struct emit *e, unsigned k, uint64_t rt_va, const uint32_t bounds[4]) {
    struct draw d = {.primitive = kPrimTriangles, .count = 3, .verts = 3};
    const enum pipe_format format = e->rt_format[k];
    const unsigned type = util_format_is_pure_uint(format)   ? nir_type_uint32
                          : util_format_is_pure_sint(format) ? nir_type_int32
                                                             : nir_type_float32;
    d.prog = mfmali_preload_program(type, k, e->err, e->err_size);
    if (!d.prog) return false;
    const struct mfrp_attachment *a = &e->pass->d.color[k];
    const struct mfcs_texture t = {.width = e->pass->d.width, .height = e->pass->d.height, .pitch = a->pitch,
                                   .pixel_format = a->pixel_format, .levels = 1};
    struct own_bindings own;
    uint64_t surf_va, vbuf_va, viewport_va;
    uint8_t *tex = mfmali_emit_alloc(e, MFMALI_TEXTURE_BYTES, 64, &own.fs_tex);
    uint8_t *surf = mfmali_emit_alloc(e, MFMALI_SURFACE_BYTES, 64, &surf_va);
    uint8_t *smp = mfmali_emit_alloc(e, MFMALI_SAMPLER_BYTES, 64, &own.fs_smp);
    float *vbuf = mfmali_emit_alloc(e, 3 * 16, 64, &vbuf_va);
    uint8_t *attr = mfmali_emit_alloc(e, pan_size(ATTRIBUTE), 64, &own.attr);
    uint8_t *attr_bufs = mfmali_emit_alloc(e, 2 * pan_size(ATTRIBUTE_BUFFER), 64, &own.attr_bufs);
    if (!tex || !surf || !smp || !vbuf || !attr || !attr_bufs || !viewport_desc(e, bounds, &viewport_va) ||
        !mfmali_pack_texture(tex, surf, surf_va, &t, &rt_va, e->err, e->err_size))
        return false;
    const struct mfcs_sampler nearest = {.valid = 1};
    mfmali_pack_sampler(smp, &nearest);
    static const float tri[12] = {-1, -1, 0, 1, 3, -1, 0, 1, -1, 3, 0, 1};
    memcpy(vbuf, tri, sizeof(tri));
    pan_cast_and_pack(attr_bufs, ATTRIBUTE_BUFFER, cfg) {
        cfg.pointer = vbuf_va;
        cfg.stride = 16;
        cfg.size = sizeof(tri);
    }
    pan_cast_and_pack(attr, ATTRIBUTE, cfg) {
        cfg.format = mfmali_hw_format(PIPE_FORMAT_R32G32B32A32_FLOAT);
    }
    uint8_t blend_desc[MFMALI_MAX_TARGETS * MFMALI_BLEND_BYTES];
    bool reads_dest;
    const struct mfrp_color_desc replace = {.pixel_format = a->pixel_format, .write_mask = 0xf};
    for (unsigned i = 0; i < MFMALI_MAX_TARGETS; ++i)
        if (i != k) mfmali_pack_blend_off(blend_desc + i * MFMALI_BLEND_BYTES);
    if (!mfmali_pack_blend(blend_desc + k * MFMALI_BLEND_BYTES, &replace, k, format,
                           d.prog->fs.info.bifrost.blend[k].type, 0, 0, &reads_dest, e->err, e->err_size))
        return false;
    own.blend = blend_desc;
    own.written = 1u << k;
    const double full[6] = {0, 0, e->pass->d.width, e->pass->d.height, 0, 1};
    float vp[6];
    mfmali_viewport_words(full, vp);
    return mfmali_draw_emit(e, &d, viewport_va, vp, &own);
}

/* Job headers, now that the chain's order is known: vertex/tiler jobs in one chain. */
static void link_jobs(struct emit *e) {
    for (unsigned i = 0; i < e->njobs; ++i) {
        const struct job *j = &e->jobs[i];
        const uint64_t next = i + 1 < e->njobs ? e->jobs[i + 1].va : 0;
        pan_section_pack(j->host, COMPUTE_JOB, HEADER, cfg) {
            cfg.type = j->type;
            cfg.index = j->index;
            cfg.dependency_1 = j->dep1;
            cfg.dependency_2 = j->dep2;
            cfg.next = next;
            cfg.invalidate_cache = mfmali_knob('I'); /* diagnostics */
        }
    }
}

/* Diagnostics: a pass in full (targets, and per draw the pipeline's colour descriptions and the
 * depth/stencil state), to see what an application needs. */
void mfmali_log_pass(const struct mfrp_pass *pass, const char *what) {
    for (unsigned i = 0; i < MFRP_MAX_RTS; ++i) {
        const struct mfrp_attachment *c = &pass->d.color[i];
        if (c->pixel_format)
            mfcpu_log("GPU: %s pass %ux%u colour %u: format %u pitch %u load %u store %u resolve %u", what, pass->d.width,
                      pass->d.height, i, c->pixel_format, c->pitch, c->load, c->store, c->resolve);
    }
    const struct mfrp_attachment *z = &pass->d.depth, *t = &pass->d.stencil;
    mfcpu_log("GPU: %s pass depth: format %u pitch %u load %u store %u clear %g; stencil: format %u pitch %u "
              "load %u store %u clear %g; %u draws", what, z->pixel_format, z->pitch, z->load, z->store, z->clear[0],
              t->pixel_format, t->pitch, t->load, t->store, t->clear[1], pass->rec_count);
    for (uint32_t i = 0; i < pass->rec_count && i < 12; ++i) {
        const struct mfrp_draw_state *st = &pass->rec[i].st;
        const struct mfrp_pipeline_desc *d = &st->pipeline->d;
        char colours[160] = "";
        int n = 0;
        for (unsigned k = 0; k < MFRP_MAX_RTS && n >= 0 && (size_t)n < sizeof(colours); ++k)
            if (d->color[k].pixel_format)
                n += snprintf(colours + n, sizeof(colours) - (size_t)n, " c%u fmt %u blend %u (%u %u %u/%u %u %u) mask %u;", k,
                              d->color[k].pixel_format, d->color[k].blend, d->color[k].src_rgb, d->color[k].dst_rgb,
                              d->color[k].op_rgb, d->color[k].src_a, d->color[k].dst_a, d->color[k].op_a,
                              d->color[k].write_mask);
        const struct mfrp_stencil_face *f = &st->stencil_front, *b = &st->stencil_back;
        mfcpu_log("GPU:   draw %u %s:%s depth cmp %u write %u; stencil %u front cmp %u ops %u %u %u masks %02x %02x ref %u, "
                  "back cmp %u ops %u %u %u masks %02x %02x ref %u; cull %u", i, st->pipeline->name, colours,
                  st->depth_compare, st->depth_write, st->stencil_enabled, f->compare, f->fail, f->depth_fail, f->pass,
                  f->read_mask, f->write_mask, st->stencil_ref_front, b->compare, b->fail, b->depth_fail, b->pass,
                  b->read_mask, b->write_mask, st->stencil_ref_back, st->cull_mode);
        mfcpu_log("GPU:   draw %u: primitive %u, %u vertices from %u, %u instances, indexed %u, scissor %u (%u,%u %ux%u)", i,
                  pass->rec[i].dr.primitive, pass->rec[i].dr.vertex_count, pass->rec[i].dr.vertex_start,
                  pass->rec[i].dr.instance_count, pass->rec[i].dr.indexed, st->has_scissor, st->scissor[0], st->scissor[1],
                  st->scissor[2], st->scissor[3]);
    }
}

/* The first passes of a process the GPU path does not draw. */
static void log_refused_pass(const struct mfrp_pass *pass) {
    static uint32_t logged;
    if (__atomic_fetch_add(&logged, 1, __ATOMIC_RELAXED) < 6) mfmali_log_pass(pass, "refused");
}

/* Which passes the GPU path draws: up to MFMALI_MAX_TARGETS single-sampled colour attachments without a
 * gap, each in a format the tile buffer holds (blendable ones, and the others raw: WindowServer composites
 * in RGBA16Float, which v7 does not blend in fixed function) with 64-byte aligned rows, no depth, and an S8
 * stencil attachment that is neither loaded nor stored (it then lives in the tile buffer only; RenderBox
 * draws every pass with one, to cover paths). Fills e->rt_format, e->targets and e->stencil. */
static bool target_supported(struct emit *e) {
    const struct mfrp_pass *pass = e->pass;
    const struct mfrp_attachment *z = &pass->d.depth, *s = &pass->d.stencil;
    bool ok = pass->color[0].p && !pass->depth.p && !z->pixel_format && pass->d.samples <= 1 && pass->d.layers <= 1 &&
              pass->d.width && pass->d.height && pass->d.width <= 4096 && pass->d.height <= 4096;
    e->targets = 0;
    for (unsigned i = 0; ok && i < MFRP_MAX_RTS; ++i) {
        const struct mfrp_attachment *a = &pass->d.color[i];
        if (!pass->color[i].p) continue;
        e->rt_format[i] = (enum pipe_format)mfmali_pixel_format(a->pixel_format);
        ok = i == e->targets && i < MFMALI_MAX_TARGETS && e->rt_format[i] && !(a->pitch & 63u) &&
             a->pitch >= (uint64_t)pass->d.width * util_format_get_blocksize(e->rt_format[i]);
        e->targets = i + 1u;
    }
    e->stencil = pass->stencil.p != NULL || s->pixel_format != 0;
    if (e->stencil) ok = ok && s->pixel_format == 253 /* MTLPixelFormatStencil8 */ && s->load != 1 && !s->store;
    if (!ok) {
        const struct mfrp_attachment *a = &pass->d.color[0];
        unsigned targets = 0;
        for (unsigned i = 0; i < MFRP_MAX_RTS; ++i)
            targets += pass->color[i].p != NULL;
        snprintf(e->err, e->err_size,
                 "GPU: pass %ux%u not drawn on the Mali-G52 yet: format %u pitch %u, %u colour targets, %u samples, "
                 "%u layers, depth format %u load %u store %u, stencil format %u load %u store %u",
                 pass->d.width, pass->d.height, a->pixel_format, a->pitch, targets, pass->d.samples, pass->d.layers,
                 z->pixel_format, z->load, z->store, s->pixel_format, s->load, s->store);
        log_refused_pass(pass);
    }
    return ok;
}

/* The GPU address of colour attachment k, its rows of the pass's bounds flushed: no dirty CPU line of the
 * rows the GPU loads and writes may be written back over its tiles. 0 + e->err when it cannot be a target. */
static uint64_t target_va(struct emit *e, unsigned k, const uint32_t bounds[4]) {
    const struct mfrp_attachment *a = &e->pass->d.color[k];
    const uint64_t va = mfmali_object_va(a->handle, a->offset, (uint64_t)a->pitch * e->pass->d.height, e->serial,
                                         e->err, e->err_size);
    if (!va) return 0;
    mfmali_emit_flush(e, a->handle, a->offset + (uint64_t)bounds[1] * a->pitch, (uint64_t)(bounds[3] - bounds[1]) * a->pitch);
    if (va & 63u) {
        snprintf(e->err, e->err_size, "GPU: colour attachment %u at 0x%llx is not 64-byte aligned", k,
                 (unsigned long long)va);
        return 0;
    }
    return va;
}

/* Everything but the fragment job; false + e->err when the pass cannot be drawn on the GPU. */
static bool emit_pass(struct emit *e, struct mfmali_pass *fp) {
    struct mfrp_pass *pass = e->pass;
    if (!target_supported(e)) return false;
    uint32_t bounds[4];
    pass_bounds(pass, bounds);
    uint64_t rt_va[MFMALI_MAX_TARGETS] = {0};
    for (unsigned k = 0; k < e->targets; ++k)
        if (!(rt_va[k] = target_va(e, k, bounds))) return false;
    uint64_t heap_desc_va, samples_va, fbd_va;
    uint32_t heap_bytes = 0;
    const uint64_t heap_va = mfmali_heap_va(&heap_bytes);
    uint8_t *tls = mfmali_emit_alloc(e, pan_size(LOCAL_STORAGE), 64, &e->tls_va);
    uint8_t *heap_desc = mfmali_emit_alloc(e, pan_size(TILER_HEAP), 64, &heap_desc_va);
    uint8_t *tiler = mfmali_emit_alloc(e, pan_size(TILER_CONTEXT), 64, &e->tiler_va);
    uint8_t *samples = mfmali_emit_alloc(e, MFMALI_SAMPLE_TABLE_BYTES, 64, &samples_va);
    uint8_t *fbd = mfmali_emit_alloc(e, MFMALI_FBD_BYTES, 64, &fbd_va);
    if (!tls || !heap_desc || !tiler || !samples || !fbd) return false;
    /* register spills of the pass's shaders: one stack slot per thread (pan_emit_tls, mfmali_dev.h) */
    uint32_t spill = 0;
    for (uint32_t i = 0; i < pass->rec_count; ++i) {
        const struct mfmali_program *p = __atomic_load_n(&pass->rec[i].st.pipeline->mali, __ATOMIC_ACQUIRE);
        if (p) spill = MAX3(spill, p->vs.info.tls_size, p->fs.info.tls_size);
    }
    pan_cast_and_pack(tls, LOCAL_STORAGE, cfg) {
        cfg.wls_instances = MALI_LOCAL_STORAGE_NO_WORKGROUP_MEM;
        if (spill) {
            cfg.tls_size = pan_get_stack_shift(spill);
            cfg.tls_base_pointer = mfmali_stack_va();
        }
    }
    pan_cast_and_pack(heap_desc, TILER_HEAP, cfg) {
        cfg.size = heap_bytes;
        cfg.base = heap_va;
        cfg.bottom = heap_va;
        cfg.top = heap_va + heap_bytes;
    }
    pan_cast_and_pack(tiler, TILER_CONTEXT, cfg) {
        cfg.hierarchy_mask = kHierarchyMask;
        cfg.fb_width = pass->d.width;
        cfg.fb_height = pass->d.height;
        cfg.heap = heap_desc_va;
        cfg.sample_pattern = MALI_SAMPLE_PATTERN_SINGLE_SAMPLED;
    }
    mfmali_emit_sample_table(samples);
    *fp = (struct mfmali_pass){.fbd_va = fbd_va, .sample_table_va = samples_va, .tiler_va = e->tiler_va,
                               .invalidate_cache = mfmali_knob('I'),
                               .bounded = true, .min_x = (uint16_t)bounds[0], .min_y = (uint16_t)bounds[1],
                               .max_x = (uint16_t)(bounds[2] - 1u), .max_y = (uint16_t)(bounds[3] - 1u),
                               .more_count = e->targets - 1u};
    if (e->stencil) {
        /* every tile starts with the clear value (0 when the pass does not care); nothing is written back,
         * the attachment's memory is only named */
        const struct mfrp_attachment *s = &pass->d.stencil;
        fp->stencil = (struct mfmali_stencil){.present = true, .clear = s->load == 2 ? (uint8_t)s->clear[1] : 0,
                                              .row_stride = s->pitch};
        if (s->handle) {
            fp->stencil.base_va = mfmali_object_va(s->handle, s->offset, (uint64_t)s->pitch * pass->d.height, e->serial,
                                                   e->err, e->err_size);
            if (!fp->stencil.base_va) return false;
        }
    }
    for (unsigned k = 0; k < e->targets; ++k) {
        const struct mfrp_attachment *a = &pass->d.color[k];
        struct mfmali_target *t = k ? &fp->more[k - 1u] : &fp->rt;
        *t = (struct mfmali_target){.base_va = rt_va[k], .row_stride = a->pitch, .width = pass->d.width,
                                    .height = pass->d.height, .pipe_format = e->rt_format[k]};
        if (a->load == 2) {
            t->clear_enable = 1;
            mfmali_clear_words(e->rt_format[k], a->clear, t->clear);
        } else if (!mfmali_knob('P') && !emit_preload(e, k, rt_va[k], bounds)) {
            return false; /* load, and don't care as the CPU keeps them */
        }
    }
    for (uint32_t i = 0; i < pass->rec_count; ++i) {
        const struct mfcpu_recorded_draw *r = &pass->rec[i];
        struct draw d;
        uint64_t viewport_va = 0;
        float vp[6];
        uint32_t scissor[4];
        mfmali_viewport_words(r->st.viewport, vp);
        scissor_rect(pass, &r->st, scissor);
        if (!mfmali_draw_supported(e, r, &d) || !viewport_desc(e, scissor, &viewport_va)) return false;
        for (d.instance = 0; d.instance < d.instances; ++d.instance)
            if (!mfmali_draw_emit(e, &d, viewport_va, vp, NULL)) return false;
    }
    if (!e->njobs) fp->tiler_va = 0; /* a clear without draws (mfmali_frag.h) */
    return true;
}

/* What a failed pass drew: its target, load action and up to three draws' pipelines and first textures. */
static void describe(const struct mfrp_pass *pass, char *out, size_t size) {
    const struct mfrp_attachment *a = &pass->d.color[0];
    int n = snprintf(out, size, "; pass %ux%u format %u pitch %u load %u, colour 1 format %u, stencil format %u, %u draws",
                     pass->d.width, pass->d.height, a->pixel_format, a->pitch, a->load, pass->d.color[1].pixel_format,
                     pass->d.stencil.pixel_format, pass->rec_count);
    for (uint32_t i = 0; i < pass->rec_count && i < 3 && n > 0 && (size_t)n < size; ++i) {
        const struct mfrp_draw_state *st = &pass->rec[i].st;
        const struct mfcs_texture *t = &st->fs.textures[0];
        n += snprintf(out + n, size - (size_t)n, "; %s prim %u tex0 %ux%u fmt %u pitch %u off %u levels %u",
                      st->pipeline->name, pass->rec[i].dr.primitive, t->width, t->height, t->pixel_format, t->pitch,
                      t->offset, t->levels);
    }
}

/* Diagnostics: the first three failed passes' descriptors and the shader region to /private/tmp, for
 * pandecode on the host (malum-metal/rock3a/mali/mali_decode.c). Layout: struct dump, pass bytes, shader bytes. */
struct dump {
    char magic[8]; /* "MFMALID1" */
    uint64_t pass_va, shader_va, head_va, frag_va;
    uint32_t pass_bytes, shader_bytes;
};

static void dump_failure(const struct emit *e, uint64_t frag_va) {
    static unsigned dumped;
    if (dumped >= 3) return;
    char path[64];
    snprintf(path, sizeof(path), "/private/tmp/mfmali-fail-%u.bin", dumped++);
    const int fd = open(path, O_WRONLY | O_CREAT | O_TRUNC, 0644);
    if (fd < 0) return;
    const struct mfmali_region *sh = mfmali_shader_region();
    const struct dump h = {{'M', 'F', 'M', 'A', 'L', 'I', 'D', '1'}, e->r->va, sh->va, e->njobs ? e->jobs[0].va : 0,
                           frag_va, e->r->used, sh->used};
    bool ok = write(fd, &h, sizeof(h)) == (ssize_t)sizeof(h) &&
                    write(fd, e->r->host, e->r->used) == (ssize_t)e->r->used &&
                    write(fd, sh->host, sh->used) == (ssize_t)sh->used;
    /* then each draw's bound buffers (up to 64 KiB from their offset): draw, stage (0 vertex, 1 fragment), slot,
     * byte count (u32 each), the bytes */
    for (uint32_t i = 0; ok && i < e->pass->rec_count; ++i) {
        for (uint32_t stage = 0; stage < 2; ++stage) {
            const struct mfrp_stage_bindings *b = stage ? &e->pass->rec[i].st.fs : &e->pass->rec[i].st.vs;
            for (uint32_t slot = 0; slot < MFMALI_MAX_BUFFERS; ++slot) {
                const struct mfcs_buffer *buf = &b->buffers[slot];
                uint64_t avail = 0;
                const uint8_t *data = buf->bytes && buf->bytes_len ? buf->bytes
                                      : buf->handle ? mfcpu_mem_host(buf->handle, buf->offset, 1, &avail) : NULL;
                if (!data) continue;
                if (buf->bytes && buf->bytes_len) avail = buf->bytes_len;
                const uint32_t rec[4] = {i, stage, slot, (uint32_t)MIN2(avail, 65536u)};
                ok = write(fd, rec, sizeof(rec)) == (ssize_t)sizeof(rec) &&
                     write(fd, data, rec[3]) == (ssize_t)rec[3];
            }
        }
    }
    close(fd);
    mfcpu_log("GPU: failed pass written to %s%s", path, ok ? "" : " (incomplete)");
}

int mfmali_pass_run(struct mfrp_pass *pass, char *why, size_t why_size) {
    if (!mfmali_dev_ready()) {
        snprintf(why, why_size, "GPU: Mali path not available");
        return 0;
    }
    if (!pass->rec_count && !clears_colour(pass)) return 1; /* loads, draws nothing: nothing to do */
    struct emit *e = calloc(1, sizeof(*e));
    if (!e) {
        snprintf(why, why_size, "GPU: out of memory");
        return 0;
    }
    static uint32_t serial;
    mfmali_lock();
    e->pass = pass;
    e->r = mfmali_pass_region();
    /* diagnostics D: every other pass in the region's upper half, so no descriptor reuses the last pass's address */
    e->r->used = mfmali_knob('D') && (serial & 1u) ? e->r->bytes / 2u : 0u;
    e->serial = ++serial;
    e->err = why;
    e->err_size = why_size;
    struct mfmali_pass fp;
    uint64_t frag_va = 0;
    uint8_t *frag = NULL;
    bool ok = emit_pass(e, &fp);
    if (ok) frag = mfmali_emit_alloc(e, MFMALI_FRAGMENT_JOB_BYTES, 64, &frag_va);
    ok = frag && mfmali_emit_pass(e->r->host + (fp.fbd_va - e->r->va), frag, &fp, why, (unsigned)why_size);
    int result = 0;
    if (ok) {
        link_jobs(e);
        mfmali_cache_flush(e->r->host, e->r->used);
        uint32_t exception = 0, fault = 0;
        uint64_t fault_va = 0;
        if (e->njobs && !mfmali_run(e->jobs[0].va, &exception, &fault, &fault_va)) {
            snprintf(why, why_size, "GPU: vertex/tiler chain failed: exception 0x%08x, AS1 fault 0x%x at 0x%llx",
                     exception, fault, (unsigned long long)fault_va);
        } else if (!mfmali_run(frag_va, &exception, &fault, &fault_va)) {
            const int n = snprintf(why, why_size, "GPU: fragment job failed: exception 0x%08x, AS1 fault 0x%x at 0x%llx",
                                   exception, fault, (unsigned long long)fault_va);
            if (n > 0 && (size_t)n < why_size) describe(pass, why + n, why_size - (size_t)n);
            dump_failure(e, frag_va);
            result = -1;
        } else {
            result = 1;
        }
        /* drop the lines the CPU may have fetched of the rows the GPU wrote (the pass's bounds) */
        for (unsigned k = 0; k < e->targets; ++k) {
            const struct mfrp_attachment *a = &pass->d.color[k];
            const uint64_t first = (uint64_t)fp.min_y * a->pitch;
            const uint64_t written = ((uint64_t)fp.max_y + 1u) * a->pitch - first;
            mfmali_cache_flush(mfcpu_mem_host(a->handle, a->offset + first, written, NULL), written);
        }
    }
    mfmali_unlock();
    free(e);
    return result;
}
