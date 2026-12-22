/* mfmali_draw.c - see mfmali_draw.h. Compiled with PAN_ARCH 7; descriptors as gallium/drivers/panfrost's
 * jm path emits them (pan_jm.c, pan_cmdstream.c: varyings, attributes, index ranges). */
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
#include "mfmali_frag.h"
#include "mfmali_nir.h"
#include "mfmali_pipe.h"
#include "util/format/u_format.h"

#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#define RESTART 0xffffffffu
enum {
    kHierarchyMask = 0x82, /* TILER_FEATURES 0x209: 2 levels (M7) */
    kMaxJobs = 4096,
    kMaxVertices = 1u << 20,
    kMaxFlushed = 64,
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
    enum pipe_format rt_format;
    struct job jobs[kMaxJobs];
    unsigned njobs;
    uint16_t last_tiler;
    struct flushed flushed[kMaxFlushed];
    unsigned nflushed;
};

static void *alloc(struct emit *e, uint32_t bytes, uint32_t align, uint64_t *va) {
    void *p = mfmali_region_alloc(e->r, bytes, align, va);
    if (!p) snprintf(e->err, e->err_size, "GPU: pass descriptors exceed %u bytes", e->r->bytes);
    else memset(p, 0, bytes);
    return p;
}

/* The CPU cache lines of [offset, offset + bytes) of a plug-in object are written back (and dropped), once per
 * pass, before the GPU reads the range. */
static void flush_once(struct emit *e, uint32_t object, uint64_t offset, uint64_t bytes) {
    for (unsigned i = 0; i < e->nflushed; ++i)
        if (e->flushed[i].object == object && e->flushed[i].offset <= offset &&
            offset + bytes <= e->flushed[i].offset + e->flushed[i].bytes)
            return;
    mfmali_cache_flush(mfcpu_mem_host(object, offset, bytes, NULL), bytes);
    if (e->nflushed < kMaxFlushed) e->flushed[e->nflushed++] = (struct flushed){object, offset, bytes};
}

/* GPU address of [offset, offset + bytes) of a plug-in object the GPU may read anywhere in that range. */
static uint64_t object_va(struct emit *e, uint32_t object, uint64_t offset, uint64_t bytes) {
    const uint64_t va = mfmali_object_va(object, offset, bytes, e->serial, e->err, e->err_size);
    if (va) flush_once(e, object, offset, bytes);
    return va;
}

/* A buffer binding: setBytes data copied into the pass region, else the object. */
static uint64_t buffer_va(struct emit *e, const struct mfcs_buffer *b, uint64_t *bytes) {
    if (b->bytes && b->bytes_len) {
        uint64_t va = 0;
        void *p = alloc(e, b->bytes_len, 64, &va);
        if (p) memcpy(p, b->bytes, b->bytes_len);
        *bytes = b->bytes_len;
        return p ? va : 0;
    }
    uint64_t avail = 0;
    if (!b->handle) {
        /* an unbound slot reads zeroes, as on the CPU path: one zeroed page per pass */
        if (!e->zero_page_va && !alloc(e, 4096, 64, &e->zero_page_va)) return 0;
        *bytes = 4096;
        return e->zero_page_va;
    }
    if (!mfcpu_mem_host(b->handle, b->offset, b->size, &avail)) {
        snprintf(e->err, e->err_size, "GPU: buffer (handle %u offset %u) is not mapped", b->handle, b->offset);
        return 0;
    }
    *bytes = b->size ? b->size : avail;
    return object_va(e, b->handle, b->offset, *bytes);
}

static struct job *add_job(struct emit *e, uint8_t type, uint32_t bytes, uint64_t *va) {
    if (e->njobs == kMaxJobs) {
        snprintf(e->err, e->err_size, "GPU: more than %u jobs in a pass", kMaxJobs);
        return NULL;
    }
    struct job *j = &e->jobs[e->njobs];
    j->host = alloc(e, bytes, 64, &j->va);
    if (!j->host) return NULL;
    j->type = type;
    j->index = (uint16_t)(e->njobs + 1);
    j->dep1 = j->dep2 = 0;
    e->njobs++;
    *va = j->va;
    return j;
}

/* ---- per-draw state ------------------------------------------------------------ */

