/* mfcpu_tex.c - texel formats and sampling for the CPU shader back end (mfcpu.h).
 *
 * Textures are linear rows in host memory (IOSurfaces and the plug-in's own allocations), level
 * l of a mipmapped texture at its own base and pitch, the images of an array / cube / 3D level
 * one after another (image k at k * pitch * height). Float formats decode to 32-bit float,
 * integer formats to 32-bit int / uint, as Metal's read() and sample() return them. */
#include "mfcpu_internal.h"

#include <math.h>
#include <string.h>

/* MTLPixelFormat values used here */
enum {
    PF_A8 = 1, PF_R8 = 10, PF_R8_SRGB = 11, PF_R8S = 12, PF_R8UI = 13, PF_R8I = 14,
    PF_R16 = 20, PF_R16S = 22, PF_R16UI = 23, PF_R16I = 24, PF_R16F = 25,
    PF_RG8 = 30, PF_RG8_SRGB = 31, PF_RG8S = 32, PF_RG8UI = 33, PF_RG8I = 34,
    PF_B5G6R5 = 40, PF_A1BGR5 = 41, PF_ABGR4 = 42, PF_BGR5A1 = 43,
    PF_R32UI = 53, PF_R32I = 54, PF_R32F = 55,
    PF_RG16 = 60, PF_RG16S = 62, PF_RG16UI = 63, PF_RG16I = 64, PF_RG16F = 65,
    PF_RGBA8 = 70, PF_RGBA8_SRGB = 71, PF_RGBA8S = 72, PF_RGBA8UI = 73, PF_RGBA8I = 74,
    PF_BGRA8 = 80, PF_BGRA8_SRGB = 81,
    PF_RGB10A2 = 90, PF_RGB10A2UI = 91, PF_RG11B10F = 92, PF_RGB9E5F = 93, PF_BGR10A2 = 94,
    PF_RG32UI = 103, PF_RG32I = 104, PF_RG32F = 105,
    PF_RGBA16 = 110, PF_RGBA16S = 112, PF_RGBA16UI = 113, PF_RGBA16I = 114, PF_RGBA16F = 115,
    PF_RGBA32UI = 123, PF_RGBA32I = 124, PF_RGBA32F = 125,
    PF_D16 = 250, PF_D32F = 252, PF_S8 = 253, PF_D24S8 = 255, PF_D32FS8 = 260, PF_X32S8 = 261,
    PF_BGRA10_XR = 552, PF_BGRA10_XR_SRGB = 553, PF_BGR10_XR = 554, PF_BGR10_XR_SRGB = 555,
};

static inline uint32_t bitsf(float f) {
    uint32_t v;
    memcpy(&v, &f, 4);
    return v;
}
static inline float fbits(uint32_t v) {
    float f;
    memcpy(&f, &v, 4);
    return f;
}

static float srgb_to_linear(float c) {
    return c <= 0.04045f ? c / 12.92f : powf((c + 0.055f) / 1.055f, 2.4f);
}
static float linear_to_srgb(float c) {
    if (!(c > 0.0f)) return 0.0f;
    if (c >= 1.0f) return 1.0f;
    return c <= 0.0031308f ? c * 12.92f : 1.055f * powf(c, 1.0f / 2.4f) - 0.055f;
}
static float srgb_lut[256];
static void srgb_init(void) {
    if (srgb_lut[255] != 0.0f) return;
    for (unsigned i = 0; i < 256; i++)
        srgb_lut[i] = srgb_to_linear(i / 255.0f);
}

static inline float unorm(uint32_t x, unsigned bits) {
    return (float)x / (float)((1u << bits) - 1u);
}
static inline float snorm(int32_t x, unsigned bits) {
    const float f = (float)x / (float)((1 << (bits - 1)) - 1);
    return f < -1.0f ? -1.0f : f;
}
static inline uint32_t to_unorm(float f, unsigned bits) {
    const float m = (float)((1u << bits) - 1u);
    if (!(f > 0.0f)) return 0;
    if (f >= 1.0f) return (uint32_t)m;
    return (uint32_t)(f * m + 0.5f);
}
static inline uint32_t to_snorm(float f, unsigned bits) {
    const float m = (float)((1 << (bits - 1)) - 1);
    f = f < -1.0f ? -1.0f : f > 1.0f ? 1.0f : f;
    return (uint32_t)(int32_t)lrintf(f * m) & ((1u << bits) - 1u);
}
/* XR10 (extended range): 10-bit values, 384 = 0.0, 894 = 1.0 (Apple's definition) */
static inline float xr10(uint32_t x) {
    return ((float)(x & 0x3ffu) - 384.0f) / 510.0f;
}
static inline uint32_t to_xr10(float f) {
    float x = f * 510.0f + 384.0f;
    x = x < 0.0f ? 0.0f : x > 1023.0f ? 1023.0f : x;
    return (uint32_t)(x + 0.5f);
}

static float uf11(uint32_t v, unsigned mbits) {
    const uint32_t e = v >> mbits, m = v & ((1u << mbits) - 1u);
    if (e == 31) return m ? NAN : INFINITY;
    if (!e) return ldexpf((float)m, -14 - (int)mbits);
    return ldexpf(1.0f + (float)m / (float)(1u << mbits), (int)e - 15);
}

