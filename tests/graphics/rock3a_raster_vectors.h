// Included after the unmodified CPU section of MalumV3DMetal.m by test_rock3a_metal.py.
#include <stdio.h>
#include <stdlib.h>
#define CHECK(x)                                                                                             \
    do {                                                                                                     \
        if (!(x)) {                                                                                          \
            fprintf(stderr, "line %d: %s\n", __LINE__, #x);                                                  \
            abort();                                                                                         \
        }                                                                                                    \
    } while (0)

static void quad(RvRaster *r) {
    RvVert a = {.x = 0, .y = 0, .r = 1, .g = 1, .b = 1, .a = 1}, b = a, c = a, d = a;
    b.x = c.x = b.u0 = c.u0 = 4;
    c.y = d.y = c.v0 = d.v0 = 4;
    rv_raster_tri(r, &a, &b, &c);
    rv_raster_tri(r, &a, &c, &d);
}

int main(void) {
    float xy[2] = {3, 5}, attr[4];
    const uint8_t *input = (const uint8_t *)xy;
    CHECK(rv_fetch_attr(input, input + sizeof xy, 29, attr));
    CHECK(attr[0] == 3 && attr[1] == 5 && attr[2] == 0 && attr[3] == 1);
    CHECK(!rv_fetch_attr(input, input + sizeof xy - 1, 29, attr));
    uint32_t dst[4][6], tex[4][5];
    const uint32_t blue = 0xff0000ff;
    for (unsigned y = 0; y < 4; y++) {
        for (unsigned x = 0; x < 6; x++)
            dst[y][x] = blue;
        for (unsigned x = 0; x < 5; x++)
            tex[y][x] = 0xff001000u + y * 16 + x;
    }
    RvRaster r = {.dst = (uint8_t *)dst,
                  .dstW = 4,
                  .dstH = 4,
                  .dstPitch = sizeof dst[0],
                  .dstLen = sizeof dst,
                  .dstPf = 80,
                  .clipX0 = 1,
                  .clipX1 = 3,
                  .clipY0 = 1,
                  .clipY1 = 3,
                  .wmask = 15,
                  .fs = RV_FS_COLOR};
    quad(&r);
    for (int y = 0; y < 4; y++)
        for (int x = 0; x < 6; x++)
            CHECK(dst[y][x] == ((x >= 1 && x < 3 && y >= 1 && y < 3) ? 0xffffffffu : blue));
    r.clipX0 = r.clipY0 = 0;
    r.clipX1 = r.clipY1 = 4;
    r.fs = RV_FS_TEX;
    r.hasT0 = 1;
    r.t0 =
        (RvTex){.base = (uint8_t *)tex, .pitch = sizeof tex[0], .len = sizeof tex, .w = 4, .h = 4, .pf = 80};
    quad(&r);
    for (int y = 0; y < 4; y++)
        for (int x = 0; x < 4; x++) {
            CHECK(dst[y][x] == tex[y][x]);
            dst[y][x] = blue;
            tex[y][x] = 0x80800000; // premultiplied red at alpha 128
        }
    r.blendOn = 1;
    r.sRGB = r.sA = 1;
    r.dRGB = r.dA = 5;
    quad(&r);
    // Two triangles share the diagonal. A gap or double blend is observable there.
    for (int y = 0; y < 4; y++)
        for (int x = 0; x < 4; x++)
            CHECK(dst[y][x] == 0xff80007fu);
    const uint8_t mask[16] = {0, 255, 0, 255, 255, 0, 255, 0, 0, 255, 0, 255, 255, 0, 255, 0};
    r.fs = RV_FS_TEX_ALPHA;
    r.t0 = (RvTex){.base = mask, .pitch = 4, .len = sizeof mask, .w = 4, .h = 4, .pf = 1, .alphaOnly = 1};
    quad(&r);
    for (int y = 0; y < 4; y++) {
        for (int x = 0; x < 4; x++)
            CHECK(dst[y][x] == (mask[y * 4 + x] ? 0xffffffffu : 0xff80007fu));
        CHECK(dst[y][4] == blue && dst[y][5] == blue);
    }
    puts("CPU pixels OK: float2, scissor, BGRA stride, source-over, A8 mask");
}
