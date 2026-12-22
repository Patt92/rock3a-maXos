/* Host test of mfmali_frag.c. Pass bounds: the framebuffer parameters carry them in pixels and the fragment
 * job payload in 16-pixel tiles; an unbounded pass covers the target; bounds off the tile grid are refused.
 * Several colour targets share the tile buffer one after the other; a stencil attachment adds the ZS/CRC
 * extension without write-back.
 * usage: mali_frag_test REPORT.txt   ("ALL PASS" in the report and on stdout when every check holds;
 * built by scripts/build-rock3a-mali-m3.py fragtest) */
#define PAN_ARCH 7
#include "genxml/gen_macros.h"
#include "mfmali_frag.h"
#include "util/format/u_formats.h"

#include <stdio.h>
#include <string.h>

static int failures;
#define CHECK(c)                                                                                             \
    do {                                                                                                     \
        if (!(c)) {                                                                                          \
            printf("FAIL %s:%d %s\n", __FILE__, __LINE__, #c);                                               \
            ++failures;                                                                                      \
        }                                                                                                    \
    } while (0)

static int pack(const struct mfmali_pass *p, unsigned px[4], unsigned tiles[4]) {
    uint8_t fbd[MFMALI_FBD_BYTES], job[MFMALI_FRAGMENT_JOB_BYTES];
    char err[256] = "";
    memset(fbd, 0, sizeof(fbd));
    memset(job, 0, sizeof(job));
    if (!mfmali_emit_pass(fbd, job, p, err, sizeof(err))) return 0;
    pan_section_unpack((struct mali_framebuffer_packed *)fbd, FRAMEBUFFER, PARAMETERS, params);
    pan_section_unpack((struct mali_fragment_job_packed *)job, FRAGMENT_JOB, PAYLOAD, payload);
    px[0] = params.bound_min_x, px[1] = params.bound_min_y, px[2] = params.bound_max_x, px[3] = params.bound_max_y;
    tiles[0] = payload.bound_min_x, tiles[1] = payload.bound_min_y;
    tiles[2] = payload.bound_max_x, tiles[3] = payload.bound_max_y;
    return 1;
}

int main(int argc, char **argv) {
    if (argc != 2) return 2;
    struct mfmali_pass p = {.fbd_va = 0x01000100, .sample_table_va = 0x01001000,
                            .rt = {.base_va = 0x01002000, .row_stride = 1920 * 8, .width = 1920, .height = 1080,
                                   .pipe_format = PIPE_FORMAT_R16G16B16A16_FLOAT}};
    unsigned px[4], t[4];
    /* unbounded: the whole target, as before */
    CHECK(pack(&p, px, t) && px[0] == 0 && px[1] == 0 && px[2] == 1919 && px[3] == 1079);
    CHECK(t[0] == 0 && t[1] == 0 && t[2] == 119 && t[3] == 67);
    /* WindowServer's text cursor: scissor 893,973 2x16 -> tiles 55,60..55,61 */
    p.bounded = true, p.min_x = 880, p.min_y = 960, p.max_x = 895, p.max_y = 991;
    CHECK(pack(&p, px, t) && px[0] == 880 && px[1] == 960 && px[2] == 895 && px[3] == 991);
    CHECK(t[0] == 55 && t[1] == 60 && t[2] == 55 && t[3] == 61);
    /* the last tile row is cut by the target's height (1080 = 67.5 tiles) */
    p.min_x = 0, p.min_y = 1072, p.max_x = 1919, p.max_y = 1079;
    CHECK(pack(&p, px, t) && px[1] == 1072 && px[3] == 1079 && t[1] == 67 && t[3] == 67);
    /* refused: off the tile grid, outside the target, empty */
    p.min_x = 881, p.min_y = 960, p.max_x = 895, p.max_y = 991;
    CHECK(!pack(&p, px, t));
    p.min_x = 880, p.max_x = 894;
    CHECK(!pack(&p, px, t));
    p.max_x = 895, p.max_y = 1087;
    CHECK(!pack(&p, px, t));
    p.max_y = 991, p.min_y = 992;
    CHECK(!pack(&p, px, t));
    /* the 10-bit formats are blendable targets (pan_format.c) */
    p.bounded = false;
    p.rt.row_stride = 1920 * 4;
    p.rt.pipe_format = PIPE_FORMAT_B10G10R10A2_UNORM;
    CHECK(pack(&p, px, t) && px[2] == 1919);
    p.rt.pipe_format = PIPE_FORMAT_R10G10B10A2_UNORM;
    CHECK(pack(&p, px, t) && px[3] == 1079);
    /* RenderBox's pass: RGBA16Float + RG16Float (cleared) and a stencil attachment that is never stored */
    struct mfmali_pass m = {.fbd_va = 0x01000100, .sample_table_va = 0x01001000,
                            .rt = {.base_va = 0x01002000, .row_stride = 320 * 8, .width = 320, .height = 128,
                                   .pipe_format = PIPE_FORMAT_R16G16B16A16_FLOAT},
                            .more = {{.base_va = 0x01100000, .row_stride = 320 * 4, .width = 320, .height = 128,
                                      .pipe_format = PIPE_FORMAT_R16G16_FLOAT, .clear = {7, 0, 0, 0}, .clear_enable = 1}},
                            .more_count = 1,
                            .stencil = {.present = true, .clear = 0, .base_va = 0x01200000, .row_stride = 320}};
    uint8_t fbd[MFMALI_FBD_BYTES], job[MFMALI_FRAGMENT_JOB_BYTES];
    char err[256] = "";
    memset(fbd, 0, sizeof(fbd));
    memset(job, 0, sizeof(job));
    CHECK(mfmali_emit_pass(fbd, job, &m, err, sizeof(err)));
    {
        pan_section_unpack((struct mali_framebuffer_packed *)fbd, FRAMEBUFFER, PARAMETERS, params);
        /* 8 + 4 bytes per pixel: 4096 >> 4 = 256 pixels a tile, 12 * 256 bytes of tile buffer */
        CHECK(params.render_target_count == 2 && params.effective_tile_size == 256 &&
              params.color_buffer_allocation == 3072 && params.has_zs_crc_extension && !params.s_write_enable &&
              !params.z_write_enable && params.s_clear == 0);
        pan_unpack((struct mali_zs_crc_extension_packed *)(fbd + 128), ZS_CRC_EXTENSION, ext);
        CHECK(ext.s.base == 0x01200000 && ext.s.row_stride == 320 && ext.s.write_format == MALI_S_FORMAT_S8 &&
              ext.s.block_format == MALI_BLOCK_FORMAT_LINEAR && !ext.zs.base);
        pan_unpack((struct mali_rgb_render_target_packed *)(fbd + 192), RGB_RENDER_TARGET, rt0);
        pan_unpack((struct mali_rgb_render_target_packed *)(fbd + 256), RGB_RENDER_TARGET, rt1);
        CHECK(rt0.internal_buffer_offset == 0 && rt0.writeback_buffer.base == 0x01002000 &&
              rt0.writeback_format == MALI_COLOR_FORMAT_RAW64 && !rt0.clean_tile_write_enable);
        CHECK(rt1.internal_buffer_offset == 8 * 256 && rt1.writeback_buffer.base == 0x01100000 &&
              rt1.writeback_buffer.row_stride == 1280 && rt1.writeback_format == MALI_COLOR_FORMAT_RAW32 &&
              rt1.clean_tile_write_enable && rt1.clear.color_0 == 7);
        pan_section_unpack((struct mali_fragment_job_packed *)job, FRAGMENT_JOB, PAYLOAD, payload);
        struct mali_framebuffer_pointer_packed tag;
        memcpy(&tag, &payload.framebuffer, sizeof(tag));
        pan_unpack(&tag, FRAMEBUFFER_POINTER, pointer);
        CHECK(pointer.zs_crc_extension_present && pointer.render_target_count == 2);
    }
    /* without stencil the first target follows the framebuffer directly (MFMALI_FBD_RT_BASE_FIELD) */
    m.stencil.present = false;
    memset(fbd, 0, sizeof(fbd));
    CHECK(mfmali_emit_pass(fbd, job, &m, err, sizeof(err)));
    {
        pan_unpack((struct mali_rgb_render_target_packed *)(fbd + 128), RGB_RENDER_TARGET, rt0);
        pan_unpack((struct mali_rgb_render_target_packed *)(fbd + 192), RGB_RENDER_TARGET, rt1);
        CHECK(rt0.writeback_buffer.base == 0x01002000 && rt1.writeback_buffer.base == 0x01100000);
    }
    /* refused: a second target of another size, more targets than descriptors */
    m.more[0].width = 160;
    CHECK(!mfmali_emit_pass(fbd, job, &m, err, sizeof(err)));
    m.more[0].width = 320;
    m.more_count = MFMALI_MAX_TARGETS;
    CHECK(!mfmali_emit_pass(fbd, job, &m, err, sizeof(err)));
    FILE *r = fopen(argv[1], "w");
    if (!r) return 1;
    fprintf(r, "%s\n", failures ? "FAILED" : "ALL PASS");
    fclose(r);
    printf("%s\n", failures ? "FAILED" : "ALL PASS");
    return failures != 0;
}