unsigned mfcpu_format_bytes(uint32_t f) {
    switch (f) {
    case PF_A8: case PF_R8: case PF_R8_SRGB: case PF_R8S: case PF_R8UI: case PF_R8I: case PF_S8: return 1;
    case PF_R16: case PF_R16S: case PF_R16UI: case PF_R16I: case PF_R16F: case PF_RG8: case PF_RG8_SRGB:
    case PF_RG8S: case PF_RG8UI: case PF_RG8I: case PF_B5G6R5: case PF_A1BGR5: case PF_ABGR4: case PF_BGR5A1:
    case PF_D16: return 2;
    case PF_R32UI: case PF_R32I: case PF_R32F: case PF_RG16: case PF_RG16S: case PF_RG16UI: case PF_RG16I:
    case PF_RG16F: case PF_RGBA8: case PF_RGBA8_SRGB: case PF_RGBA8S: case PF_RGBA8UI: case PF_RGBA8I:
    case PF_BGRA8: case PF_BGRA8_SRGB: case PF_RGB10A2: case PF_RGB10A2UI: case PF_RG11B10F: case PF_RGB9E5F:
    case PF_BGR10A2: case PF_D32F: case PF_D24S8: case PF_BGR10_XR: case PF_BGR10_XR_SRGB: return 4;
    case PF_RG32UI: case PF_RG32I: case PF_RG32F: case PF_RGBA16: case PF_RGBA16S: case PF_RGBA16UI:
    case PF_RGBA16I: case PF_RGBA16F: case PF_D32FS8: case PF_X32S8: case PF_BGRA10_XR: case PF_BGRA10_XR_SRGB:
        return 8;
    case PF_RGBA32UI: case PF_RGBA32I: case PF_RGBA32F: return 16;
    default: return 0;
    }
}

int mfcpu_format_class(uint32_t f) {
    switch (f) {
    case PF_R8UI: case PF_R16UI: case PF_RG8UI: case PF_R32UI: case PF_RG16UI: case PF_RGBA8UI:
    case PF_RGB10A2UI: case PF_RG32UI: case PF_RGBA16UI: case PF_RGBA32UI: case PF_S8: case PF_X32S8:
        return MFCPU_TEX_UINT;
    case PF_R8I: case PF_R16I: case PF_RG8I: case PF_R32I: case PF_RG16I: case PF_RGBA8I: case PF_RG32I:
    case PF_RGBA16I: case PF_RGBA32I:
        return MFCPU_TEX_INT;
    default:
        return mfcpu_format_bytes(f) ? MFCPU_TEX_FLOAT : -1;
    }
}

bool mfcpu_format_supported(uint32_t f) {
    return mfcpu_format_bytes(f) != 0;
}

