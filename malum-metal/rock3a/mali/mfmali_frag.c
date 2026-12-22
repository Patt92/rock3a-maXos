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

_Static_assert(pan_size(FRAMEBUFFER) + pan_size(RENDER_TARGET) <= MFMALI_FBD_BYTES, "fbd size");
_Static_assert(pan_size(FRAMEBUFFER) + 32u == MFMALI_FBD_RT_BASE_FIELD, "render target base field");
_Static_assert(pan_size(FRAGMENT_JOB) <= MFMALI_FRAGMENT_JOB_BYTES, "fragment job size");

enum { kTibBytes = 8192 / 2, kMaxTile = 16 * 16 };

void mfmali_emit_sample_table(void *table) {
    pan_upload_sample_positions(table);
}

int mfmali_emit_pass(void *fbd, void *job, const struct mfmali_pass *p, char *err, unsigned err_size) {
    if (pan_sample_positions_buffer_size() > MFMALI_SAMPLE_TABLE_BYTES) {
        snprintf(err, err_size, "GPU: sample table %u bytes", pan_sample_positions_buffer_size());
        return 0;
    }
    const struct mfmali_target *rt = &p->rt;
    const enum pipe_format format = (enum pipe_format)rt->pipe_format;
    const struct util_format_description *desc = util_format_description(format);
    const struct pan_blendable_format *bfmt = GENX(pan_blendable_format_from_pipe_format)(format);
    /* Formats the tile buffer cannot blend (RGBA16F on v7) are kept raw (pan_desc.c get_rt_formats); their
     * draws convert in the blend descriptor or in a blend shader (mfmali_blend.c). */
    const bool raw = desc && !(bfmt && bfmt->internal);
    if (!desc || (raw && (desc->block.bits < 8 || desc->block.bits > 128 || !util_is_power_of_two_nonzero(desc->block.bits))) ||
        !rt->width || !rt->height || rt->width > 4096 || rt->height > 4096) {
        snprintf(err, err_size, "GPU: render target %ux%u format %u not supported", rt->width, rt->height,
                 rt->pipe_format);
        return 0;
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
    /* pan_select_tile_size: the budget over the pixel size, at most 16x16 on v7. */
    const unsigned bytes_per_pixel = util_next_power_of_two(desc->block.bits / 8);
    unsigned tile = kTibBytes / bytes_per_pixel;
    if (tile > kMaxTile) tile = kMaxTile;
    const unsigned cbuf = ALIGN_POT(bytes_per_pixel * tile, 1024);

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
        cfg.render_target_count = 1;
        cfg.z_internal_format = MALI_Z_INTERNAL_FORMAT_D24;
        cfg.color_buffer_allocation = cbuf;
        cfg.sample_count = 1;
        cfg.sample_pattern = MALI_SAMPLE_PATTERN_SINGLE_SAMPLED;
    }
    pan_section_pack(fbd, FRAMEBUFFER, PADDING, padding);

    /* pan_emit_rt + pan_emit_linear_color_attachment, with get_rt_formats' swizzle inversion. */
    unsigned char swizzle[4] = {PIPE_SWIZZLE_X, PIPE_SWIZZLE_Y, PIPE_SWIZZLE_Z, PIPE_SWIZZLE_W};
    if (!raw) pan_invert_swizzle(desc->swizzle, swizzle);
    static const enum mali_color_format raw_writeback[5] = {MALI_COLOR_FORMAT_RAW8, MALI_COLOR_FORMAT_RAW16,
                                                            MALI_COLOR_FORMAT_RAW32, MALI_COLOR_FORMAT_RAW64,
                                                            MALI_COLOR_FORMAT_RAW128};
    const unsigned raw_log = raw ? util_logbase2(desc->block.bits) - 3 : 0;
    pan_cast_and_pack((uint8_t *)fbd + pan_size(FRAMEBUFFER), RGB_RENDER_TARGET, cfg) {
        cfg.internal_buffer_offset = 0;
        cfg.internal_format = raw ? MALI_COLOR_BUFFER_INTERNAL_FORMAT_RAW8 + raw_log : bfmt->internal;
        cfg.write_enable = true;
        cfg.writeback_format = raw ? raw_writeback[raw_log] : bfmt->writeback;
        cfg.writeback_block_format = MALI_BLOCK_FORMAT_LINEAR;
        cfg.swizzle = pan_translate_swizzle_4(swizzle);
        cfg.srgb = util_format_is_srgb(format);
        cfg.dithering_enable = !raw;
        /* Tiles without primitives are "clean"; a cleared target must still be written (pan_get_clean_tile_info). */
        cfg.clean_tile_write_enable = rt->clear_enable != 0;
        cfg.writeback_buffer.base = rt->base_va;
        cfg.writeback_buffer.row_stride = rt->row_stride;
        if (rt->clear_enable) {
            cfg.clear.color_0 = rt->clear[0];
            cfg.clear.color_1 = rt->clear[1];
            cfg.clear.color_2 = rt->clear[2];
            cfg.clear.color_3 = rt->clear[3];
        }
    }

    struct mali_framebuffer_pointer_packed tag;
    pan_pack(&tag, FRAMEBUFFER_POINTER, cfg) {
        cfg.render_target_count = 1;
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
