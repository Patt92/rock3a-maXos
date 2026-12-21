/* Mali-G52 milestone M6 image generator (host tool): the first render pass, a fragment job that clears a
 * 64x64 BGRA8 linear render target to one color (mfmali_frag.c), for `rock3a-mali m3|m4` (mali_image.h).
 * The clear color (R 0x11, G 0x22, B 0x33, A 0xff) is packed for the R8G8B8A8 tile buffer as
 * pan_pack_color does for 8-bit unorm; the writeback swizzle must store it as B, G, R, A bytes. */
#include "compiler/pan_compiler.h"
#include "lib/wrap.h"
#include "mali_image.h"
#include "mfmali_frag.h"
#include "util/format/u_formats.h"

#include <stdio.h>
#include <string.h>

enum {
    kPage = 4096,
    kOffJob = 0x000,
    kOffFbd = 0x100,
    kOffSamples = 1 * kPage,
    kOffRt = 2 * kPage,
    kSize = 64,
    kStride = kSize * 4,
    kPages = 2 + kSize * kStride / kPage,
};
static const uint64_t kGpuVa = 0x01000000ull;
static const uint64_t kGpuId = 0x74021000ull;

int main(int argc, char **argv) {
    if (argc != 2) {
        fprintf(stderr, "usage: %s OUT.img\n", argv[0]);
        return 2;
    }
    static uint8_t pool[kPages * kPage];
    memset(pool + kOffRt, 0xa5, kSize * kStride); /* the job must overwrite every pixel */
    mfmali_emit_sample_table(pool + kOffSamples);
    const struct mfmali_pass pass = {
        .fbd_va = kGpuVa + kOffFbd,
        .sample_table_va = kGpuVa + kOffSamples,
        .rt = {.base_va = kGpuVa + kOffRt, .row_stride = kStride, .width = kSize, .height = kSize,
               .pipe_format = PIPE_FORMAT_B8G8R8A8_UNORM, .clear = {0xff332211u, 0, 0, 0}, .clear_enable = 1},
        .job_index = 1,
    };
    char err[256];
    if (!mfmali_emit_pass(pool + kOffFbd, pool + kOffJob, &pass, err, sizeof(err))) {
        fprintf(stderr, "M6: %s\n", err);
        return 1;
    }
    struct pandecode_context *dec = pandecode_create_context(true);
    pandecode_inject_mmap(dec, kGpuVa, pool, sizeof(pool), "m6");
    pandecode_jc(dec, kGpuVa + kOffJob, kGpuId);
    pandecode_destroy_context(dec);

    static uint8_t expected[kSize * kStride];
    for (unsigned i = 0; i < sizeof(expected); i += 4) {
        expected[i] = 0x33;
        expected[i + 1] = 0x22;
        expected[i + 2] = 0x11;
        expected[i + 3] = 0xff;
    }
    struct mali_image h = {.base_va = kGpuVa, .pages = kPages, .head_offset = kOffJob, .out_offset = kOffRt,
                           .out_bytes = sizeof(expected)};
    memcpy(h.magic, MALI_IMAGE_MAGIC, sizeof(h.magic));
    const uint32_t relocs[] = {kOffJob + MFMALI_FRAG_JOB_FBD_FIELD, kOffFbd + MFMALI_FBD_SAMPLES_FIELD,
                               kOffFbd + MFMALI_FBD_RT_BASE_FIELD};
    h.relocs = sizeof(relocs) / sizeof(relocs[0]);
    memcpy(h.reloc, relocs, sizeof(relocs));
    if (!mali_image_relocs_complete(pool, kGpuVa, sizeof(pool), kOffSamples, &h) ||
        !mali_image_write(argv[1], &h, pool, expected))
        return 1;
    printf("M6: %s, clear pass %ux%u BGRA8\n", argv[1], kSize, kSize);
    return 0;
}