/* Decode one texel at p. Float classes give float bits; missing channels are 0 (alpha 1). */
void mfcpu_decode(uint32_t f, const uint8_t *p, uint32_t o[4]) {
    float c[4] = {0, 0, 0, 1};
    uint32_t u32;
    uint16_t u16[4];
    switch (f) {
    case PF_A8: c[3] = unorm(p[0], 8); c[0] = c[1] = c[2] = 0; break;
    case PF_R8: c[0] = unorm(p[0], 8); break;
    case PF_R8_SRGB: srgb_init(); c[0] = srgb_lut[p[0]]; break;
    case PF_R8S: c[0] = snorm((int8_t)p[0], 8); break;
    case PF_R8UI: o[0] = p[0]; o[1] = o[2] = 0; o[3] = 1; return;
    case PF_R8I: o[0] = (uint32_t)(int32_t)(int8_t)p[0]; o[1] = o[2] = 0; o[3] = 1; return;
    case PF_S8: o[0] = p[0]; o[1] = o[2] = 0; o[3] = 1; return;
    case PF_RG8: c[0] = unorm(p[0], 8); c[1] = unorm(p[1], 8); break;
    case PF_RG8_SRGB: srgb_init(); c[0] = srgb_lut[p[0]]; c[1] = srgb_lut[p[1]]; break;
    case PF_RG8S: c[0] = snorm((int8_t)p[0], 8); c[1] = snorm((int8_t)p[1], 8); break;
    case PF_RG8UI: o[0] = p[0]; o[1] = p[1]; o[2] = 0; o[3] = 1; return;
    case PF_RG8I: o[0] = (uint32_t)(int8_t)p[0]; o[1] = (uint32_t)(int8_t)p[1]; o[2] = 0; o[3] = 1; return;
    case PF_R16: memcpy(u16, p, 2); c[0] = unorm(u16[0], 16); break;
    case PF_R16S: memcpy(u16, p, 2); c[0] = snorm((int16_t)u16[0], 16); break;
    case PF_R16UI: memcpy(u16, p, 2); o[0] = u16[0]; o[1] = o[2] = 0; o[3] = 1; return;
    case PF_R16I: memcpy(u16, p, 2); o[0] = (uint32_t)(int16_t)u16[0]; o[1] = o[2] = 0; o[3] = 1; return;
    case PF_R16F: memcpy(u16, p, 2); c[0] = mfcpu_half_to_float(u16[0]); break;
    case PF_D16: memcpy(u16, p, 2); c[0] = unorm(u16[0], 16); break;
    case PF_B5G6R5: memcpy(u16, p, 2); c[2] = unorm(u16[0] & 31, 5); c[1] = unorm(u16[0] >> 5 & 63, 6); c[0] = unorm(u16[0] >> 11, 5); break;
    case PF_A1BGR5: memcpy(u16, p, 2); c[3] = (float)(u16[0] >> 15); c[2] = unorm(u16[0] >> 10 & 31, 5); c[1] = unorm(u16[0] >> 5 & 31, 5); c[0] = unorm(u16[0] & 31, 5); break;
    case PF_ABGR4: memcpy(u16, p, 2); c[3] = unorm(u16[0] >> 12, 4); c[2] = unorm(u16[0] >> 8 & 15, 4); c[1] = unorm(u16[0] >> 4 & 15, 4); c[0] = unorm(u16[0] & 15, 4); break;
    case PF_BGR5A1: memcpy(u16, p, 2); c[2] = unorm(u16[0] & 31, 5); c[1] = unorm(u16[0] >> 5 & 31, 5); c[0] = unorm(u16[0] >> 10 & 31, 5); c[3] = (float)(u16[0] >> 15); break;
    case PF_R32UI: memcpy(&o[0], p, 4); o[1] = o[2] = 0; o[3] = 1; return;
    case PF_R32I: memcpy(&o[0], p, 4); o[1] = o[2] = 0; o[3] = 1; return;
    case PF_R32F: case PF_D32F: case PF_D32FS8: memcpy(&o[0], p, 4); o[1] = o[2] = 0; o[3] = bitsf(1.0f); return;
    case PF_X32S8: o[0] = p[4]; o[1] = o[2] = 0; o[3] = 1; return;
    case PF_D24S8: memcpy(&u32, p, 4); c[0] = unorm(u32 & 0xffffffu, 24); break;
    case PF_RG16: memcpy(u16, p, 4); c[0] = unorm(u16[0], 16); c[1] = unorm(u16[1], 16); break;
    case PF_RG16S: memcpy(u16, p, 4); c[0] = snorm((int16_t)u16[0], 16); c[1] = snorm((int16_t)u16[1], 16); break;
    case PF_RG16UI: memcpy(u16, p, 4); o[0] = u16[0]; o[1] = u16[1]; o[2] = 0; o[3] = 1; return;
    case PF_RG16I: memcpy(u16, p, 4); o[0] = (uint32_t)(int16_t)u16[0]; o[1] = (uint32_t)(int16_t)u16[1]; o[2] = 0; o[3] = 1; return;
    case PF_RG16F: memcpy(u16, p, 4); c[0] = mfcpu_half_to_float(u16[0]); c[1] = mfcpu_half_to_float(u16[1]); break;
    case PF_RGBA8: for (int i = 0; i < 4; i++) c[i] = unorm(p[i], 8); break;
    case PF_RGBA8_SRGB: srgb_init(); for (int i = 0; i < 3; i++) c[i] = srgb_lut[p[i]]; c[3] = unorm(p[3], 8); break;
    case PF_RGBA8S: for (int i = 0; i < 4; i++) c[i] = snorm((int8_t)p[i], 8); break;
    case PF_RGBA8UI: for (int i = 0; i < 4; i++) o[i] = p[i]; return;
    case PF_RGBA8I: for (int i = 0; i < 4; i++) o[i] = (uint32_t)(int8_t)p[i]; return;
    case PF_BGRA8: c[0] = unorm(p[2], 8); c[1] = unorm(p[1], 8); c[2] = unorm(p[0], 8); c[3] = unorm(p[3], 8); break;
    case PF_BGRA8_SRGB: srgb_init(); c[0] = srgb_lut[p[2]]; c[1] = srgb_lut[p[1]]; c[2] = srgb_lut[p[0]]; c[3] = unorm(p[3], 8); break;
    case PF_RGB10A2: memcpy(&u32, p, 4); c[0] = unorm(u32 & 1023, 10); c[1] = unorm(u32 >> 10 & 1023, 10); c[2] = unorm(u32 >> 20 & 1023, 10); c[3] = unorm(u32 >> 30, 2); break;
    case PF_BGR10A2: memcpy(&u32, p, 4); c[2] = unorm(u32 & 1023, 10); c[1] = unorm(u32 >> 10 & 1023, 10); c[0] = unorm(u32 >> 20 & 1023, 10); c[3] = unorm(u32 >> 30, 2); break;
    case PF_RGB10A2UI: memcpy(&u32, p, 4); o[0] = u32 & 1023; o[1] = u32 >> 10 & 1023; o[2] = u32 >> 20 & 1023; o[3] = u32 >> 30; return;
    case PF_RG11B10F: memcpy(&u32, p, 4); c[0] = uf11(u32 & 0x7ff, 6); c[1] = uf11(u32 >> 11 & 0x7ff, 6); c[2] = uf11(u32 >> 22, 5); break;
    case PF_RGB9E5F: {
        memcpy(&u32, p, 4);
        const int e = (int)(u32 >> 27) - 15 - 9;
        c[0] = ldexpf((float)(u32 & 511), e); c[1] = ldexpf((float)(u32 >> 9 & 511), e); c[2] = ldexpf((float)(u32 >> 18 & 511), e);
        break;
    }
    case PF_BGR10_XR: case PF_BGR10_XR_SRGB: memcpy(&u32, p, 4); c[2] = xr10(u32); c[1] = xr10(u32 >> 10); c[0] = xr10(u32 >> 20); break;
    case PF_BGRA10_XR: case PF_BGRA10_XR_SRGB: {
        uint64_t x;
        memcpy(&x, p, 8);
        c[2] = xr10((uint32_t)(x >> 6)); c[1] = xr10((uint32_t)(x >> 22)); c[0] = xr10((uint32_t)(x >> 38)); c[3] = xr10((uint32_t)(x >> 54));
        break;
    }
    case PF_RG32UI: case PF_RG32I: memcpy(o, p, 8); o[2] = 0; o[3] = 1; return;
    case PF_RG32F: memcpy(o, p, 8); o[2] = 0; o[3] = bitsf(1.0f); return;
    case PF_RGBA16: memcpy(u16, p, 8); for (int i = 0; i < 4; i++) c[i] = unorm(u16[i], 16); break;
    case PF_RGBA16S: memcpy(u16, p, 8); for (int i = 0; i < 4; i++) c[i] = snorm((int16_t)u16[i], 16); break;
    case PF_RGBA16UI: memcpy(u16, p, 8); for (int i = 0; i < 4; i++) o[i] = u16[i]; return;
    case PF_RGBA16I: memcpy(u16, p, 8); for (int i = 0; i < 4; i++) o[i] = (uint32_t)(int16_t)u16[i]; return;
    case PF_RGBA16F: memcpy(u16, p, 8); for (int i = 0; i < 4; i++) c[i] = mfcpu_half_to_float(u16[i]); break;
    case PF_RGBA32UI: case PF_RGBA32I: case PF_RGBA32F: memcpy(o, p, 16); return;
    default: break;
    }
    if (f == PF_BGR10_XR_SRGB || f == PF_BGRA10_XR_SRGB)
        for (int i = 0; i < 3; i++)
            c[i] = c[i] < 0.0f ? -srgb_to_linear(-c[i]) : srgb_to_linear(c[i]);
    for (int i = 0; i < 4; i++)
        o[i] = bitsf(c[i]);
}