static bool push_uniforms(struct emit *e, const struct mfmali_stage *st, const struct mfrp_stage_bindings *b,
                          const float viewport[6], int32_t vertex_offset, uint64_t *va) {
    const unsigned words = MAX2(st->info.fau.count, MFMALI_PUSH_RESERVED_WORDS);
    uint32_t *w = alloc(e, words * 4u, 16, va);
    if (!w) return false;
    for (unsigned slot = 0; slot < MFMALI_MAX_BUFFERS; ++slot) {
        if (!(st->buffers >> slot & 1)) continue;
        uint64_t bytes = 0;
        static const struct mfcs_buffer unbound;
        /* diagnostics: Z every slot, a digit that slot on the zero page */
        const bool zero = mfmali_knob('Z') || (slot < 10 && mfmali_knob((char)('0' + slot)));
        const uint64_t a = buffer_va(e, zero ? &unbound : &b->buffers[slot], &bytes);
        if (!a) return false;
        static uint32_t misaligned;
        if ((a & 15u) && misaligned++ < 16) /* diagnostics: LOAD.i128 from a buffer wants 16-byte alignment */
            mfcpu_log("GPU: buffer slot %u at 0x%llx (handle %u offset %u, %u setBytes) is not 16-byte aligned",
                      slot, (unsigned long long)a, b->buffers[slot].handle, b->buffers[slot].offset,
                      b->buffers[slot].bytes_len);
        memcpy(w + 2 * slot, &a, 8);
    }
    memcpy((uint8_t *)w + MFMALI_PUSH_VIEWPORT, viewport, 6 * sizeof(float));
    memcpy((uint8_t *)w + MFMALI_PUSH_VERTEX_OFFSET, &vertex_offset, 4);
    for (unsigned i = 0; i < MFCS_MAX_TEXTURES && i < 16; ++i) {
        const struct mfcs_texture *t = &b->textures[i];
        const uint32_t info[4] = {t->width, t->height, t->kind == MFCS_TEX_3D && t->layers ? t->layers : 1,
                                  t->levels > 1 ? t->levels : 1};
        memcpy((uint8_t *)w + MFMALI_PUSH_TEX_INFO + 16u * i, info, 16);
    }
    for (unsigned i = st->info.fau.reserved; i < st->info.fau.count; ++i)
        w[i] = st->info.fau.words[i].constant;
    return true;
}

/* A 1x1 RGBA8 texture over zeroes in the pass region (one per pass). */
static bool null_texture(struct emit *e, void *desc) {
    if (!e->null_surfaces_va) {
        uint64_t texel_va = 0;
        uint8_t *surface = alloc(e, MFMALI_SURFACE_BYTES, 64, &e->null_surfaces_va);
        if (!surface || !alloc(e, 64, 64, &texel_va)) return false;
        e->null_texel_va = texel_va;
    }
    const struct mfcs_texture t = {.width = 1, .height = 1, .pitch = 64, .pixel_format = 70, .levels = 1};
    uint8_t *surfaces = e->r->host + (e->null_surfaces_va - e->r->va);
    return mfmali_pack_texture(desc, surfaces, e->null_surfaces_va, &t, &e->null_texel_va, e->err, e->err_size);
}

static bool textures(struct emit *e, const struct mfmali_stage *st, const struct mfrp_stage_bindings *b,
                     uint64_t *tex_va, uint64_t *smp_va) {
    *tex_va = *smp_va = 0;
    const unsigned ntex = st->info.texture_count, nsmp = st->info.sampler_count;
    uint8_t *tex = ntex ? alloc(e, ntex * MFMALI_TEXTURE_BYTES, 64, tex_va) : NULL;
    uint8_t *smp = nsmp ? alloc(e, nsmp * MFMALI_SAMPLER_BYTES, 64, smp_va) : NULL;
    if ((ntex && !tex) || (nsmp && !smp)) return false;
    for (unsigned i = 0; i < ntex; ++i) {
        if (!(st->air.texture_mask >> i & 1) || mfmali_knob('T')) {
            /* slots the shader does not use still hold a valid descriptor (zeros fault the fragment job:
             * IMPRECISE_FAULT 0x5b, found in a WindowServer pass dump) */
            if (!null_texture(e, tex + i * MFMALI_TEXTURE_BYTES)) return false;
            continue;
        }
        struct mfcs_texture one_level;
        const struct mfcs_texture *t = &b->textures[i];
        if (mfmali_knob('N') && t->levels > 1) { /* diagnostics: level 0 only */
            one_level = *t;
            one_level.levels = 1;
            t = &one_level;
        }
        const unsigned levels = t->levels > 1 ? MIN2(t->levels, MFCS_MAX_LEVELS) : 1;
        uint64_t level_va[MFCS_MAX_LEVELS], surfaces_va = 0;
        uint8_t *surfaces = alloc(e, levels * MFMALI_SURFACE_BYTES, 64, &surfaces_va);
        if (!surfaces) return false;
        for (unsigned l = 0; l < levels; ++l) {
            const uint64_t off = l ? t->level_offset[l] : t->offset;
            const uint32_t slices = t->kind == MFCS_TEX_3D ? MAX2((t->layers ? t->layers : 1) >> l, 1u) : 1u;
            const uint64_t bytes = (uint64_t)(l ? t->level_pitch[l] : t->pitch) * MAX2(t->height >> l, 1u) * slices;
            level_va[l] = t->handle ? object_va(e, t->handle, off, bytes) : 0;
            if (!level_va[l]) {
                if (!t->handle) snprintf(e->err, e->err_size, "GPU: texture %u is not bound", i);
                return false;
            }
        }
        if (!mfmali_pack_texture(tex + i * MFMALI_TEXTURE_BYTES, surfaces, surfaces_va, t, level_va, e->err,
                                 e->err_size))
            return false;
    }
    for (unsigned i = 0; i < nsmp; ++i) {
        static const struct mfcs_sampler unused = {.valid = 1};
        const struct mfcs_sampler *s = (st->air.sampler_mask >> i & 1) && i < MFCS_MAX_SAMPLERS ? &b->samplers[i] : &unused;
        for (unsigned k = 0; k < st->air.inline_sampler_count; ++k)
            if (st->inline_slot[k] == i) s = &st->inline_samplers[k];
        if (mfmali_knob('S')) s = &unused; /* diagnostics: default sampler everywhere */
        mfmali_pack_sampler(smp + i * MFMALI_SAMPLER_BYTES, s);
    }
    return true;
}

