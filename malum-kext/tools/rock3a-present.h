#pragma once
// Run 14: fixed 26B131 BGRA test. The sender passes IDs only, never pointers or physical addresses.
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>

enum {
    R3_WIDTH = 1920,
    R3_HEIGHT = 1080,
    R3_CURSOR = 64,
    R3_BGRA = 0x42475241,
    R3_STEPS = 36,
    R3_WORDS = 0x6e0 / 4
};

typedef struct {
    uint32_t word[R3_WORDS];
} R3Record;

// A full update every third step; in between, move only the pointer. The last
// request is a separate hide so the base must survive without another copy.
static inline bool r3_record(R3Record *out, unsigned step, uint64_t ticket, uint32_t base, uint32_t cursor) {
    if (!out || step > R3_STEPS || !ticket || ticket > UINT32_MAX || !base || !cursor || base == cursor)
        return false;
    memset(out, 0, sizeof(*out));
    uint32_t *r = out->word;
    r[0x98 / 4] = (uint32_t)ticket;
    r[0x14c / 4] = 2;
    if (step == R3_STEPS) {
        r[0x150 / 4] = 2;
        return true;
    }
    if (step % 3 == 0) {
        r[0x14c / 4] |= 1;
        r[0x9c / 4] = base;
        r[0xb4 / 4] = r[0x114 / 4] = R3_WIDTH;
        r[0xb8 / 4] = r[0x118 / 4] = R3_HEIGHT;
    }
    r[0xa0 / 4] = cursor;
    r[0xc4 / 4] = r[0xc8 / 4] = r[0x124 / 4] = r[0x128 / 4] = R3_CURSOR;
    r[0x11c / 4] = 228 + step * 40;
    r[0x120 / 4] = 768;
    return true;
}

static inline bool r3_draw(uint8_t *pixels, size_t pitch, size_t bytes, bool cursor, unsigned page) {
    const unsigned w = cursor ? R3_CURSOR : R3_WIDTH, h = cursor ? R3_CURSOR : R3_HEIGHT;
    if (!pixels || ((uintptr_t)pixels & 3) || pitch % 4 || pitch < 4 * w || pitch > 16384 ||
        bytes < h * pitch || page >= R3_STEPS / 3)
        return false;
    if (cursor) {
        for (int y = 0; y < R3_CURSOR; y++) {
            uint32_t *row = (uint32_t *)(pixels + y * pitch);
            for (int x = 0; x < R3_CURSOR; x++) {
                int d = (x - 32) * (x - 32) + (y - 32) * (y - 32);
                row[x] = d < 23 * 23 ? 0xffff932e : d < 29 * 29 ? 0xffffffff : 0;
            }
        }
        return true;
    }
    // Five-bit rows for digits, A and P. The live sequence number distinguishes
    // this process from the kernel's early static RGB ramp.
    static const uint8_t glyphs[][7] = {
        {14, 17, 19, 21, 25, 17, 14}, {4, 12, 4, 4, 4, 4, 14},      {14, 17, 1, 2, 4, 8, 31},
        {30, 1, 1, 14, 1, 1, 30},     {2, 6, 10, 18, 31, 2, 2},     {31, 16, 16, 30, 1, 1, 30},
        {14, 16, 16, 30, 17, 17, 14}, {31, 1, 2, 4, 8, 8, 8},       {14, 17, 17, 14, 17, 17, 14},
        {14, 17, 17, 15, 1, 1, 14},   {14, 17, 17, 31, 17, 17, 17}, {30, 17, 17, 30, 16, 16, 16}};
    const unsigned text[] = {10, 11, 11, (page + 1) / 10, (page + 1) % 10};
    for (unsigned y = 0; y < h; y++) {
        uint32_t *row = (uint32_t *)(pixels + y * pitch);
        for (unsigned x = 0; x < w; x++)
            row[x] = 0xff08182d;
        if (y < 328 || y >= 608) continue;
        for (unsigned i = 0; i < 5; i++) {
            unsigned bits = glyphs[text[i]][(y - 328) / 40];
            unsigned left = 300 + 240 * i + (i >= 3 ? 160 : 0);
            for (unsigned col = 0; col < 5; col++)
                if (bits & (16u >> col))
                    for (unsigned dx = 0; dx < 40; dx++)
                        row[left + col * 40 + dx] = i < 3 ? 0xff45e7db : 0xffffffff;
        }
    }
    return true;
}