/* Encode one texel at p from 32-bit float / int / uint bits. */
void mfcpu_encode(uint32_t f, uint8_t *p, const uint32_t in[4]) {
    float c[4];
    for (int i = 0; i < 4; i++)
        c[i] = fbits(in[i]);
    uint16_t u16[4];
    uint32_t u32;
    switch (f) {
    case PF_A8: p[0] = (uint8_t)to_unorm(c[3], 8); break;
    case PF_R8: p[0] = (uint8_t)to_unorm(c[0], 8); break;
    case PF_R8_SRGB: p[0] = (uint8_t)to_unorm(linear_to_srgb(c[0]), 8); break;
    case PF_R8S: p[0] = (uint8_t)to_snorm(c[0], 8); break;
    case PF_R8UI: case PF_R8I: case PF_S8: p[0] = (uint8_t)in[0]; break;
    case PF_RG8: p[0] = (uint8_t)to_unorm(c[0], 8); p[1] = (uint8_t)to_unorm(c[1], 8); break;
    case PF_RG8_SRGB: p[0] = (uint8_t)to_unorm(linear_to_srgb(c[0]), 8); p[1] = (uint8_t)to_unorm(linear_to_srgb(c[1]), 8); break;
    case PF_RG8S: p[0] = (uint8_t)to_snorm(c[0], 8); p[1] = (uint8_t)to_snorm(c[1], 8); break;
    case PF_RG8UI: case PF_RG8I: p[0] = (uint8_t)in[0]; p[1] = (uint8_t)in[1]; break;
    case PF_R16: case PF_D16: u16[0] = (uint16_t)to_unorm(c[0], 16); memcpy(p, u16, 2); break;
    case PF_R16S: u16[0] = (uint16_t)to_snorm(c[0], 16); memcpy(p, u16, 2); break;
    case PF_R16UI: case PF_R16I: u16[0] = (uint16_t)in[0]; memcpy(p, u16, 2); break;
    case PF_R16F: u16[0] = (uint16_t)mfcpu_float_to_half(c[0]); memcpy(p, u16, 2); break;
    case PF_B5G6R5: u16[0] = (uint16_t)(to_unorm(c[2], 5) | to_unorm(c[1], 6) << 5 | to_unorm(c[0], 5) << 11); memcpy(p, u16, 2); break;
    case PF_A1BGR5: u16[0] = (uint16_t)(to_unorm(c[0], 5) | to_unorm(c[1], 5) << 5 | to_unorm(c[2], 5) << 10 | to_unorm(c[3], 1) << 15); memcpy(p, u16, 2); break;
    case PF_ABGR4: u16[0] = (uint16_t)(to_unorm(c[0], 4) | to_unorm(c[1], 4) << 4 | to_unorm(c[2], 4) << 8 | to_unorm(c[3], 4) << 12); memcpy(p, u16, 2); break;
    case PF_BGR5A1: u16[0] = (uint16_t)(to_unorm(c[2], 5) | to_unorm(c[1], 5) << 5 | to_unorm(c[0], 5) << 10 | to_unorm(c[3], 1) << 15); memcpy(p, u16, 2); break;
    case PF_R32UI: case PF_R32I: case PF_R32F: case PF_D32F: memcpy(p, in, 4); break;
    case PF_D32FS8: memcpy(p, in, 4); break;
    case PF_X32S8: p[4] = (uint8_t)in[0]; break;
    case PF_D24S8: memcpy(&u32, p, 4); u32 = (u32 & 0xff000000u) | to_unorm(c[0], 24); memcpy(p, &u32, 4); break;
    case PF_RG16: u16[0] = (uint16_t)to_unorm(c[0], 16); u16[1] = (uint16_t)to_unorm(c[1], 16); memcpy(p, u16, 4); break;
    case PF_RG16S: u16[0] = (uint16_t)to_snorm(c[0], 16); u16[1] = (uint16_t)to_snorm(c[1], 16); memcpy(p, u16, 4); break;
    case PF_RG16UI: case PF_RG16I: u16[0] = (uint16_t)in[0]; u16[1] = (uint16_t)in[1]; memcpy(p, u16, 4); break;
    case PF_RG16F: u16[0] = (uint16_t)mfcpu_float_to_half(c[0]); u16[1] = (uint16_t)mfcpu_float_to_half(c[1]); memcpy(p, u16, 4); break;
    case PF_RGBA8: for (int i = 0; i < 4; i++) p[i] = (uint8_t)to_unorm(c[i], 8); break;
    case PF_RGBA8_SRGB: for (int i = 0; i < 3; i++) p[i] = (uint8_t)to_unorm(linear_to_srgb(c[i]), 8); p[3] = (uint8_t)to_unorm(c[3], 8); break;
    case PF_RGBA8S: for (int i = 0; i < 4; i++) p[i] = (uint8_t)to_snorm(c[i], 8); break;
    case PF_RGBA8UI: case PF_RGBA8I: for (int i = 0; i < 4; i++) p[i] = (uint8_t)in[i]; break;
    case PF_BGRA8: p[0] = (uint8_t)to_unorm(c[2], 8); p[1] = (uint8_t)to_unorm(c[1], 8); p[2] = (uint8_t)to_unorm(c[0], 8); p[3] = (uint8_t)to_unorm(c[3], 8); break;
    case PF_BGRA8_SRGB: p[0] = (uint8_t)to_unorm(linear_to_srgb(c[2]), 8); p[1] = (uint8_t)to_unorm(linear_to_srgb(c[1]), 8); p[2] = (uint8_t)to_unorm(linear_to_srgb(c[0]), 8); p[3] = (uint8_t)to_unorm(c[3], 8); break;
    case PF_RGB10A2: u32 = to_unorm(c[0], 10) | to_unorm(c[1], 10) << 10 | to_unorm(c[2], 10) << 20 | to_unorm(c[3], 2) << 30; memcpy(p, &u32, 4); break;
    case PF_BGR10A2: u32 = to_unorm(c[2], 10) | to_unorm(c[1], 10) << 10 | to_unorm(c[0], 10) << 20 | to_unorm(c[3], 2) << 30; memcpy(p, &u32, 4); break;
    case PF_RGB10A2UI: u32 = (in[0] & 1023) | (in[1] & 1023) << 10 | (in[2] & 1023) << 20 | (in[3] & 3) << 30; memcpy(p, &u32, 4); break;
    case PF_BGR10_XR: case PF_BGR10_XR_SRGB: {
        float s[3];
        for (int i = 0; i < 3; i++)
            s[i] = f == PF_BGR10_XR_SRGB ? (c[i] < 0 ? -linear_to_srgb(-c[i]) : linear_to_srgb(c[i])) : c[i];
        u32 = to_xr10(s[2]) | to_xr10(s[1]) << 10 | to_xr10(s[0]) << 20;
        memcpy(p, &u32, 4);
        break;
    }
    case PF_BGRA10_XR: case PF_BGRA10_XR_SRGB: {
        float s[3];
        for (int i = 0; i < 3; i++)
            s[i] = f == PF_BGRA10_XR_SRGB ? (c[i] < 0 ? -linear_to_srgb(-c[i]) : linear_to_srgb(c[i])) : c[i];
        const uint64_t x = (uint64_t)to_xr10(s[2]) << 6 | (uint64_t)to_xr10(s[1]) << 22 | (uint64_t)to_xr10(s[0]) << 38 |
                           (uint64_t)to_xr10(c[3]) << 54;
        memcpy(p, &x, 8);
        break;
    }
    case PF_RG32UI: case PF_RG32I: case PF_RG32F: memcpy(p, in, 8); break;
    case PF_RGBA16: for (int i = 0; i < 4; i++) u16[i] = (uint16_t)to_unorm(c[i], 16); memcpy(p, u16, 8); break;
    case PF_RGBA16S: for (int i = 0; i < 4; i++) u16[i] = (uint16_t)to_snorm(c[i], 16); memcpy(p, u16, 8); break;
    case PF_RGBA16UI: case PF_RGBA16I: for (int i = 0; i < 4; i++) u16[i] = (uint16_t)in[i]; memcpy(p, u16, 8); break;
    case PF_RGBA16F: for (int i = 0; i < 4; i++) u16[i] = (uint16_t)mfcpu_float_to_half(c[i]); memcpy(p, u16, 8); break;
    case PF_RGBA32UI: case PF_RGBA32I: case PF_RGBA32F: memcpy(p, in, 16); break;
    default: break;
    }
}

