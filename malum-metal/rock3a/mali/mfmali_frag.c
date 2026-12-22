/* mfmali_frag.c - see mfmali_frag.h. Compiled with PAN_ARCH 7. */
#define PAN_ARCH 7
#include "genxml/gen_macros.h"

#include "lib/pan_format.h"
#include "lib/pan_samples.h"
#include "lib/pan_util.h"
#include "mfmali_frag.h"
#include "util/format/u_format.h"

#include <stdio.h>
#include <string.h>

_Static_assert(pan_size(FRAMEBUFFER) + pan_size(ZS_CRC_EXTENSION) + MFMALI_MAX_TARGETS * pan_size(RENDER_TARGET) ==
                   MFMALI_FBD_BYTES, "fbd size");
_Static_assert(pan_size(FRAMEBUFFER) + 32u == MFMALI_FBD_RT_BASE_FIELD, "render target base field");
_Static_assert(pan_size(FRAGMENT_JOB) <= MFMALI_FRAGMENT_JOB_BYTES, "fragment job size");

enum { kTibBytes = 8192 / 2, kMaxTile = 16 * 16 };

void mfmali_emit_sample_table(void *table) {
    pan_upload_sample_positions(table);
}

/* One colour target's place in the tile buffer (pan_emit_rt, get_rt_formats). */
struct target_layout {
    const struct mfmali_target *t;
    const struct pan_blendable_format *blendable; /* NULL: kept raw */
    unsigned raw_log;                             /* raw: log2 of its bytes per pixel */
    unsigned tib_bytes;                           /* per pixel */
};

static int lay_out(const struct mfmali_target *t, const struct mfmali_target *first, struct target_layout *l, char *err,
                   unsigned err_size) {
    const enum pipe_format format = (enum pipe_format)t->pipe_format;
    const struct util_format_description *desc = util_format_description(format);
    const struct pan_blendable_format *bfmt = GENX(pan_blendable_format_from_pipe_format)(format);
    /* Formats the tile buffer cannot blend (RGBA16F on v7) are kept raw (pan_desc.c get_rt_formats); their
     * draws convert in the blend descriptor or in a blend shader (mfmali_blend.c). */
    const bool raw = desc && !(bfmt && bfmt->internal);
    if (!desc || (raw && (desc->block.bits < 8 || desc->block.bits > 128 || !util_is_power_of_two_nonzero(desc->block.bits))) ||
        !t->width || !t->height || t->width > 4096 || t->height > 4096 || t->width != first->width ||
        t->height != first->height) {
        snprintf(err, err_size, "GPU: render target %ux%u format %u not supported", t->width, t->height, t->pipe_format);
        return 0;
    }
    l->t = t;
    l->blendable = raw ? NULL : bfmt;
    l->raw_log = raw ? util_logbase2(desc->block.bits) - 3 : 0;
    l->tib_bytes = pan_format_tib_size(format, !raw);
    return 1;
}

