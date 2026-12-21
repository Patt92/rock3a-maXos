/* mali_image.h - job-chain image files for `rock3a-mali m3|m4` (malum-kext/tools/rock3a-mali.c), written
 * by the host generators mali_m3_compute.c and mali_m5_air.c.
 *
 * Little endian: struct mali_image, `pages` whole 4 KiB pages linked for GPU VA base_va, then out_bytes
 * of expected output. `zero_pages` more pages of zeros follow the image in GPU memory without being stored
 * (a tiler heap). `reloc` lists the page offsets of every 64-bit field holding an image address, so a
 * loader that places the image elsewhere adds the difference. The chain at head_offset runs first; when
 * head2_offset is nonzero a second chain (the fragment job of a render pass, job slot 0) runs after it. The run
 * passes when both first job headers report DONE and the out_bytes at out_offset equal the expected bytes. */
#ifndef MALI_IMAGE_H
#define MALI_IMAGE_H

#include <stdint.h>
#include <stdio.h>
#include <string.h>

#define MALI_IMAGE_MAGIC "MALIIM\0\7"
#define MALI_IMAGE_MAX_PAGES 64u /* the AS0 pool holds 16 */
#define MALI_IMAGE_MAX_RELOCS 48u

struct mali_image {
    char magic[8];
    uint64_t base_va;
    uint32_t pages, zero_pages, head_offset, head2_offset, out_offset, out_bytes, relocs;
    uint32_t reloc[MALI_IMAGE_MAX_RELOCS];
};

/* Every listed offset in [0, desc_end) holds an address in [base, base + size] (the end is allowed for
 * one-past-the-end fields such as a tiler heap's top) and no other aligned 8-byte word of that range does:
 * catches a pointer field missing from the relocation list. */
static inline int mali_image_relocs_complete(const uint8_t *pages, uint64_t base, uint32_t size, uint32_t desc_end,
                                             const struct mali_image *h) {
    for (uint32_t off = 0; off < desc_end; off += 8) {
        uint64_t v;
        memcpy(&v, pages + off, 8);
        int listed = 0;
        for (uint32_t i = 0; i < h->relocs; ++i) listed |= h->reloc[i] == off;
        if (listed != (v >= base && v <= base + size)) {
            fprintf(stderr, "image: relocation list wrong at +0x%x (0x%llx)\n", off, (unsigned long long)v);
            return 0;
        }
    }
    return 1;
}

static inline int mali_image_write(const char *path, const struct mali_image *h, const void *pages,
                                   const void *expected) {
    FILE *f = fopen(path, "wbx");
    const int ok = f && fwrite(h, sizeof(*h), 1, f) == 1 && fwrite(pages, 4096u * h->pages, 1, f) == 1 &&
                   fwrite(expected, h->out_bytes, 1, f) == 1;
    if ((f && fclose(f)) || !ok) {
        perror(path);
        return 0;
    }
    return 1;
}

#endif
