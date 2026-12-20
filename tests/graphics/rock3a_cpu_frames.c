#include "rock3a-raster.h"
#include <stdio.h>
#include <stdlib.h>
#define CHECK(x)                                                                                             \
    do {                                                                                                     \
        if (!(x)) {                                                                                          \
            fprintf(stderr, "%d: %s\n", __LINE__, #x);                                                       \
            abort();                                                                                         \
        }                                                                                                    \
    } while (0)

int main(void) {
    enum { stride = R3_WIDTH + 4 };
    static uint32_t rows[R3_HEIGHT][stride];
    uint8_t *base = (uint8_t *)rows;
    size_t pitch = sizeof rows[0], length = sizeof rows;
    memset(rows, 0x55, length);
    CHECK(!r3_raster(base, pitch, length - 1, 0));
    CHECK(!r3_raster(base, pitch, length, R3_FRAMES));
    CHECK(!r3_raster(base, 0, length, 0));
    CHECK(!r3_raster(base + 1, pitch, length, 0));
    for (unsigned i = 0; i < R3_FRAMES; i++) {
        r3_inputs(i);
        CHECK(r3_raster(base, pitch, length, i));
        CHECK(r3_diff(base, pitch, i) == 0);
        CHECK(rows[0][0] == 0xff08182d && rows[170][688] == 0xffffffff);
        CHECK(rows[390][480] == 0xff128fad && rows[390][540] == 0xff2054b6);
        for (unsigned y = 0; y < R3_HEIGHT; y++)
            for (unsigned x = R3_WIDTH; x < stride; x++)
                CHECK(rows[y][x] == 0x55555555);
        rows[500][700] ^= 0x010000;
        CHECK(r3_diff(base, pitch, i) == 1);
    }
    puts("12 CPU frames OK, including padded rows and deliberate one-pixel errors");
}
