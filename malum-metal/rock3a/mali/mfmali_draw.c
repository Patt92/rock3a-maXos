/* mfmali_draw.c - one draw of a pass on the Mali-G52 (mfmali_draw.h, mfmali_emit.h): its vertex and tiler job
 * with their descriptors, as gallium/drivers/panfrost's jm path emits them (pan_jm.c, pan_cmdstream.c:
 * varyings, attributes, index ranges). The pass around the draws is mfmali_pass.c. Compiled with PAN_ARCH 7. */
#define PAN_ARCH 7
#include "genxml/gen_macros.h"

#include "lib/pan_blend.h"
#include "lib/pan_earlyzs.h"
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

void *mfmali_emit_alloc(struct emit *e, uint32_t bytes, uint32_t align, uint64_t *va) {
    void *p = mfmali_region_alloc(e->r, bytes, align, va);
    if (!p) snprintf(e->err, e->err_size, "GPU: pass descriptors exceed %u bytes", e->r->bytes);
    else memset(p, 0, bytes);
    return p;
}

/* The CPU cache lines of [offset, offset + bytes) of a plug-in object are written back (and dropped), once per
 * pass, before the GPU reads the range. */
void mfmali_emit_flush(struct emit *e, uint32_t object, uint64_t offset, uint64_t bytes) {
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
    if (va) mfmali_emit_flush(e, object, offset, bytes);
    return va;
}