/* The vertex function's attributes: ATTRIBUTE by Metal attribute index, one ATTRIBUTE_BUFFER per binding
 * they read (64-byte aligned base, the rest in the attribute offset, as pan_emit_vertex_data). */
static bool attributes(struct emit *e, const struct mfrp_pipeline *pl, const struct mfrp_draw_state *ds,
                       uint64_t *attr_va, uint64_t *buf_va) {
    const struct mfrp_pipeline_desc *d = &pl->d;
    const uint32_t read = pl->mali->vs.air.vertex_input_mask;
    uint8_t *attrs = alloc(e, MFRP_MAX_ATTRS * pan_size(ATTRIBUTE), 64, attr_va);
    uint8_t *bufs = alloc(e, (MFRP_MAX_ATTRS + 1) * pan_size(ATTRIBUTE_BUFFER), 64, buf_va);
    if (!attrs || !bufs) return false;
    unsigned nbufs = 0;
    for (unsigned i = 0; i < MFRP_MAX_ATTRS; ++i) {
        if (!(read >> i & 1)) {
            /* holes between read attributes hold a constant attribute rather than zeroes (as texture slots) */
            pan_cast_and_pack(attrs + i * pan_size(ATTRIBUTE), ATTRIBUTE, cfg) {
                cfg.format = MALI_CONSTANT << 12;
            }
            continue;
        }
        const struct mfrp_vertex_attr *a = &d->attr[i];
        const unsigned format = d->has_vertex_desc ? mfmali_vertex_format(a->format) : 0;
        const struct mfrp_vertex_layout *l = a->buffer < MFCS_MAX_BUFFERS ? &d->layout[a->buffer] : NULL;
        if (!format || !l || l->step_function != 1) {
            snprintf(e->err, e->err_size, "GPU: attribute %u: vertex format %u / step function %u", i, a->format,
                     l ? l->step_function : 0);
            return false;
        }
        const struct mfcs_buffer *b = &ds->vs.buffers[a->buffer];
        const uint32_t stride = l->stride == MFRP_STRIDE_DYNAMIC ? b->attr_stride : l->stride;
        uint64_t bytes = 0;
        const uint64_t va = buffer_va(e, b, &bytes);
        if (!va) return false;
        pan_cast_and_pack(bufs + nbufs * pan_size(ATTRIBUTE_BUFFER), ATTRIBUTE_BUFFER, cfg) {
            cfg.pointer = va & ~63ull;
            cfg.stride = stride;
            cfg.size = (uint32_t)MIN2(bytes + (va & 63u), 0xffffffffull);
        }
        pan_cast_and_pack(attrs + i * pan_size(ATTRIBUTE), ATTRIBUTE, cfg) {
            cfg.buffer_index = nbufs;
            cfg.format = mfmali_hw_format(format);
            cfg.offset = a->offset + (uint32_t)(va & 63u);
        }
        nbufs++;
    }
    return true;
}

/* Varying buffers (general, position, point size) for `count` vertices and the ATTRIBUTE arrays of both
 * stages (panfrost_bi_emit_varying_descs). */