int mfmali_emit_pass(void *fbd, void *job, const struct mfmali_pass *p, char *err, unsigned err_size) {
    if (pan_sample_positions_buffer_size() > MFMALI_SAMPLE_TABLE_BYTES) {
        snprintf(err, err_size, "GPU: sample table %u bytes", pan_sample_positions_buffer_size());
        return 0;
    }
    if (p->more_count > MFMALI_MAX_TARGETS - 1u) {
        snprintf(err, err_size, "GPU: %u colour targets", 1u + p->more_count);
        return 0;
    }
    const struct mfmali_target *rt = &p->rt;
    const unsigned count = 1u + p->more_count;
    struct target_layout targets[MFMALI_MAX_TARGETS];
    unsigned bytes_per_pixel = 0;
    for (unsigned i = 0; i < count; ++i) {
        if (!lay_out(i ? &p->more[i - 1] : rt, rt, &targets[i], err, err_size)) return 0;
        bytes_per_pixel += targets[i].tib_bytes;
    }
    /* pan_emit_fbd / the fragment job of a partial update (pan_fb_info.draw_extent): pixels in the
     * framebuffer parameters, 16-pixel tiles in the job payload */
    const unsigned mask = (1u << MALI_TILE_SHIFT) - 1u;
    if (p->bounded && (p->min_x > p->max_x || p->min_y > p->max_y || p->max_x >= rt->width || p->max_y >= rt->height ||
                       (p->min_x & mask) || (p->min_y & mask) ||
                       ((p->max_x & mask) != mask && p->max_x != rt->width - 1) ||
                       ((p->max_y & mask) != mask && p->max_y != rt->height - 1))) {
        snprintf(err, err_size, "GPU: pass bounds %u,%u..%u,%u are not tiles of %ux%u", p->min_x, p->min_y, p->max_x,
                 p->max_y, rt->width, rt->height);
        return 0;
    }
    const unsigned min_x = p->bounded ? p->min_x : 0, min_y = p->bounded ? p->min_y : 0;
    const unsigned max_x = p->bounded ? p->max_x : rt->width - 1, max_y = p->bounded ? p->max_y : rt->height - 1;
    /* pan_select_tile_size: the budget over the pixel size of all targets together, at most 16x16 on v7,
     * and twice the budget (no pipelining) rather than tiles under 4x4. */
    unsigned tile = kTibBytes >> util_logbase2_ceil(bytes_per_pixel);
    if (tile < 4 * 4) tile *= 2;
    if (tile > kMaxTile) tile = kMaxTile;
    const unsigned cbuf = ALIGN_POT(bytes_per_pixel * tile, 1024);
    if (tile < 4 * 4 || cbuf > 2 * kTibBytes) {
        snprintf(err, err_size, "GPU: %u bytes per pixel in %u colour targets exceed the tile buffer", bytes_per_pixel,
                 count);
        return 0;
    }

    pan_section_pack(fbd, FRAMEBUFFER, PARAMETERS, cfg) {
        cfg.sample_locations = p->sample_table_va + pan_sample_positions_offset(MALI_SAMPLE_PATTERN_SINGLE_SAMPLED);
        cfg.tiler = p->tiler_va;
        cfg.width = rt->width;
        cfg.height = rt->height;
        cfg.bound_min_x = min_x;
        cfg.bound_min_y = min_y;
        cfg.bound_max_x = max_x;
        cfg.bound_max_y = max_y;
        cfg.effective_tile_size = tile;
        cfg.tie_break_rule = MALI_TIE_BREAK_RULE_MINUS_180_IN_0_OUT;
        cfg.render_target_count = count;
        cfg.z_internal_format = MALI_Z_INTERNAL_FORMAT_D24;
        cfg.color_buffer_allocation = cbuf;
        cfg.sample_count = 1;
        cfg.sample_pattern = MALI_SAMPLE_PATTERN_SINGLE_SAMPLED;
        /* a stencil attachment that is never stored: described to the hardware, cleared in the tile buffer,
         * not written back (pan_emit_fbd with zs.discard.s) */
        cfg.s_clear = p->stencil.present ? p->stencil.clear : 0;
        cfg.has_zs_crc_extension = p->stencil.present;
    }
    pan_section_pack(fbd, FRAMEBUFFER, PADDING, padding);
    uint8_t *next = (uint8_t *)fbd + pan_size(FRAMEBUFFER);
    if (p->stencil.present) {
        pan_cast_and_pack(next, ZS_CRC_EXTENSION, cfg) {
            cfg.s.write_format = MALI_S_FORMAT_S8;
            cfg.s.block_format = MALI_BLOCK_FORMAT_LINEAR;
            cfg.s.base = p->stencil.base_va;
            cfg.s.row_stride = p->stencil.row_stride;
        }
        next += pan_size(ZS_CRC_EXTENSION);
    }

    /* pan_emit_rts: each target after the one before it in the tile buffer */
    unsigned cbuf_offset = 0;
    for (unsigned i = 0; i < count; ++i, next += pan_size(RENDER_TARGET)) {
        const struct target_layout *l = &targets[i];
        const enum pipe_format format = (enum pipe_format)l->t->pipe_format;
        /* pan_emit_rt + pan_emit_linear_color_attachment, with get_rt_formats' swizzle inversion. */
        unsigned char swizzle[4] = {PIPE_SWIZZLE_X, PIPE_SWIZZLE_Y, PIPE_SWIZZLE_Z, PIPE_SWIZZLE_W};
        if (l->blendable) pan_invert_swizzle(util_format_description(format)->swizzle, swizzle);
        static const enum mali_color_format raw_writeback[5] = {MALI_COLOR_FORMAT_RAW8, MALI_COLOR_FORMAT_RAW16,
                                                                MALI_COLOR_FORMAT_RAW32, MALI_COLOR_FORMAT_RAW64,
                                                                MALI_COLOR_FORMAT_RAW128};
        pan_cast_and_pack(next, RGB_RENDER_TARGET, cfg) {
            cfg.internal_buffer_offset = cbuf_offset;
            cfg.internal_format = l->blendable ? l->blendable->internal : MALI_COLOR_BUFFER_INTERNAL_FORMAT_RAW8 + l->raw_log;
            cfg.write_enable = true;
            cfg.writeback_format = l->blendable ? l->blendable->writeback : raw_writeback[l->raw_log];
            cfg.writeback_block_format = MALI_BLOCK_FORMAT_LINEAR;
            cfg.swizzle = pan_translate_swizzle_4(swizzle);
            cfg.srgb = util_format_is_srgb(format);
            cfg.dithering_enable = l->blendable != NULL;
            /* Tiles without primitives are "clean"; a cleared target must still be written (pan_get_clean_tile_info). */
            cfg.clean_tile_write_enable = l->t->clear_enable != 0;
            cfg.writeback_buffer.base = l->t->base_va;
            cfg.writeback_buffer.row_stride = l->t->row_stride;
            if (l->t->clear_enable) {
                cfg.clear.color_0 = l->t->clear[0];
                cfg.clear.color_1 = l->t->clear[1];
                cfg.clear.color_2 = l->t->clear[2];
                cfg.clear.color_3 = l->t->clear[3];
            }
        }
        cbuf_offset += l->tib_bytes * tile;
    }

    struct mali_framebuffer_pointer_packed tag;
    pan_pack(&tag, FRAMEBUFFER_POINTER, cfg) {
        cfg.zs_crc_extension_present = p->stencil.present;
        cfg.render_target_count = count;
    }
    pan_section_pack(job, FRAGMENT_JOB, PAYLOAD, payload) {
        payload.bound_min_x = min_x >> MALI_TILE_SHIFT;
        payload.bound_min_y = min_y >> MALI_TILE_SHIFT;
        payload.bound_max_x = max_x >> MALI_TILE_SHIFT;
        payload.bound_max_y = max_y >> MALI_TILE_SHIFT;
        payload.framebuffer = p->fbd_va | tag.opaque[0];
    }
    pan_section_pack(job, FRAGMENT_JOB, HEADER, header) {
        header.type = MALI_JOB_TYPE_FRAGMENT;
        header.index = p->job_index;
        header.invalidate_cache = p->invalidate_cache; /* diagnostics (knob I) */
    }
    return 1;
}