/* A buffer binding: setBytes data copied into the pass region, else the object. */
static uint64_t buffer_va(struct emit *e, const struct mfcs_buffer *b, uint64_t *bytes) {
    if (b->bytes && b->bytes_len) {
        uint64_t va = 0;
        void *p = mfmali_emit_alloc(e, b->bytes_len, 64, &va);
        if (p) memcpy(p, b->bytes, b->bytes_len);
        *bytes = b->bytes_len;
        return p ? va : 0;
    }
    uint64_t avail = 0;
    if (!b->handle) {
        /* an unbound slot reads zeroes, as on the CPU path: one zeroed page per pass */
        if (!e->zero_page_va && !mfmali_emit_alloc(e, 4096, 64, &e->zero_page_va)) return 0;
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
    j->host = mfmali_emit_alloc(e, bytes, 64, &j->va);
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
                          const float viewport[6], int32_t vertex_offset, uint32_t instance, uint64_t *va) {
    const unsigned words = MAX2(st->info.fau.count, MFMALI_PUSH_RESERVED_WORDS);
    uint32_t *w = mfmali_emit_alloc(e, words * 4u, 16, va);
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
    memcpy((uint8_t *)w + MFMALI_PUSH_INSTANCE, &instance, 4);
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
        uint8_t *surface = mfmali_emit_alloc(e, MFMALI_SURFACE_BYTES, 64, &e->null_surfaces_va);
        if (!surface || !mfmali_emit_alloc(e, 64, 64, &texel_va)) return false;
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
    uint8_t *tex = ntex ? mfmali_emit_alloc(e, ntex * MFMALI_TEXTURE_BYTES, 64, tex_va) : NULL;
    uint8_t *smp = nsmp ? mfmali_emit_alloc(e, nsmp * MFMALI_SAMPLER_BYTES, 64, smp_va) : NULL;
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
        if (!t->handle) { /* a slot the function reads with nothing bound reads zeroes, as on the CPU */
            if (!null_texture(e, tex + i * MFMALI_TEXTURE_BYTES)) return false;
            continue;
        }
        if (mfmali_knob('N') && t->levels > 1) { /* diagnostics: level 0 only */
            one_level = *t;
            one_level.levels = 1;
            t = &one_level;
        }
        const unsigned levels = t->levels > 1 ? MIN2(t->levels, MFCS_MAX_LEVELS) : 1;
        uint64_t level_va[MFCS_MAX_LEVELS], surfaces_va = 0;
        uint8_t *surfaces = mfmali_emit_alloc(e, levels * MFMALI_SURFACE_BYTES, 64, &surfaces_va);
        if (!surfaces) return false;
        for (unsigned l = 0; l < levels; ++l) {
            const uint64_t off = l ? t->level_offset[l] : t->offset;
            const uint32_t slices = t->kind == MFCS_TEX_3D ? MAX2((t->layers ? t->layers : 1) >> l, 1u) : 1u;
            const uint64_t bytes = (uint64_t)(l ? t->level_pitch[l] : t->pitch) * MAX2(t->height >> l, 1u) * slices;
            level_va[l] = object_va(e, t->handle, off, bytes);
            if (!level_va[l]) return false;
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
 * they read (64-byte aligned base, the rest in the attribute offset, as pan_emit_vertex_data). A constant
 * or per-instance binding is one element for every vertex of the instance drawn: its address, stride 0
 * (as panfrost_emit_vertex_data for a single instance). */
static bool attributes(struct emit *e, const struct mfrp_pipeline *pl, const struct mfrp_draw_state *ds,
                       uint32_t instance, uint64_t *attr_va, uint64_t *buf_va) {
    const struct mfrp_pipeline_desc *d = &pl->d;
    const uint32_t read = pl->mali->vs.air.vertex_input_mask;
    uint8_t *attrs = mfmali_emit_alloc(e, MFRP_MAX_ATTRS * pan_size(ATTRIBUTE), 64, attr_va);
    uint8_t *bufs = mfmali_emit_alloc(e, (MFRP_MAX_ATTRS + 1) * pan_size(ATTRIBUTE_BUFFER), 64, buf_va);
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
        if (!format || !l || l->step_function > 2) {
            snprintf(e->err, e->err_size, "GPU: attribute %u: vertex format %u / step function %u", i, a->format,
                     l ? l->step_function : 0);
            return false;
        }
        const struct mfcs_buffer *b = &ds->vs.buffers[a->buffer];
        uint32_t stride = l->stride == MFRP_STRIDE_DYNAMIC ? b->attr_stride : l->stride;
        uint64_t bytes = 0;
        uint64_t va = buffer_va(e, b, &bytes);
        if (!va) return false;
        if (l->step_function != 1) {
            const uint64_t skip = l->step_function == 2 ? (uint64_t)(instance / MAX2(l->step_rate, 1u)) * stride : 0;
            if (skip >= bytes) {
                snprintf(e->err, e->err_size, "GPU: attribute %u: instance %u lies outside its buffer", i, instance);
                return false;
            }
            va += skip;
            bytes -= skip;
            stride = 0;
        }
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
    if ((stride && !mfmali_emit_alloc(e, stride * count, 64, &gen_va)) || !mfmali_emit_alloc(e, 16u * count, 64, pos_va) ||
        (psiz && !mfmali_emit_alloc(e, 2u * count, 64, &psiz_va)))
        return false;
    uint8_t *bufs = mfmali_emit_alloc(e, 4 * pan_size(ATTRIBUTE_BUFFER), 64, bufs_va);
    uint8_t *vs = mfmali_emit_alloc(e, MAX2(vl->count, 1u) * pan_size(ATTRIBUTE), 64, vs_va);
    uint8_t *fs = mfmali_emit_alloc(e, MAX2(fl->count, 1u) * pan_size(ATTRIBUTE), 64, fs_va);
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
        void *copy = mfmali_emit_alloc(e, (uint32_t)bytes, 64, &d->indices_va);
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

bool mfmali_draw_supported(struct emit *e, const struct mfcpu_recorded_draw *r, struct draw *d) {
    const struct mfrp_draw_state *st = &r->st;
    const struct mfrp_draw *dr = &r->dr;
    const struct mfrp_pipeline *pl = st->pipeline;
    memset(d, 0, sizeof(*d));
    d->pl = pl;
    d->st = st;
    d->prog = __atomic_load_n(&pl->mali, __ATOMIC_ACQUIRE); /* compiled in the background (mfcpu_pass.c) */
    d->primitive = dr->primitive;
    if (!d->prog) {
        snprintf(e->err, e->err_size, "%s", pl->mali_err[0] ? pl->mali_err : "GPU: pipeline has no Mali program");
        return false;
    }
    if ((dr->primitive != kPrimTriangles && dr->primitive != kPrimStrip) ||
        dr->instance_count > kMaxInstances || dr->base_instance || st->cull_mode) {
        snprintf(e->err, e->err_size, "GPU: %s: primitive %u, %u instances from %u or cull mode %u", pl->name,
                 dr->primitive, dr->instance_count, dr->base_instance, st->cull_mode);
        return false;
    }
    d->instances = dr->instance_count;
    /* an attachment the pipeline names is the pass's, in its format; one it leaves out is not written */
    for (unsigned i = 0; i < MFRP_MAX_RTS; ++i) {
        const uint32_t format = pl->d.color[i].pixel_format;
        if (format && (i >= e->targets || format != e->pass->d.color[i].pixel_format)) {
            snprintf(e->err, e->err_size, "GPU: %s writes colour attachment %u as format %u, the pass has format %u",
                     pl->name, i, format, e->pass->d.color[i].pixel_format);
            return false;
        }
    }
    if (st->stencil_enabled && e->stencil) {
        const struct mfrp_stencil_face *f = &st->stencil_front, *b = &st->stencil_back;
        /* one state for both faces: which face is the front one is not passed to the tiler yet */
        if (memcmp(f, b, sizeof(*f)) || st->stencil_ref_front != st->stencil_ref_back || f->compare > 7 ||
            f->fail > 7 || f->depth_fail > 7 || f->pass > 7) {
            snprintf(e->err, e->err_size,
                     "GPU: %s: stencil front %u/%u %u %u ref %u, back %u/%u %u %u ref %u (two-sided or unknown)", pl->name,
                     f->compare, f->fail, f->depth_fail, f->pass, st->stencil_ref_front, b->compare, b->fail,
                     b->depth_fail, b->pass, st->stencil_ref_back);
            return false;
        }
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

/* The draw's BLEND descriptors, one per possible colour attachment, with a blend shader where the format or
 * equation needs one. An attachment the draw leaves alone (not the pipeline's, write mask 0, or no fragment
 * output for it) is off, as panfrost_emit_blend. *written: the attachments the draw writes. */
static bool blend(struct emit *e, const struct draw *d, uint8_t *descs, bool *reads_dest, uint32_t *written) {
    const struct mfmali_program *p = d->prog;
    for (unsigned k = 0; k < MFMALI_MAX_TARGETS; ++k, descs += pan_size(BLEND)) {
        struct mfrp_color_desc c = d->pl->d.color[k];
        const unsigned out_type = p->fs.info.bifrost.blend[k].type;
        if (k >= e->targets || !c.pixel_format || !c.write_mask || out_type == nir_type_invalid) {
            mfmali_pack_blend_off(descs);
            continue;
        }
        if (mfmali_knob('B')) c.blend = 0; /* diagnostics: no blending */
        struct pan_blend_equation eq;
        const int mode = mfmali_blend_mode(&c, e->rt_format[k], &eq, e->err, e->err_size);
        if (mode < 0) return false;
        uint64_t pc = 0, ret = 0;
        if (mode == 1) {
            pc = mfmali_blend_shader(k, e->rt_format[k], &eq, out_type, e->err, e->err_size);
            if (!pc) return false;
            const unsigned offset = p->fs.info.bifrost.blend[k].return_offset;
            ret = offset ? p->fs.code_va + offset : 0;
        }
        bool reads = false;
        if (!mfmali_pack_blend(descs, &c, k, e->rt_format[k], out_type, pc, ret, &reads, e->err, e->err_size))
            return false;
        *reads_dest |= reads;
        *written |= 1u << k;
    }
    return true;
}

/* Metal's stencil operation as the hardware's (pan_pipe_to_stencil_op). */
static enum mali_stencil_op stencil_op(uint8_t mtl) {
    static const enum mali_stencil_op map[8] = {MALI_STENCIL_OP_KEEP,     MALI_STENCIL_OP_ZERO,
                                                MALI_STENCIL_OP_REPLACE,  MALI_STENCIL_OP_INCR_SAT,
                                                MALI_STENCIL_OP_DECR_SAT, MALI_STENCIL_OP_INVERT,
                                                MALI_STENCIL_OP_INCR_WRAP, MALI_STENCIL_OP_DECR_WRAP};
    return map[mtl & 7u];
}

/* Vertex job + tiler job of one draw. */
bool mfmali_draw_emit(struct emit *e, const struct draw *d, uint64_t viewport_va, const float vp[6],
                      const struct own_bindings *own) {
    struct mfmali_program *p = d->prog;
    if (!d->count || !d->verts || !viewport_va) return true;
    if (!upload_program(e, p)) return false;
    const struct mfrp_stage_bindings none = {0};
    const struct mfrp_stage_bindings *vsb = own ? &none : &d->st->vs, *fsb = own ? &none : &d->st->fs;
    uint64_t vs_rsd, fs_rsd, vs_push, fs_push, vs_tex, vs_smp, fs_tex, fs_smp, attr, attr_bufs;
    uint64_t vs_vary, fs_vary, vary_bufs, pos;
    uint8_t *vrsd = mfmali_emit_alloc(e, pan_size(RENDERER_STATE), 64, &vs_rsd);
    uint8_t *frsd = mfmali_emit_alloc(e, pan_size(RENDERER_STATE) + MFMALI_MAX_TARGETS * pan_size(BLEND), 64, &fs_rsd);
    if (!vrsd || !frsd || !push_uniforms(e, &p->vs, vsb, vp, (int32_t)d->first, d->instance, &vs_push) ||
        !push_uniforms(e, &p->fs, fsb, vp, (int32_t)d->first, d->instance, &fs_push) ||
        !textures(e, &p->vs, vsb, &vs_tex, &vs_smp) ||
        !varyings(e, p, d->verts, &vs_vary, &fs_vary, &vary_bufs, &pos))
        return false;
    bool reads_dest = false;
    uint32_t written = 0;
    if (own) {
        attr = own->attr;
        attr_bufs = own->attr_bufs;
        fs_tex = own->fs_tex;
        fs_smp = own->fs_smp;
        written = own->written;
        memcpy(frsd + pan_size(RENDERER_STATE), own->blend, MFMALI_MAX_TARGETS * pan_size(BLEND));
    } else if (!textures(e, &p->fs, fsb, &fs_tex, &fs_smp) || !attributes(e, d->pl, d->st, d->instance, &attr, &attr_bufs) ||
               !blend(e, d, frsd + pan_size(RENDERER_STATE), &reads_dest, &written)) {
        return false;
    }
    /* a fragment that leaves one of the pass's attachments alone may not kill the one below it, which may
     * have written that attachment (pan_allow_forward_pixel_to_kill) */
    const uint32_t all = (1u << e->targets) - 1u;
    const bool writes_all = (written & all) == all;
    const struct mfrp_stencil_face *face = !own && e->stencil && d->st->stencil_enabled ? &d->st->stencil_front : NULL;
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
        cfg.properties.allow_forward_pixel_to_kill = !reads_dest && writes_all && !p->fs.info.fs.can_discard &&
                                                     !p->fs.air.fb_fetch_mask && !mfmali_knob('K');
        cfg.properties.allow_forward_pixel_to_be_killed = !mfmali_knob('K');
        cfg.multisample_misc.sample_mask = 0xffff;
        cfg.multisample_misc.depth_function = MALI_FUNC_ALWAYS;
        cfg.stencil_mask_misc.stencil_mask_front = 0xff;
        cfg.stencil_mask_misc.stencil_mask_back = 0xff;
        cfg.stencil_front.compare_function = MALI_FUNC_ALWAYS;
        cfg.stencil_back.compare_function = MALI_FUNC_ALWAYS;
        if (face) {
            /* when the stencil is tested and updated: before the fragment function unless it can discard
             * (pan_earlyzs.c, as panfrost_prepare_fs_state) */
            const bool writes = face->write_mask && (face->fail || face->depth_fail || face->pass);
            const struct pan_earlyzs_state when =
                pan_earlyzs_get(pan_earlyzs_analyze(&p->fs.info, PAN_ARCH), writes, false, face->compare == 7,
                                PAN_EARLYZS_ZS_TILEBUF_NOT_READ);
            cfg.properties.pixel_kill_operation = (enum mali_pixel_kill)when.kill;
            cfg.properties.zs_update_operation = (enum mali_pixel_kill)when.update;
            cfg.stencil_mask_misc.stencil_enable = true;
            cfg.stencil_mask_misc.stencil_mask_front = face->write_mask;
            cfg.stencil_mask_misc.stencil_mask_back = face->write_mask;
            cfg.stencil_front.compare_function = (enum mali_func)face->compare; /* Metal's values are the hardware's */
            cfg.stencil_front.stencil_fail = stencil_op(face->fail);
            cfg.stencil_front.depth_fail = stencil_op(face->depth_fail);
            cfg.stencil_front.depth_pass = stencil_op(face->pass);
            cfg.stencil_front.mask = face->read_mask;
            cfg.stencil_front.reference_value = d->st->stencil_ref_front & 0xffu;
            cfg.stencil_back = cfg.stencil_front;
        }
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
void mfmali_viewport_words(const double v[6], float out[6]) {
    out[0] = (float)(v[2] / 2);
    out[1] = (float)(-v[3] / 2);
    out[2] = (float)(v[5] - v[4]);
    out[3] = (float)(v[0] + v[2] / 2);
    out[4] = (float)(v[1] + v[3] / 2);
    out[5] = (float)v[4];
}