static bool varyings(struct emit *e, const struct mfmali_program *p, uint32_t count, uint64_t *vs_va, uint64_t *fs_va,
                     uint64_t *bufs_va, uint64_t *pos_va) {
    const struct pan_varying_layout *vl = &p->layout, *fl = &p->fs.info.varyings.formats;
    const bool psiz = pan_varying_layout_find_slot(vl, VARYING_SLOT_PSIZ) != NULL;
    const uint32_t stride = vl->generic_size_B;
    uint64_t gen_va = 0, psiz_va = 0;
    if ((stride && !alloc(e, stride * count, 64, &gen_va)) || !alloc(e, 16u * count, 64, pos_va) ||
        (psiz && !alloc(e, 2u * count, 64, &psiz_va)))
        return false;
    uint8_t *bufs = alloc(e, 4 * pan_size(ATTRIBUTE_BUFFER), 64, bufs_va);
    uint8_t *vs = alloc(e, MAX2(vl->count, 1u) * pan_size(ATTRIBUTE), 64, vs_va);
    uint8_t *fs = alloc(e, MAX2(fl->count, 1u) * pan_size(ATTRIBUTE), 64, fs_va);
    if (!bufs || !vs || !fs) return false;
    const uint64_t buf_ptr[3] = {gen_va, *pos_va, psiz_va};
    const uint32_t buf_stride[3] = {stride, 16, 2};
    for (unsigned i = 0; i < (psiz ? 3u : 2u); ++i)
        pan_cast_and_pack(bufs + i * pan_size(ATTRIBUTE_BUFFER), ATTRIBUTE_BUFFER, cfg) {
            cfg.pointer = buf_ptr[i];
            cfg.stride = buf_stride[i];
            cfg.size = buf_stride[i] * count;
        }
    /* empty layout slots (a fragment function reading its position has one) hold a constant varying:
     * a zeroed descriptor faults the fragment job (IMPRECISE_FAULT, WindowServer's blur passes) */
    for (unsigned i = 0; i < vl->count; ++i)
        if (!pan_varying_layout_slot_at(vl, i))
            pan_cast_and_pack(vs + i * pan_size(ATTRIBUTE), ATTRIBUTE, cfg) {
                cfg.offset_enable = false;
                cfg.format = MALI_CONSTANT << 12;
            }
    for (unsigned i = 0; i < fl->count; ++i)
        if (!pan_varying_layout_slot_at(fl, i))
            pan_cast_and_pack(fs + i * pan_size(ATTRIBUTE), ATTRIBUTE, cfg) {
                cfg.offset_enable = false;
                cfg.format = MALI_CONSTANT << 12;
            }
    for (unsigned i = 0; i < vl->count; ++i) {
        const struct pan_varying_slot *slot = pan_varying_layout_slot_at(vl, i);
        if (!slot) continue;
        const bool read = pan_varying_layout_find_slot(fl, slot->location) != NULL;
        pan_cast_and_pack(vs + i * pan_size(ATTRIBUTE), ATTRIBUTE, cfg) {
            cfg.offset_enable = false;
            if (slot->location == VARYING_SLOT_POS || slot->location == VARYING_SLOT_PSIZ) {
                cfg.buffer_index = slot->location == VARYING_SLOT_POS ? 1 : 2;
                cfg.format = mfmali_special_format(slot->location == VARYING_SLOT_PSIZ);
            } else {
                cfg.format = read ? mfmali_varying_format(slot->alu_type, slot->ncomps) : (MALI_CONSTANT << 12);
                cfg.offset = read ? slot->offset : 0;
            }
        }
    }
    for (unsigned i = 0; i < fl->count; ++i) {
        const struct pan_varying_slot *fslot = pan_varying_layout_slot_at(fl, i);
        if (!fslot) continue;
        if (fslot->location == VARYING_SLOT_POS) { /* read through LD_VAR_SPECIAL; the slot needs a valid entry */
            pan_cast_and_pack(fs + i * pan_size(ATTRIBUTE), ATTRIBUTE, cfg) {
                cfg.offset_enable = false;
                cfg.format = MALI_CONSTANT << 12;
            }
            continue;
        }
        const struct pan_varying_slot *vslot = pan_varying_layout_find_slot(vl, fslot->location);
        const unsigned type = nir_alu_type_get_base_type(fslot->alu_type) | nir_alu_type_get_type_size(vslot->alu_type);
        pan_cast_and_pack(fs + i * pan_size(ATTRIBUTE), ATTRIBUTE, cfg) {
            cfg.offset_enable = false;
            cfg.format = mfmali_varying_format(type, vslot->ncomps);
            cfg.offset = vslot->offset;
        }
    }
    return true;
}

static bool upload_program(struct emit *e, struct mfmali_program *p) {
    struct mfmali_stage *stages[2] = {&p->vs, &p->fs};
    for (unsigned i = 0; i < 2; ++i) {
        struct mfmali_stage *st = stages[i];
        if (st->code_va) continue;
        void *code = mfmali_region_alloc(mfmali_shader_region(), st->code_bytes, 128, &st->code_va);
        if (!code) {
            snprintf(e->err, e->err_size, "GPU: shader region full");
            return false;
        }
        memcpy(code, st->code, st->code_bytes);
        mfmali_cache_flush(code, st->code_bytes);
    }
    return true;
}

/* ---- draws ------------------------------------------------------------------- */

struct draw {
    const struct mfrp_pipeline *pl;
    struct mfmali_program *prog;
    const struct mfrp_draw_state *st;
    const struct mfrp_color_desc *color;
    uint8_t primitive;
    uint32_t count;        /* vertices (or indices) the tiler walks */
    uint32_t first, verts; /* the vertex job's range: ids first .. first + verts - 1 */
    int32_t base_vertex_offset;
    unsigned index_type;   /* MALI_INDEX_TYPE_* */
    uint64_t indices_va;
};

