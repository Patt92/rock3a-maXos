#pragma once
// CPU reference test, not a Metal device. Compiled with the original rv_raster_tri
// section from MalumV3DMetal.m by scripts/build-rock3a-raster.py.
#include "rock3a-present.h"
#include "rv_cpu.inc"

enum { R3_TILE_W = 960, R3_TILE_H = 420, R3_MASK_W = 640, R3_MASK_H = 112, R3_FRAMES = 12 };
static uint32_t tile[R3_TILE_H][R3_TILE_W];
static uint8_t mask[R3_MASK_H][R3_MASK_W];

// A tiled blue background, a translucent moving red panel and A8 text CPU 01..12.
// All three are rendered as triangle pairs, not written directly into the target.
static void r3_inputs(unsigned frame) {
    static const uint8_t glyphs[][7] = {
        {14, 17, 19, 21, 25, 17, 14}, {4, 12, 4, 4, 4, 4, 14},      {14, 17, 1, 2, 4, 8, 31},
        {30, 1, 1, 14, 1, 1, 30},     {2, 6, 10, 18, 31, 2, 2},     {31, 16, 16, 30, 1, 1, 30},
        {14, 16, 16, 30, 17, 17, 14}, {31, 1, 2, 4, 8, 8, 8},       {14, 17, 17, 14, 17, 17, 14},
        {14, 17, 17, 15, 1, 1, 14},   {15, 16, 16, 16, 16, 16, 15}, {30, 17, 17, 30, 16, 16, 16},
        {17, 17, 17, 17, 17, 17, 14}};
    unsigned text[] = {10, 11, 12, (frame + 1) / 10, (frame + 1) % 10};
    memset(mask, 0, sizeof mask);
    for (unsigned i = 0; i < 5; i++) {
        unsigned start = 32 + 112 * i + (i >= 3 ? 48 : 0);
        for (unsigned y = 0; y < R3_MASK_H; y++)
            for (unsigned x = 0; x < 80; x++)
                if (glyphs[text[i]][y / 16] & (16u >> (x / 16))) mask[y][start + x] = 255;
    }
    if (!frame)
        for (unsigned y = 0; y < R3_TILE_H; y++)
            for (unsigned x = 0; x < R3_TILE_W; x++)
                tile[y][x] = ((x / 60 + y / 60) & 1) ? 0xff2054b6u : 0xff128fadu;
}

static void r3_quad(RvRaster *r, float x, float y, float w, float h, float red, float green, float blue,
                    float alpha) {
    RvVert a = {.x = x, .y = y, .r = red, .g = green, .b = blue, .a = alpha}, b = a, c = a, d = a;
    b.x = c.x = x + w;
    d.y = c.y = y + h;
    b.u0 = c.u0 = w;
    c.v0 = d.v0 = h;
    rv_raster_tri(r, &a, &b, &c);
    rv_raster_tri(r, &a, &c, &d);
}

static bool r3_raster(uint8_t *base, size_t pitch, size_t length, unsigned frame) {
    if (!base || ((uintptr_t)base & 3) || frame >= R3_FRAMES || pitch < R3_WIDTH * 4 || pitch > 16384 ||
        pitch % 4 || length < R3_HEIGHT * pitch)
        return false;
    // Use the plug-in's Float2 vertex decoder for the moving panel origin.
    const float xy[2] = {220.0f + 100.0f * frame, 460.0f};
    const uint8_t *vertex = (const uint8_t *)xy;
    float pos[4];
    if (!rv_fetch_attr(vertex, vertex + sizeof xy, 29, pos)) return false;
    RvRaster r = {.dst = base,
                  .dstPitch = pitch,
                  .dstLen = length,
                  .dstW = R3_WIDTH,
                  .dstH = R3_HEIGHT,
                  .dstPf = 80,
                  .clipX1 = R3_WIDTH,
                  .clipY1 = R3_HEIGHT,
                  .fs = RV_FS_COLOR,
                  .wmask = 15};
    r3_quad(&r, 0, 0, R3_WIDTH, R3_HEIGHT, 8.f / 256, 24.f / 256, 45.f / 256, 1);
    r.fs = RV_FS_TEX;
    r.hasT0 = 1;
    r.t0 = (RvTex){.base = (const uint8_t *)tile,
                   .pitch = sizeof tile[0],
                   .len = sizeof tile,
                   .w = R3_TILE_W,
                   .h = R3_TILE_H,
                   .pf = 80};
    r3_quad(&r, 480, 390, R3_TILE_W, R3_TILE_H, 1, 1, 1, 1);
    r.clipX0 = 320;
    r.clipX1 = 1600;
    r.fs = RV_FS_COLOR;
    r.hasT0 = 0;
    r.blendOn = 1;
    r.sRGB = r.sA = 1;
    r.dRGB = r.dA = 5;
    r3_quad(&r, pos[0], pos[1], 380, 280, 0.5f, 0, 0, 0.5f);
    r.fs = RV_FS_TEX_ALPHA;
    r.hasT0 = 1;
    r.t0 = (RvTex){.base = (const uint8_t *)mask,
                   .pitch = R3_MASK_W,
                   .len = sizeof mask,
                   .w = R3_MASK_W,
                   .h = R3_MASK_H,
                   .pf = 1,
                   .alphaOnly = 1};
    r3_quad(&r, 640, 170, R3_MASK_W, R3_MASK_H, 1, 1, 1, 1);
    return true;
}

// Independent, integer reference for every active BGRA pixel, including the
// shared diagonal of both triangles. Padding is not part of the image.
static unsigned r3_diff(const uint8_t *base, size_t pitch, unsigned frame) {
    const unsigned left = 220 + 100 * frame;
    unsigned errors = 0;
    for (unsigned y = 0; y < R3_HEIGHT; y++) {
        const uint32_t *row = (const uint32_t *)(base + y * pitch);
        for (unsigned x = 0; x < R3_WIDTH; x++) {
            uint32_t color = 0xff08182d;
            if (x >= 480 && x < 1440 && y >= 390 && y < 810) color = tile[y - 390][x - 480];
            if (x >= 320 && x < 1600 && x >= left && x < left + 380 && y >= 460 && y < 740) {
                uint32_t result = 0xff800000;
                for (unsigned n = 0; n < 24; n += 8)
                    result += ((((color >> n) & 255) * 127 + 127) / 255) << n;
                color = result;
            }
            if (x >= 640 && x < 1280 && y >= 170 && y < 282 && mask[y - 170][x - 640]) color = 0xffffffff;
            if (row[x] != color) ++errors;
        }
    }
    return errors;
}
