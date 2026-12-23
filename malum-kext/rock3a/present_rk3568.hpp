#pragma once
#include "display_scanout.hpp"
#include "display_swap.hpp"
#include "vop2_rk3568.hpp"

namespace ravyn::display::rock3a::present {
using namespace rk3568_vo;
inline constexpr uint32_t bytes = kStride * kHeight;
inline constexpr uint32_t bgra = 0x42475241u;
// 'RGhA': the RGBA16Float "CA Framebuffer" WindowServer composites into on the ROCK 3A.
inline constexpr uint32_t rgha = 0x52476841u;
inline constexpr uint32_t record_bytes = 0x6e0;
// 26C62 (macOS 27.3) sends 0x830 bytes: the same fields 0x40 bytes later, and the update/disable masks may
// carry bit 31. Returns the word offset of the 26B131 layout inside the record, or -1 for an unknown size.
inline constexpr uint32_t record_bytes_26c62 = 0x830;
inline constexpr uint32_t mask_flag = 0x80000000u;
constexpr int record_shift(uint32_t size) noexcept {
    return size == record_bytes ? 0 : size == record_bytes_26c62 ? 0x40 / 4 : -1;
}

// WindowServer stores gamma-encoded extended sRGB in RGBA16Float (see the RGBA16F read in
// malum-metal/compositor/mfws.c): clamp to [0,1] and round to 8 bits, with no transfer step.
// Integer arithmetic only, because kernel code does not use the FPU. NaN gives 0, like a saturate.
constexpr uint32_t unorm8(uint16_t half) noexcept {
    if ((half & 0x8000u) || half > 0x7c00u) return 0;
    if (half >= 0x3c00u) return 255;
    const uint32_t exponent = half >> 10, mantissa = half & 0x3ffu;
    const uint32_t shift = exponent ? 25u - exponent : 24u;
    return ((exponent ? 1024u + mantissa : mantissa) * 255u + (1u << (shift - 1u))) >> shift;
}
static_assert(unorm8(0x3800) == 128 && unorm8(0x3bff) == 255 && unorm8(0x2c00) == 16 && unorm8(0x0001) == 0);

// unorm8 for every half below 1.0; 15 KiB, so the frame loop does one L1 load per channel.
struct HalfTable {
    uint8_t value[0x3c00];
};
inline constexpr HalfTable half_table = [] {
    HalfTable t{};
    for (uint32_t h = 0; h < 0x3c00u; ++h)
        t.value[h] = uint8_t(unorm8(uint16_t(h)));
    return t;
}();
constexpr uint32_t fast_unorm8(uint32_t half) noexcept {
    return half < 0x3c00u ? half_table.value[half] : half <= 0x7c00u ? 255u : 0u;
}

// One opaque BGRA8 frame from an RGBA16Float image of exactly the frame's size. One 64-bit
// load per pixel: on an uncached mapping every load is a full DRAM round trip.
inline bool half_frame(scanout::Image image, uint32_t *frame) noexcept {
    if (!image.pixels || !frame || image.width != kWidth || image.height != kHeight ||
        uint64_t(image.width) * 8u > image.pitch || uint64_t(image.pitch) * image.height > image.bytes ||
        ((reinterpret_cast<uintptr_t>(image.pixels) | image.pitch) & 7u))
        return false;
    for (uint32_t y = 0; y < kHeight; ++y) {
        const auto *in = reinterpret_cast<const uint64_t *>(image.pixels + uint64_t(y) * image.pitch);
        auto *out = frame + y * kWidth;
        for (uint32_t x = 0; x < kWidth; ++x) {
            const uint64_t p = in[x];
            out[x] = 0xff000000u | fast_unorm8(uint32_t(p) & 0xffffu) << 16 |
                     fast_unorm8(uint32_t(p >> 16) & 0xffffu) << 8 | fast_unorm8(uint32_t(p >> 32) & 0xffffu);
        }
    }
    return true;
}

inline constexpr uint32_t side = cursor::source_side;

// Only the 26B131 single-output, linear BGRA desktop and cursor subset. Never
// reinterpret the older SoftwareFrame layout as a routed swap or vice versa.
struct Request {
    uint32_t ticket, desktop;
    bool cursor_changed;
    cursor::Update pointer;
};

inline bool decode(const void *data, uint32_t size, Request &out) noexcept {
    const int shift = record_shift(size);
    if (!data || shift < 0 || (reinterpret_cast<uintptr_t>(data) & 3u)) return false;
    const auto *r = static_cast<const uint32_t *>(data) + shift;
    const uint32_t updates = r[0x14c / 4] & ~mask_flag, disabled = r[0x150 / 4] & ~mask_flag;
    // Layers beyond the desktop and cursor are only accepted when they are disabled.
    if (!updates || (updates & ~disabled & ~3u) || (updates & disabled & 1u)) return false;
    Request next{r[0x98 / 4], 0, bool(updates & cursor::mask), {}};
    if (updates & 1u) {
        next.desktop = r[0x9c / 4];
        if (!next.desktop) return false;
        // No scaling, panning or partial updates. Empty rects mean full frame.
        constexpr unsigned offsets[] = {0xacu, 0x10cu};
        for (unsigned offset : offsets) {
            const auto *rect = r + offset / 4;
            if (rect[0] || rect[1] || ((rect[2] || rect[3]) && (rect[2] != kWidth || rect[3] != kHeight)))
                return false;
        }
    }
    if (next.cursor_changed && !(disabled & cursor::mask)) {
        next.pointer = cursor::Update::read(r);
        if (!next.pointer.surface) return false;
    }
    if (!next.ticket) return false;
    out = next;
    return true;
}

// 26B131 returns 64-bit dimensions/stride. Validate before narrowing to Canvas fields.
struct Layout {
    uint64_t width, height, pitch, allocation, descriptor;
    uint32_t format, element, planes;
    bool valid(bool pointer) const noexcept {
        // The cursor stays BGRA8; only the desktop may be RGBA16Float.
        const uint32_t size = format == bgra ? 4u : format == rgha && !pointer ? 8u : 0u;
        if (!size || element != size || planes || !width || !height || pitch % size) return false;
        if (pointer ? (width > side || height > side) : (width != kWidth || height != kHeight)) return false;
        return pitch >= width * size && pitch <= 16384 && pitch * height <= allocation &&
               allocation <= descriptor && descriptor <= (32u << 20);
    }
};

// IOMemoryDescriptor::map options for a surface: a client's desktop and pointer are read through a
// read-only write-back alias (kIOMapReadOnly | kIOMapCopybackCache) that Source::map cleans and
// invalidates first; the boot self-test writes its own surfaces through the default mapping.
constexpr uint32_t map_options(bool client) noexcept {
    return client ? 0x1000u | 0x300u : 0u;
}

// Private scratch, not kernel stack. Save the unmodified pixels under the cursor so
// a cursor-only update can restore them without retaining a client's IOSurface.
struct Composer {
    uint32_t bitmap[side * side];
    uint32_t under[side * side];
    scanout::Rect rect;
    bool has_frame;