/* The index range of an indexed draw (restart indices skipped), its indices copied or mapped. */
static bool index_range(struct emit *e, const struct mfrp_draw *dr, struct draw *d) {
    const unsigned size = dr->index_type ? 4 : 2;
    const uint64_t bytes = (uint64_t)dr->vertex_count * size;
    const uint8_t *src;
    if (dr->index.bytes && dr->index.bytes_len) {
        const uint64_t off = (uint64_t)dr->vertex_start * size;
        if (off + bytes > dr->index.bytes_len) {
            snprintf(e->err, e->err_size, "GPU: index range outside the index data");
            return false;
        }
        src = (const uint8_t *)dr->index.bytes + off;
        void *copy = alloc(e, (uint32_t)bytes, 64, &d->indices_va);
        if (!copy) return false;
        memcpy(copy, src, bytes);
    } else {
        const uint64_t off = dr->index.offset + (uint64_t)dr->vertex_start * size;
        src = mfcpu_mem_host(dr->index.handle, off, bytes, NULL);
        d->indices_va = src ? object_va(e, dr->index.handle, off, bytes) : 0;
        if (!src || !d->indices_va || (d->indices_va & (size - 1u))) {
            if (src && d->indices_va) snprintf(e->err, e->err_size, "GPU: misaligned index buffer");
            else if (!src) snprintf(e->err, e->err_size, "GPU: index buffer (handle %u) is not mapped", dr->index.handle);
            return false;
        }
    }
    uint32_t lo = RESTART, hi = 0;
    for (uint32_t i = 0; i < dr->vertex_count; ++i) {
        uint32_t x;
        if (size == 4) {
            memcpy(&x, src + 4 * i, 4);
        } else {
            uint16_t h;
            memcpy(&h, src + 2 * i, 2);
            x = h == 0xffff ? RESTART : h;
        }
        if (x == RESTART) continue;
        lo = MIN2(lo, x);
        hi = MAX2(hi, x);
    }
    if (lo == RESTART) return true; /* nothing to draw */
    const int64_t first = (int64_t)lo + dr->base_vertex;
    if (first < 0 || hi - lo + 1u > kMaxVertices) {
        snprintf(e->err, e->err_size, "GPU: index range %u..%u with base vertex %d", lo, hi, dr->base_vertex);
        return false;
    }
    d->first = (uint32_t)first;
    d->verts = hi - lo + 1u;
    d->count = dr->vertex_count;
    d->index_type = size == 4 ? MALI_INDEX_TYPE_UINT32 : MALI_INDEX_TYPE_UINT16;
    d->base_vertex_offset = dr->base_vertex - (int32_t)d->first;
    return true;
}

static bool supported(struct emit *e, const struct mfcpu_recorded_draw *r, struct draw *d) {
    const struct mfrp_draw_state *st = &r->st;
    const struct mfrp_draw *dr = &r->dr;
    const struct mfrp_pipeline *pl = st->pipeline;
    memset(d, 0, sizeof(*d));
    d->pl = pl;
    d->st = st;
    d->prog = __atomic_load_n(&pl->mali, __ATOMIC_ACQUIRE); /* compiled in the background (mfcpu_pass.c) */
    d->color = &pl->d.color[0];
    d->primitive = dr->primitive;
    if (!d->prog) {
        snprintf(e->err, e->err_size, "%s", pl->mali_err[0] ? pl->mali_err : "GPU: pipeline has no Mali program");
        return false;
    }
    if ((dr->primitive != kPrimTriangles && dr->primitive != kPrimStrip) || dr->instance_count != 1 ||
        dr->base_instance || st->cull_mode || pl->d.color[0].pixel_format != e->pass->d.color[0].pixel_format) {
        snprintf(e->err, e->err_size, "GPU: %s: primitive %u, %u instances, cull mode %u or another target format",
                 pl->name, dr->primitive, dr->instance_count, st->cull_mode);
        return false;
    }
    for (unsigned i = 1; i < MFRP_MAX_RTS; ++i)
        if (pl->d.color[i].pixel_format) {
            snprintf(e->err, e->err_size, "GPU: %s writes colour attachment %u", pl->name, i);
            return false;
        }
    if (!dr->indexed) {
        d->first = dr->vertex_start;
        d->verts = d->count = dr->vertex_count;
        if (dr->vertex_count > kMaxVertices)
            snprintf(e->err, e->err_size, "GPU: draw of %u vertices", dr->vertex_count);
        return dr->vertex_count <= kMaxVertices;
    }
    return index_range(e, dr, d);
}

/* Bindings the preload brings itself instead of draw state. */
struct own_bindings {
    uint64_t attr, attr_bufs, fs_tex, fs_smp;
    const uint8_t *blend;
};

/* The draw's BLEND descriptor, with a blend shader where the format or equation needs one. */
static bool blend(struct emit *e, const struct mfmali_program *p, const struct mfrp_color_desc *c, void *desc,
                  bool *reads_dest) {
    struct mfrp_color_desc opaque;
    if (mfmali_knob('B')) { /* diagnostics: no blending */
        opaque = *c;
        opaque.blend = 0;
        c = &opaque;
    }
    struct pan_blend_equation eq;
    const int mode = mfmali_blend_mode(c, e->rt_format, &eq, e->err, e->err_size);
    if (mode < 0) return false;
    const unsigned out_type = p->fs.info.bifrost.blend[0].type;
    uint64_t pc = 0, ret = 0;
    if (mode == 1) {
        pc = mfmali_blend_shader(e->rt_format, &eq, out_type, e->err, e->err_size);
        if (!pc) return false;
        const unsigned offset = p->fs.info.bifrost.blend[0].return_offset;
        ret = offset ? p->fs.code_va + offset : 0;
    }
    return mfmali_pack_blend(desc, c, e->rt_format, out_type, pc, ret, reads_dest, e->err, e->err_size);
}