static const uint8_t *texel_ptr(const struct mfcpu_image *im, int x, int y, int z, unsigned level) {
    if (level >= (im->levels ? im->levels : 1u) || level >= MFCS_MAX_LEVELS) return NULL;
    const uint32_t w = im->width >> level ? im->width >> level : 1, h = im->height >> level ? im->height >> level : 1;
    const uint32_t images = im->kind == MFCS_TEX_3D ? (im->depth >> level ? im->depth >> level : 1)
                                                    : (im->layers ? im->layers : 1);
    if (x < 0 || y < 0 || z < 0 || (uint32_t)x >= w || (uint32_t)y >= h || (uint32_t)z >= images) return NULL;
    const uint8_t *base = level ? im->level_base[level] : im->base;
    const uint32_t pitch = level ? im->level_pitch[level] : im->pitch;
    if (!base) return NULL;
    return base + ((uint64_t)z * h + (uint32_t)y) * pitch + (uint64_t)(uint32_t)x * mfcpu_format_bytes(im->format);
}

void mfcpu_texel_read(const struct mfcpu_image *im, int x, int y, int z, unsigned level, uint32_t out[4]) {
    const uint8_t *p = texel_ptr(im, x, y, z, level);
    if (!p) {
        out[0] = out[1] = out[2] = out[3] = 0;
        return;
    }
    mfcpu_decode(im->format, p, out);
}

