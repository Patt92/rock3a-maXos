/* Host test of mfmali_frag.c's pass bounds: the framebuffer parameters carry them in pixels and the fragment
 * job payload in 16-pixel tiles; an unbounded pass covers the target; bounds off the tile grid are refused.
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
    FILE *r = fopen(argv[1], "w");
    if (!r) return 1;
    fprintf(r, "%s\n", failures ? "FAILED" : "ALL PASS");
    fclose(r);
    printf("%s\n", failures ? "FAILED" : "ALL PASS");
    return failures != 0;
}
