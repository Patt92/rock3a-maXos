#include "rock3a/rock3a-commands.h"
#include <stdio.h>
#include <stdlib.h>
#define CHECK(x)                                                                                             \
    do {                                                                                                     \
        if (!(x)) {                                                                                          \
            fprintf(stderr, "line %d: %s\n", __LINE__, #x);                                                  \
            abort();                                                                                         \
        }                                                                                                    \
    } while (0)

int main(void) {
    uint32_t dst[4][7], src[3][6];
    memset(dst, 0x55, sizeof dst);
    for (unsigned y = 0; y < 3; y++)
        for (unsigned x = 0; x < 6; x++)
            src[y][x] = y * 10 + x;
    R3Image out = {(uint8_t *)dst, 5, 4, sizeof dst[0], sizeof dst};
    R3Image in = {(uint8_t *)src, 4, 3, sizeof src[0], sizeof src};
    R3Pass pass = {0};
    CHECK(!r3_ready(&pass) && !r3_end(&pass) && !r3_begin_copy(&pass));
    CHECK(!r3_clear(&pass, out, __builtin_nan(""), 0, 0, 1));
    CHECK(!r3_clear(&pass, out, 0, 0, __builtin_inf(), 1));
    R3Image bad = out;
    --bad.len;
    CHECK(!r3_clear(&pass, bad, 0, 0, 0, 0));
    bad = out;
    bad.pitch = SIZE_MAX - 3;
    CHECK(!r3_region(bad, 0, 0, 1, 1));
    bad = out;
    ++bad.data;
    CHECK(!r3_region(bad, 0, 0, 1, 1));
    CHECK(!r3_region(out, SIZE_MAX, 0, 1, 1));
    CHECK(!r3_region(out, 0, 0, 0, 1));
    CHECK(r3_clear(&pass, out, 0.2, 0.4, 0.6, 1));
    CHECK(!r3_ready(&pass) && !r3_begin_copy(&pass));
    CHECK(r3_end(&pass) && r3_ready(&pass));
    CHECK(r3_begin_copy(&pass) && !r3_ready(&pass) && !r3_end(&pass));
    CHECK(!r3_copy(&pass, out, 0, 0, 2, 2, 0, 0));
    CHECK(!r3_copy(&pass, in, 2, 1, 3, 2, 0, 0));
    CHECK(!r3_copy(&pass, in, 1, 1, 3, 2, 3, 2));
    CHECK(!r3_copy(&pass, in, 1, 1, 3, 2, SIZE_MAX, 2));
    CHECK(r3_copy(&pass, in, 1, 1, 3, 2, 2, 2));
    CHECK(!r3_copy(&pass, in, 1, 1, 3, 2, 2, 2));
    CHECK(r3_end(&pass) && r3_ready(&pass));
    for (unsigned y = 0; y < 4; y++)
        for (unsigned x = 0; x < 7; x++)
            CHECK(dst[y][x] == 0x55555555);
    src[2][3] = 97; // contents consulted at execution, not when encoding the copy
    r3_execute(&pass);
    CHECK(!r3_ready(&pass) && pass.status == R3Scheduled);
    for (unsigned y = 0; y < 4; y++)
        for (unsigned x = 0; x < 7; x++) {
            uint32_t expected = x >= 5 ? 0x55555555 : (x >= 2 && y >= 2) ? src[y - 1][x - 1] : 0xff336699;
            CHECK(dst[y][x] == expected);
        }
    puts("PASS software command sequencing, padded rows, offsets, bounds and deferred execution");
}