/* Vertex job + tiler job of one draw. */
static bool emit_draw(struct emit *e, const struct draw *d, uint64_t viewport_va, const float vp[6],
                      const struct own_bindings *own) {
    struct mfmali_program *p = d->prog;
    if (!d->count || !d->verts || !viewport_va) return true;
    if (!upload_program(e, p)) return false;
    const struct mfrp_stage_bindings none = {0};
    const struct mfrp_stage_bindings *vsb = own ? &none : &d->st->vs, *fsb = own ? &none : &d->st->fs;
    uint64_t vs_rsd, fs_rsd, vs_push, fs_push, vs_tex, vs_smp, fs_tex, fs_smp, attr, attr_bufs;
    uint64_t vs_vary, fs_vary, vary_bufs, pos;
    uint8_t *vrsd = alloc(e, pan_size(RENDERER_STATE), 64, &vs_rsd);
    uint8_t *frsd = alloc(e, pan_size(RENDERER_STATE) + pan_size(BLEND), 64, &fs_rsd);
    if (!vrsd || !frsd || !push_uniforms(e, &p->vs, vsb, vp, (int32_t)d->first, &vs_push) ||
        !push_uniforms(e, &p->fs, fsb, vp, (int32_t)d->first, &fs_push) || !textures(e, &p->vs, vsb, &vs_tex, &vs_smp) ||
        !varyings(e, p, d->verts, &vs_vary, &fs_vary, &vary_bufs, &pos))
        return false;
    bool reads_dest = false;
    if (own) {
        attr = own->attr;
        attr_bufs = own->attr_bufs;
        fs_tex = own->fs_tex;
        fs_smp = own->fs_smp;
        memcpy(frsd + pan_size(RENDERER_STATE), own->blend, pan_size(BLEND));
    } else if (!textures(e, &p->fs, fsb, &fs_tex, &fs_smp) || !attributes(e, d->pl, d->st, &attr, &attr_bufs) ||
               !blend(e, p, d->color, frsd + pan_size(RENDERER_STATE), &reads_dest)) {
        return false;
    }
    pan_cast_and_pack(vrsd, RENDERER_STATE, cfg) {
        pan_shader_prepare_rsd(&p->vs.info, p->vs.code_va, &cfg);
    }
    pan_cast_and_pack(frsd, RENDERER_STATE, cfg) {
        pan_shader_prepare_rsd(&p->fs.info, p->fs.code_va, &cfg);
        /* diagnostics: L late, W weak early (pan_earlyzs.c without depth/stencil) */
        const enum mali_pixel_kill zs = mfmali_knob('L')   ? MALI_PIXEL_KILL_FORCE_LATE
                                        : mfmali_knob('W') ? MALI_PIXEL_KILL_WEAK_EARLY
                                                           : MALI_PIXEL_KILL_FORCE_EARLY;
        cfg.properties.pixel_kill_operation = zs;
        cfg.properties.zs_update_operation = zs;
        /* a later fragment may not kill one that reads the tile buffer (blending or framebuffer fetch) */
        cfg.properties.allow_forward_pixel_to_kill =
            !reads_dest && !p->fs.info.fs.can_discard && !p->fs.air.fb_fetch_mask && !mfmali_knob('K');
        cfg.properties.allow_forward_pixel_to_be_killed = !mfmali_knob('K');
        cfg.multisample_misc.sample_mask = 0xffff;
        cfg.multisample_misc.depth_function = MALI_FUNC_ALWAYS;
        cfg.stencil_mask_misc.stencil_mask_front = 0xff;
        cfg.stencil_mask_misc.stencil_mask_back = 0xff;
        cfg.stencil_front.compare_function = MALI_FUNC_ALWAYS;
        cfg.stencil_back.compare_function = MALI_FUNC_ALWAYS;
    }
    uint64_t vjob_va, tjob_va;
    struct job *vj = add_job(e, MALI_JOB_TYPE_VERTEX, pan_size(COMPUTE_JOB), &vjob_va);
    struct job *tj = vj ? add_job(e, MALI_JOB_TYPE_TILER, pan_size(TILER_JOB), &tjob_va) : NULL;
    if (!tj) return false;
    tj->dep1 = vj->index;
    tj->dep2 = e->last_tiler;
    e->last_tiler = tj->index;

    struct mali_invocation_packed invocation;
    pan_pack_work_groups_compute(&invocation, 1, d->verts, 1, 1, 1, 1, false, false);
    memcpy(pan_section_ptr(vj->host, COMPUTE_JOB, INVOCATION), &invocation, sizeof(invocation));
    pan_section_pack(vj->host, COMPUTE_JOB, PARAMETERS, cfg) {
        cfg.job_task_split = 5;
    }
    pan_section_pack(vj->host, COMPUTE_JOB, DRAW, cfg) {
        cfg.offset_start = (int32_t)d->first;
        cfg.state = vs_rsd;
        cfg.attributes = attr;
        cfg.attribute_buffers = attr_bufs;
        cfg.varyings = vs_vary;
        cfg.varying_buffers = vary_bufs;
        cfg.push_uniforms = vs_push;
        cfg.textures = vs_tex;
        cfg.samplers = vs_smp;
        cfg.thread_storage = e->tls_va;
    }
    memcpy(pan_section_ptr(tj->host, TILER_JOB, INVOCATION), &invocation, sizeof(invocation));
    pan_section_pack(tj->host, TILER_JOB, PRIMITIVE, cfg) {
        cfg.draw_mode = d->primitive == kPrimStrip ? MALI_DRAW_MODE_TRIANGLE_STRIP : MALI_DRAW_MODE_TRIANGLES;
        cfg.first_provoking_vertex = true; /* Metal's provoking vertex is the first */
        cfg.index_type = d->index_type;
        cfg.index_count = d->count;
        cfg.job_task_split = 6;
        if (d->index_type) {
            cfg.indices = d->indices_va;
            cfg.base_vertex_offset = d->base_vertex_offset;
            cfg.primitive_restart = MALI_PRIMITIVE_RESTART_IMPLICIT;
        }
    }
    pan_section_pack(tj->host, TILER_JOB, PRIMITIVE_SIZE, cfg) {
        cfg.fixed_sized = 1.0f;
    }
    pan_section_pack(tj->host, TILER_JOB, TILER, cfg) {
        cfg.address = e->tiler_va;
    }
    pan_section_pack(tj->host, TILER_JOB, PADDING, cfg);
    pan_section_pack(tj->host, TILER_JOB, DRAW, cfg) {
        cfg.four_components_per_vertex = true;
        cfg.draw_descriptor_is_64b = true;
        cfg.offset_start = (int32_t)d->first;
        cfg.position = pos;
        cfg.state = fs_rsd;
        cfg.viewport = viewport_va;
        cfg.varyings = fs_vary;
        cfg.varying_buffers = vary_bufs;
        cfg.push_uniforms = fs_push;
        cfg.textures = fs_tex;
        cfg.samplers = fs_smp;
        cfg.thread_storage = e->tls_va;
    }
    return true;
}

