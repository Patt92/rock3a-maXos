#pragma once
#include "pixels.h"

// One retained destination and one optional disjoint CPU source; commands
// snapshot descriptor values, not the contents of the retained source texture.
typedef struct {
    uint8_t *data;
    size_t w, h, pitch, len;
} R3Image;

enum { R3Fresh, R3Clearing, R3Cleared, R3Copying, R3Copied };
enum { R3NotEnqueued = 0, R3Committed = 2, R3Scheduled = 3, R3Completed = 4, R3Error = 5 };
typedef struct {
    unsigned phase, status;
    R3Image dst, src;
    uint32_t color;
    size_t sx, sy, w, h, dx, dy;
} R3Pass;

static inline bool r3_region(R3Image t, size_t x, size_t y, size_t w, size_t h) {
    return t.data && !((uintptr_t)t.data & 3) && t.w && t.w <= 4096 && t.h && t.h <= 4096 &&
           t.pitch >= t.w * 4 && !(t.pitch & 3) && t.pitch <= t.len / t.h && w && w <= t.w && h && h <= t.h &&
           x <= t.w - w && y <= t.h - h;
}

static inline unsigned r3_unorm(double v) {
    return v <= 0 ? 0 : v >= 1 ? 255 : (unsigned)(255 * v + 0.5);
}
static inline bool r3_clear(R3Pass *p, R3Image dst, double r, double g, double b, double a) {
    if (p->phase != R3Fresh || p->status || !r3_region(dst, 0, 0, dst.w, dst.h) || !__builtin_isfinite(r) ||
        !__builtin_isfinite(g) || !__builtin_isfinite(b) || !__builtin_isfinite(a))
        return false;
    p->dst = dst;
    p->color = malum_bgra(r3_unorm(b), r3_unorm(g), r3_unorm(r), r3_unorm(a));
    p->phase = R3Clearing;
    return true;
}
static inline bool r3_begin_copy(R3Pass *p) {
    if (p->phase != R3Cleared || p->status) return false;
    p->phase = R3Copying;
    return true;
}
static inline bool r3_copy(R3Pass *p, R3Image src, size_t sx, size_t sy, size_t w, size_t h, size_t dx,
                           size_t dy) {
    if (p->phase != R3Copying || p->status || p->src.data || src.data == p->dst.data ||
        !r3_region(src, sx, sy, w, h) || !r3_region(p->dst, dx, dy, w, h))
        return false;
    p->src = src;
    p->sx = sx;
    p->sy = sy;
    p->w = w;
    p->h = h;
    p->dx = dx;
    p->dy = dy;
    return true;
}
static inline bool r3_end(R3Pass *p) {
    if (p->status) return false;
    if (p->phase == R3Clearing)
        p->phase = R3Cleared;
    else if (p->phase == R3Copying && p->src.data)
        p->phase = R3Copied;
    else
        return false;
    return true;
}
static inline bool r3_ready(const R3Pass *p) {
    return !p->status && (p->phase == R3Cleared || p->phase == R3Copied);
}
// Caller holds the destination IOSurface lock until completion or error.
static inline void r3_execute(R3Pass *p) {
    p->status = R3Scheduled;
    for (size_t y = 0; y < p->dst.h; y++) {
        uint32_t *row = (uint32_t *)(p->dst.data + y * p->dst.pitch);
        for (size_t x = 0; x < p->dst.w; x++)
            row[x] = p->color;
    }
    if (p->phase == R3Copied)
        for (size_t y = 0; y < p->h; y++)
            memcpy(p->dst.data + (p->dy + y) * p->dst.pitch + p->dx * 4,
                   p->src.data + (p->sy + y) * p->src.pitch + p->sx * 4, p->w * 4);
}