    void blend(uint32_t *frame, bool restore) noexcept {
        for (int32_t y = 0; y < rect.height; ++y) {
            const int64_t dy = int64_t(rect.y) + y;
            if (dy < 0 || dy >= kHeight) continue;
            for (int32_t x = 0; x < rect.width; ++x) {
                const int64_t dx = int64_t(rect.x) + x;
                if (dx < 0 || dx >= kWidth) continue;
                auto &pixel = frame[dy * kWidth + dx];
                const unsigned index = y * side + x;
                if (restore)
                    pixel = under[index];
                else {
                    under[index] = pixel;
                    pixel = scanout::over(bitmap[index], pixel);
                }
            }
        }
    }

    bool compose(const Request &r, scanout::Image desktop, uint32_t desktop_format, scanout::Image pointer,
                 const uint32_t *front, uint32_t *back) noexcept {
        if (!back || front == back || (!r.desktop && (!has_frame || !front))) return false;
        const auto &p = r.pointer;
        if (r.cursor_changed && p.surface &&
            (!p.accepts(pointer, bgra) || p.destination.width > int32_t(side) ||
             p.destination.height > int32_t(side)))
            return false;
        if (r.desktop) {
            if (desktop.width != kWidth || desktop.height != kHeight) return false;
            if (desktop_format == rgha) {
                if (!half_frame(desktop, back)) return false;
            } else {
                const scanout::Rect full{0, 0, kWidth, kHeight};
                scanout::Canvas dst{reinterpret_cast<uint8_t *>(back), kWidth, kHeight, kStride};
                if (desktop_format != bgra || !dst.draw(desktop, full, full, true)) return false;
            }
        } else {
            scanout::opaque_row(back, front, kWidth * kHeight);
            blend(back, true);
        }
        if (r.cursor_changed) {
            if (p.surface) {
                // Resample premultiplied BGRA, preserving alpha until the final blend.
                for (int y = 0; y < p.destination.height; ++y) {
                    const unsigned sy = p.source.y + y * p.source.height / p.destination.height;
                    const auto *row =
                        reinterpret_cast<const uint32_t *>(pointer.pixels + uint64_t(sy) * pointer.pitch);
                    for (int x = 0; x < p.destination.width; ++x)
                        bitmap[y * side + x] = row[p.source.x + x * p.source.width / p.destination.width];
                }
            }
            rect = p.surface ? p.destination : scanout::Rect{};
        }
        blend(back, false);
        has_frame = true;
        return true;
    }
};

// Smart0 reads an entire linear 1080p surface. Never truncate a high DMA address,
// overlap the reserved console, or reuse a possibly live buffer after a timeout.
constexpr bool dma_range(uint64_t pa, uint64_t capacity) noexcept {
    return pa >= kXnuDramBase && !(pa & 0x3fffu) && pa < kFramebuffer && capacity >= bytes &&
           capacity <= kFramebuffer - pa;
}

template <class Regs> bool owns(const Regs &vop, uint32_t address) noexcept {
    using namespace vop2;
    return vop.rd32(kVersion) == 0x40158023 && !(vop.rd32(kCfg) & 7) && direct_dma(vop) &&
           (vop.rd32(kIfEn) & 0xc02) == kHdmi && !(vop.rd32(kVp0) & kStandby) &&
           (vop.rd32(kRegion) & 0x1503f) == 1 && vop.rd32(kSmart + 0x14) == address &&
           vop.rd32(kSmart + 0x1c) == kStride / 4 && vop.rd32(kSmart + 0x20) == kImage &&
           vop.rd32(kSmart + 0x24) == kImage && (vop.rd32(0x604) & 0xffffff) == kLayers;
}

struct Output {
    uint32_t pa[2];
    int front = -1;
    bool fault = false;
    uint32_t address() const noexcept { return front < 0 ? kFramebuffer : pa[front]; }
    unsigned next() const noexcept { return front == 0 ? 1u : 0u; }

    template <class Regs, class Clock>
    bool flip(const Regs &vop, Clock &clock, bool console = false) noexcept {
        using namespace vop2;
        if (fault || !owns(vop, address())) return false;
        const int index = console ? -1 : int(next());
        const uint32_t dest = console ? kFramebuffer : pa[index];
        if (!console && (!dma_range(dest, bytes) || dest == address())) return false;
        vop.wr32(kSmart + 0x14, dest);
        vop.wr32(kCfg, kCommit);
        if (!frame(vop, clock) || !owns(vop, dest)) {
            fault = true;
            return false;
        }
        front = index;
        return true;
    }
};
} // namespace ravyn::display::rock3a::present