void mfcpu_texel_write(const struct mfcpu_image *im, int x, int y, int z, unsigned level, const uint32_t in[4]) {
    uint8_t *p = (uint8_t *)texel_ptr(im, x, y, z, level);
    if (p) mfcpu_encode(im->format, p, in);
}

void mfcpu_apply_swizzle(uint32_t swizzle, int cls, uint32_t v[4]) {
    if (!swizzle || swizzle == MFCS_SWIZZLE_IDENTITY) return;
    const uint32_t one = cls == MFCPU_TEX_FLOAT ? bitsf(1.0f) : 1u, in[4] = {v[0], v[1], v[2], v[3]};
    for (int i = 0; i < 4; i++) {
        const unsigned s = swizzle >> (8 * i) & 0xff;
        v[i] = s == 0 ? 0 : s == 1 ? one : s <= 5 ? in[s - 2] : in[i];
    }
}

/* Wrap an integer texel coordinate; -1 = outside (clamp to zero / border). */
static int wrap(int i, int size, unsigned mode) {
    switch (mode) {
    case MFCS_ADDR_REPEAT: { const int m = i % size; return m < 0 ? m + size : m; }
    case MFCS_ADDR_MIRROR_REPEAT: {
        const int period = 2 * size;
        int m = i % period;
        if (m < 0) m += period;
        return m < size ? m : period - 1 - m;
    }
    case MFCS_ADDR_MIRROR_CLAMP_EDGE: { int m = i < 0 ? -1 - i : i; return m >= size ? size - 1 : m; }
    case MFCS_ADDR_CLAMP_ZERO:
    case MFCS_ADDR_CLAMP_BORDER: return i < 0 || i >= size ? -1 : i;
    default: return i < 0 ? 0 : i >= size ? size - 1 : i;
    }
}

static void border(const struct mfcs_sampler *s, int cls, uint32_t o[4]) {
    const uint32_t one = cls == MFCPU_TEX_FLOAT ? bitsf(1.0f) : 1u;
    const bool clamp_zero = s->addr_s == MFCS_ADDR_CLAMP_ZERO || s->addr_t == MFCS_ADDR_CLAMP_ZERO;
    o[0] = o[1] = o[2] = 0;
    o[3] = 0;
    if (clamp_zero || s->border == MFCS_BORDER_TRANSPARENT_BLACK) return;
    o[3] = one;
    if (s->border == MFCS_BORDER_OPAQUE_WHITE) o[0] = o[1] = o[2] = one;
}

static void fetch(const struct mfcpu_image *im, const struct mfcs_sampler *s, int x, int y, int z, unsigned level,
                  int cls, uint32_t o[4]) {
    const int w = (int)(im->width >> level ? im->width >> level : 1), h = (int)(im->height >> level ? im->height >> level : 1);
    const int d = im->kind == MFCS_TEX_3D ? (int)(im->depth >> level ? im->depth >> level : 1) : 0;
    x = wrap(x, w, s->addr_s);
    y = wrap(y, h, s->addr_t);
    if (d) z = wrap(z, d, s->addr_r);
    if (x < 0 || y < 0 || z < 0) {
        border(s, cls, o);
        return;
    }
    mfcpu_texel_read(im, x, y, z, level, o);
}

