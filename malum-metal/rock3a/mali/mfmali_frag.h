/* mfmali_frag.h - Mali-G52 (Bifrost v7, job manager) fragment jobs: framebuffer and render targets.
 *
 * Follows lib/pan_desc.c (pan_emit_fbd, pan_emit_rt with a linear color attachment, pan_select_tile_size,
 * pan_emit_fragment_job_payload) for one single-sampled linear color target without depth/stencil, packed
 * directly with genxml so no pan_image_view is needed. Tile buffer: G52 r1 has 8 KiB; v7 runs without
 * pipelining on half of it (pan_query_optimal_tib_size). A pass without draws has no tiler context
 * (the FBD's tiler pointer stays 0, as panfrost's jm path leaves it). Fragment jobs run on job slot 0. */
#ifndef MFMALI_FRAG_H
#define MFMALI_FRAG_H

#include <stdbool.h>
#include <stdint.h>

#define MFMALI_FBD_BYTES 192u        /* Framebuffer (128) + one Render Target (64), 64-byte aligned */
#define MFMALI_FRAGMENT_JOB_BYTES 64u
#define MFMALI_SAMPLE_TABLE_BYTES 0x1000u /* >= pan_sample_positions_buffer_size(), checked */

struct mfmali_target {
    uint64_t base_va;      /* first pixel */
    uint32_t row_stride;   /* bytes */
    uint32_t width, height;
    uint32_t pipe_format;  /* enum pipe_format of the attachment */
    uint32_t clear[4];     /* tile-buffer clear words (pan_pack_color layout); used when `clear` */
    int clear_enable;
};

struct mfmali_pass {
    uint64_t fbd_va, sample_table_va, tiler_va; /* tiler 0: no draws */
    struct mfmali_target rt;
    uint16_t job_index;
    bool invalidate_cache; /* the fragment job header's Invalidate Cache (diagnostics) */
    /* bounded: only the tiles of [min, max] (pixels, inclusive, on 16-pixel tile edges) are loaded, drawn and
     * written back; every other pixel of the target keeps its value. Not bounded: the whole target. */
    bool bounded;
    uint16_t min_x, min_y, max_x, max_y;
};

/* Writes the sample position table (MFMALI_SAMPLE_TABLE_BYTES). */
void mfmali_emit_sample_table(void *table);
/* Packs the framebuffer + render target at `fbd` and the fragment job at `job`. Returns 0 for an
 * unsupported format or size, with a reason in err. */
int mfmali_emit_pass(void *fbd, void *job, const struct mfmali_pass *p, char *err, unsigned err_size);

/* Offsets of address fields (relocation helpers for images). */
#define MFMALI_FRAG_JOB_FBD_FIELD (32u + 8u)   /* Fragment Job Payload word 2 */
#define MFMALI_FBD_SAMPLES_FIELD 16u          /* Framebuffer Parameters word 4 */
#define MFMALI_FBD_RT_BASE_FIELD (128u + 32u) /* Render Target word 8 */

#endif