/* Metal's viewport (origin, size, near, far) as the push uniforms' scale and offset (y down). */
static void viewport_words(const double v[6], float out[6]) {
    out[0] = (float)(v[2] / 2);
    out[1] = (float)(-v[3] / 2);
    out[2] = (float)(v[5] - v[4]);
    out[3] = (float)(v[0] + v[2] / 2);
    out[4] = (float)(v[1] + v[3] / 2);
    out[5] = (float)v[4];
}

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
 * a 1920x1080 pass 30 times a second, between two draws with a full-screen scissor). A clear, a pass whose
 * draws are all empty and the diagnostic knob F cover the target. */
static void pass_bounds(const struct mfrp_pass *pass, uint32_t b[4]) {
    const uint32_t w = pass->d.width, h = pass->d.height;
    uint32_t u[4] = {w, h, 0, 0};
    for (uint32_t i = 0; i < pass->rec_count && pass->d.color[0].load != 2 && !mfmali_knob('F'); ++i) {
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
    uint8_t *p = alloc(e, pan_size(VIEWPORT), 64, va);
    if (!p) return false;
    pan_cast_and_pack(p, VIEWPORT, cfg) {
        cfg.scissor_minimum_x = r[0];
        cfg.scissor_minimum_y = r[1];
        cfg.scissor_maximum_x = r[2] - 1;
        cfg.scissor_maximum_y = r[3] - 1;
    }
    return true;
}

/* The load action: the attachment as texture 0 under a triangle that covers the pass, scissored to the
 * pass's bounds. */
static bool emit_preload(struct emit *e, uint64_t rt_va, const uint32_t bounds[4]) {
    struct draw d = {.primitive = kPrimTriangles, .count = 3, .verts = 3};
    const unsigned type = util_format_is_pure_uint(e->rt_format)   ? nir_type_uint32
                          : util_format_is_pure_sint(e->rt_format) ? nir_type_int32
                                                                   : nir_type_float32;
    d.prog = mfmali_preload_program(type, e->err, e->err_size);
    if (!d.prog) return false;
    const struct mfrp_attachment *a = &e->pass->d.color[0];
    const struct mfcs_texture t = {.width = e->pass->d.width, .height = e->pass->d.height, .pitch = a->pitch,
                                   .pixel_format = a->pixel_format, .levels = 1};
    struct own_bindings own;
    uint64_t surf_va, vbuf_va, viewport_va;
    uint8_t *tex = alloc(e, MFMALI_TEXTURE_BYTES, 64, &own.fs_tex);
    uint8_t *surf = alloc(e, MFMALI_SURFACE_BYTES, 64, &surf_va);
    uint8_t *smp = alloc(e, MFMALI_SAMPLER_BYTES, 64, &own.fs_smp);
    float *vbuf = alloc(e, 3 * 16, 64, &vbuf_va);
    uint8_t *attr = alloc(e, pan_size(ATTRIBUTE), 64, &own.attr);
    uint8_t *attr_bufs = alloc(e, 2 * pan_size(ATTRIBUTE_BUFFER), 64, &own.attr_bufs);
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
    uint8_t blend_desc[MFMALI_BLEND_BYTES];
    bool reads_dest;
    const struct mfrp_color_desc replace = {.pixel_format = a->pixel_format, .write_mask = 0xf};
    if (!mfmali_pack_blend(blend_desc, &replace, e->rt_format, d.prog->fs.info.bifrost.blend[0].type, 0, 0, &reads_dest,
                           e->err, e->err_size))
        return false;
    own.blend = blend_desc;
    const double full[6] = {0, 0, e->pass->d.width, e->pass->d.height, 0, 1};
    float vp[6];
    viewport_words(full, vp);
    return emit_draw(e, &d, viewport_va, vp, &own);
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

static bool target_supported(struct emit *e) {
    const struct mfrp_pass *pass = e->pass;
    const struct mfrp_attachment *a = &pass->d.color[0];
    e->rt_format = (enum pipe_format)mfmali_pixel_format(a->pixel_format);
    /* blendable formats, and the others raw in the tile buffer (mfmali_frag.c; WindowServer composites in
     * RGBA16Float, which v7 does not blend in fixed function) */
    if (!pass->color[0].p || !e->rt_format || pass->color[1].p || pass->color[2].p || pass->color[3].p ||
        pass->depth.p || pass->stencil.p || pass->d.samples > 1 || pass->d.layers > 1 || (a->pitch & 63u) ||
        !pass->d.width || !pass->d.height || pass->d.width > 4096 || pass->d.height > 4096) {
        snprintf(e->err, e->err_size, "GPU: pass %ux%u format %u pitch %u, %u samples, depth %d, more targets",
                 pass->d.width, pass->d.height, a->pixel_format, a->pitch, pass->d.samples, pass->depth.p != NULL);
        return false;
    }
    return true;
}

/* Everything but the fragment job; false + e->err when the pass cannot be drawn on the GPU. */
static bool emit_pass(struct emit *e, struct mfmali_pass *fp, uint64_t *rt_va) {
    struct mfrp_pass *pass = e->pass;
    const struct mfrp_attachment *a = &pass->d.color[0];
    if (!target_supported(e)) return false;
    *rt_va = mfmali_object_va(a->handle, a->offset, (uint64_t)a->pitch * pass->d.height, e->serial, e->err,
                              e->err_size);
    if (!*rt_va) return false;
    uint32_t bounds[4];
    pass_bounds(pass, bounds);
    /* no dirty CPU line of the rows the GPU loads and writes may be written back over its tiles */
    flush_once(e, a->handle, a->offset + (uint64_t)bounds[1] * a->pitch, (uint64_t)(bounds[3] - bounds[1]) * a->pitch);
    if (*rt_va & 63u) {
        snprintf(e->err, e->err_size, "GPU: colour attachment at 0x%llx is not 64-byte aligned",
                 (unsigned long long)*rt_va);
        return false;
    }
    uint64_t heap_desc_va, samples_va, fbd_va;
    uint32_t heap_bytes = 0;
    const uint64_t heap_va = mfmali_heap_va(&heap_bytes);
    uint8_t *tls = alloc(e, pan_size(LOCAL_STORAGE), 64, &e->tls_va);
    uint8_t *heap_desc = alloc(e, pan_size(TILER_HEAP), 64, &heap_desc_va);
    uint8_t *tiler = alloc(e, pan_size(TILER_CONTEXT), 64, &e->tiler_va);
    uint8_t *samples = alloc(e, MFMALI_SAMPLE_TABLE_BYTES, 64, &samples_va);
    uint8_t *fbd = alloc(e, MFMALI_FBD_BYTES, 64, &fbd_va);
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
                               .rt = {.base_va = *rt_va, .row_stride = a->pitch, .width = pass->d.width,
                                      .height = pass->d.height, .pipe_format = e->rt_format}};
    if (a->load == 2) {
        fp->rt.clear_enable = 1;
        mfmali_clear_words(e->rt_format, a->clear, fp->rt.clear);
    } else if (!mfmali_knob('P') && !emit_preload(e, *rt_va, bounds)) { /* load, and don't care as the CPU keeps them */
        return false;
    }
    for (uint32_t i = 0; i < pass->rec_count; ++i) {
        const struct mfcpu_recorded_draw *r = &pass->rec[i];
        struct draw d;
        uint64_t viewport_va = 0;
        float vp[6];
        uint32_t scissor[4];
        viewport_words(r->st.viewport, vp);
        scissor_rect(pass, &r->st, scissor);
        if (!supported(e, r, &d) || !viewport_desc(e, scissor, &viewport_va) || !emit_draw(e, &d, viewport_va, vp, NULL))
            return false;
    }
    if (!e->njobs) fp->tiler_va = 0; /* a clear without draws (mfmali_frag.h) */
    return true;
}

/* What a failed pass drew: its target, load action and up to three draws' pipelines and first textures. */
static void describe(const struct mfrp_pass *pass, char *out, size_t size) {
    const struct mfrp_attachment *a = &pass->d.color[0];
    int n = snprintf(out, size, "; pass %ux%u format %u pitch %u load %u, %u draws", pass->d.width, pass->d.height,
                     a->pixel_format, a->pitch, a->load, pass->rec_count);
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
    if (!pass->rec_count && pass->d.color[0].load != 2) return 1; /* loads, draws nothing: nothing to do */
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
    uint64_t rt_va = 0, frag_va = 0;
    uint8_t *frag = NULL;
    bool ok = emit_pass(e, &fp, &rt_va);
    if (ok) frag = alloc(e, MFMALI_FRAGMENT_JOB_BYTES, 64, &frag_va);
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
        const uint64_t pitch = pass->d.color[0].pitch, first = (uint64_t)fp.min_y * pitch;
        const uint64_t written = ((uint64_t)fp.max_y + 1u) * pitch - first;
        mfmali_cache_flush(mfcpu_mem_host(pass->d.color[0].handle, pass->d.color[0].offset + first, written, NULL),
                           written);
    }
    mfmali_unlock();
    free(e);
    return result;
}