/* A cube direction -> face (MTL order +x -x +y -y +z -z) and 2D coordinates in [0,1]. */
static unsigned cube_face(const float d[3], float *u, float *v) {
    const float ax = fabsf(d[0]), ay = fabsf(d[1]), az = fabsf(d[2]);
    float sc, tc, ma;
    unsigned face;
    if (ax >= ay && ax >= az) {
        face = d[0] >= 0 ? 0 : 1;
        ma = ax;
        sc = d[0] >= 0 ? -d[2] : d[2];
        tc = -d[1];
    } else if (ay >= az) {
        face = d[1] >= 0 ? 2 : 3;
        ma = ay;
        sc = d[0];
        tc = d[1] >= 0 ? d[2] : -d[2];
    } else {
        face = d[2] >= 0 ? 4 : 5;
        ma = az;
        sc = d[2] >= 0 ? d[0] : -d[0];
        tc = -d[1];
    }
    ma = ma > 0 ? ma : 1e-30f;
    *u = 0.5f * (sc / ma + 1.0f);
    *v = 0.5f * (tc / ma + 1.0f);
    return face;
}

static void sample_level(const struct mfcpu_image *im, const struct mfcs_sampler *s, const float coord[3], int layer,
                         unsigned level, bool linear, const int off[3], int gather, int cls, float out[4],
                         uint32_t raw[4]) {
    const float w = (float)(im->width >> level ? im->width >> level : 1);
    const float h = (float)(im->height >> level ? im->height >> level : 1);
    const float d = im->kind == MFCS_TEX_3D ? (float)(im->depth >> level ? im->depth >> level : 1) : 1.0f;
    const bool norm = s->normalized || !s->valid;
    float u = coord[0] * (norm ? w : 1.0f), v = coord[1] * (norm ? h : 1.0f), t = coord[2] * (norm ? d : 1.0f);
    const bool is3d = im->kind == MFCS_TEX_3D;
    if (!linear && gather < 0) {
        const int x = (int)floorf(u) + off[0], y = (int)floorf(v) + off[1];
        const int z = is3d ? (int)floorf(t) + off[2] : layer;
        fetch(im, s, x, y, z, level, cls, raw);
        for (int i = 0; i < 4; i++)
            out[i] = fbits(raw[i]);
        return;
    }
    u -= 0.5f;
    v -= 0.5f;
    const int x0 = (int)floorf(u) + off[0], y0 = (int)floorf(v) + off[1];
    const float fu = u - floorf(u), fv = v - floorf(v);
    uint32_t c[4][4];
    fetch(im, s, x0, y0, layer, level, cls, c[0]);
    fetch(im, s, x0 + 1, y0, layer, level, cls, c[1]);
    fetch(im, s, x0, y0 + 1, layer, level, cls, c[2]);
    fetch(im, s, x0 + 1, y0 + 1, layer, level, cls, c[3]);
    if (gather >= 0) {
        /* Metal's gather order: (0,1) (1,1) (1,0) (0,0) of the 2x2 footprint */
        raw[0] = c[2][gather];
        raw[1] = c[3][gather];
        raw[2] = c[1][gather];
        raw[3] = c[0][gather];
        for (int i = 0; i < 4; i++)
            out[i] = fbits(raw[i]);
        return;
    }
    for (int i = 0; i < 4; i++) {
        const float a = fbits(c[0][i]) * (1 - fu) + fbits(c[1][i]) * fu;
        const float b = fbits(c[2][i]) * (1 - fu) + fbits(c[3][i]) * fu;
        out[i] = a * (1 - fv) + b * fv;
    }
    if (is3d) {
        /* trilinear in z: blend with the next slice */
        const float tz = t - 0.5f;
        const int z0 = (int)floorf(tz);
        const float fz = tz - floorf(tz);
        float lo[4], hi[4];
        for (int pass = 0; pass < 2; pass++) {
            uint32_t q[4][4];
            const int z = z0 + pass + off[2];
            fetch(im, s, x0, y0, z, level, cls, q[0]);
            fetch(im, s, x0 + 1, y0, z, level, cls, q[1]);
            fetch(im, s, x0, y0 + 1, z, level, cls, q[2]);
            fetch(im, s, x0 + 1, y0 + 1, z, level, cls, q[3]);
            for (int i = 0; i < 4; i++) {
                const float a = fbits(q[0][i]) * (1 - fu) + fbits(q[1][i]) * fu;
                const float b = fbits(q[2][i]) * (1 - fu) + fbits(q[3][i]) * fu;
                (pass ? hi : lo)[i] = a * (1 - fv) + b * fv;
            }
        }
        for (int i = 0; i < 4; i++)
            out[i] = lo[i] * (1 - fz) + hi[i] * fz;
    }
}

static bool compare(unsigned fn, float ref, float texel) {
    switch (fn) {
    case 1: return ref < texel;
    case 2: return ref == texel;
    case 3: return ref <= texel;
    case 4: return ref > texel;
    case 5: return ref != texel;
    case 6: return ref >= texel;
    case 7: return true;
    default: return false;
    }
}

void mfcpu_sample(const struct mfcpu_image *im, const struct mfcs_sampler *s, const float coord_in[3], float array,
                  float lod, const int offset[3], int gather, float cmp_ref, bool shadow, uint32_t out[4]) {
    const int cls = mfcpu_format_class(im->format);
    if (!im->base || cls < 0) {
        out[0] = out[1] = out[2] = 0;
        out[3] = cls == MFCPU_TEX_FLOAT || cls < 0 ? bitsf(1.0f) : 1u;
        return;
    }
    static const struct mfcs_sampler nearest = {.valid = 1, .normalized = 1};
    if (!s || !s->valid) s = &nearest;
    float coord[3] = {coord_in[0], coord_in[1], coord_in[2]};
    int layer = 0;
    const unsigned layers = im->layers ? im->layers : 1;
    if (im->kind == MFCS_TEX_CUBE || im->kind == MFCS_TEX_CUBE_ARRAY) {
        const unsigned face = cube_face(coord_in, &coord[0], &coord[1]);
        const int cube = im->kind == MFCS_TEX_CUBE_ARRAY ? (int)lrintf(array) : 0;
        layer = cube * 6 + (int)face;
    } else if (im->kind == MFCS_TEX_1D_ARRAY || im->kind == MFCS_TEX_2D_ARRAY) {
        layer = (int)lrintf(array);
    }
    if (layer < 0) layer = 0;
    if ((unsigned)layer >= layers) layer = (int)layers - 1;
    if (im->kind == MFCS_TEX_1D || im->kind == MFCS_TEX_1D_ARRAY) coord[1] = 0.5f / (float)(im->height ? im->height : 1);
    const unsigned levels = im->levels ? im->levels : 1;
    if (s->lod_clamp) {
        if (lod < s->lod_min) lod = s->lod_min;
        if (lod > s->lod_max) lod = s->lod_max;
    }
    const bool mag = !(lod > 0.0f);
    const bool linear = gather < 0 && (mag ? s->mag_linear : s->min_linear);
    float lodc = lod < 0.0f ? 0.0f : lod;
    if (lodc > (float)(levels - 1)) lodc = (float)(levels - 1);
    unsigned level0 = 0, level1 = 0;
    float blend = 0.0f;
    if (s->mip == 1 && levels > 1) {
        level0 = level1 = (unsigned)lrintf(lodc);
    } else if (s->mip == 2 && levels > 1) {
        level0 = (unsigned)floorf(lodc);
        level1 = level0 + 1 < levels ? level0 + 1 : level0;
        blend = lodc - (float)level0;
    }
    float a[4], b[4];
    uint32_t raw[4];
    sample_level(im, s, coord, layer, level0, linear, offset, gather, cls, a, raw);
    if (shadow) {
        /* compare each texel before filtering would be PCF; one compare of the filtered depth is
         * the approximation used here */
        const float r = compare(s->compare, cmp_ref, a[0]) ? 1.0f : 0.0f;
        out[0] = out[1] = out[2] = out[3] = bitsf(r);
        return;
    }
    if (cls != MFCPU_TEX_FLOAT || gather >= 0) {
        memcpy(out, raw, 16);
        mfcpu_apply_swizzle(im->swizzle, cls, out);
        return;
    }
    if (level1 != level0 && blend > 0.0f) {
        sample_level(im, s, coord, layer, level1, linear, offset, gather, cls, b, raw);
        for (int i = 0; i < 4; i++)
            a[i] = a[i] * (1 - blend) + b[i] * blend;
    }
    for (int i = 0; i < 4; i++)
        out[i] = bitsf(a[i]);
    mfcpu_apply_swizzle(im->swizzle, cls, out);
}

void mfcpu_inline_sampler(uint64_t bits, struct mfcs_sampler *k) {
    static const uint8_t addr[8] = {MFCS_ADDR_CLAMP_ZERO,   MFCS_ADDR_CLAMP_EDGE,        MFCS_ADDR_REPEAT,
                                    MFCS_ADDR_MIRROR_REPEAT, MFCS_ADDR_CLAMP_BORDER, MFCS_ADDR_MIRROR_CLAMP_EDGE,
                                    MFCS_ADDR_CLAMP_EDGE,    MFCS_ADDR_CLAMP_EDGE};
    static const uint8_t cmp[16] = {0, 1, 3, 4, 6, 2, 5, 7, 0};
    memset(k, 0, sizeof(*k));
    k->valid = 1;
    k->addr_s = addr[bits & 7];
    k->addr_t = addr[(bits >> 3) & 7];
    k->addr_r = addr[(bits >> 6) & 7];
    k->mag_linear = (bits >> 9) & 1;
    k->min_linear = (bits >> 11) & 1;
    k->normalized = !((bits >> 15) & 1);
    k->border = (bits >> 56) & 3;
    k->compare = cmp[(bits >> 16) & 15];
    k->mip = (bits >> 13) & 3;
    k->max_aniso = (uint8_t)(((bits >> 20) & 15) + 1);
    k->lod_min = mfcpu_half_to_float((uint16_t)(bits >> 24));
    k->lod_max = mfcpu_half_to_float((uint16_t)(bits >> 40));
    k->lod_clamp = k->lod_min != 0.0f || k->lod_max < 65504.0f;
}
