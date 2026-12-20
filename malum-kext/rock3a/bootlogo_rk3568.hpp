#pragma once
/* ROCK 3A boot screen: a white logo centred on black and a progress bar below it. Pure geometry
 * and drawing over any sink with store(x, y, xrgb), so tests/rock3a_bootlogo_driver.cpp can run it
 * on a host array. Integer only: the kext is built with -mgeneral-regs-only. */

#include <stdint.h>

namespace ravyn::bootlogo {

/* Boot-thread milestones in malum_rock3a_entry.cpp, in boot order. The fill fractions are fixed
 * positions, not time estimates; nothing after the IOFindBSDRoot hook reports progress, so the bar
 * stops at kUsb until WindowServer takes the display. */
enum class Stage : uint8_t { kDisplay, kDrivers, kRoot, kUsb };

constexpr uint32_t permille(Stage stage) noexcept {
    switch (stage) {
    case Stage::kDisplay:
        return 150;
    case Stage::kDrivers:
        return 400;
    case Stage::kRoot:
        return 550;
    case Stage::kUsb:
        return 650;
    }
    return 0;
}

inline constexpr uint32_t kBarWidth = 320, kBarHeight = 6, kBarGap = 96;
inline constexpr uint32_t kBlack = 0x000000u, kTrack = 0x3c3c3cu, kFill = 0xffffffu;

struct Layout {
    uint32_t logo_x, logo_y, bar_x, bar_y;
    bool valid;
};

/* The logo is centred on the screen; the bar sits kBarGap below it, also centred. Invalid when
 * either does not fit (the result must never address outside the screen). */
constexpr Layout layout(uint32_t screen_w, uint32_t screen_h, uint32_t logo_w, uint32_t logo_h) noexcept {
    const uint64_t column = uint64_t{logo_h} + kBarGap + kBarHeight;
    if (!logo_w || !logo_h || logo_w > screen_w || kBarWidth > screen_w || column > screen_h)
        return {0, 0, 0, 0, false};
    const uint32_t logo_y = (screen_h - logo_h) / 2;
    if (logo_y + column > screen_h) return {0, 0, 0, 0, false};
    return {(screen_w - logo_w) / 2, logo_y, (screen_w - kBarWidth) / 2, logo_y + logo_h + kBarGap, true};
}

constexpr uint32_t fill_width(uint32_t permille_done) noexcept {
    return kBarWidth * (permille_done < 1000 ? permille_done : 1000) / 1000;
}

constexpr uint32_t grey(uint8_t coverage) noexcept {
    return uint32_t{coverage} * 0x010101u;
}

/* Square bar with its four corner pixels left black: a cheap round end at 6 px height. */
constexpr bool bar_corner(uint32_t x, uint32_t y) noexcept {
    return (x == 0 || x + 1 == kBarWidth) && (y == 0 || y + 1 == kBarHeight);
}

constexpr uint32_t bar_pixel(uint32_t x, uint32_t y, uint32_t filled) noexcept {
    if (bar_corner(x, y)) return kBlack;
    return x < filled ? kFill : kTrack;
}

// Writes every pixel of the logo box, so the result does not depend on earlier contents.
template <typename Sink>
void draw_logo(Sink &sink, const Layout &l, const uint8_t *coverage, uint32_t w, uint32_t h) noexcept {
    for (uint32_t y = 0; y < h; ++y)
        for (uint32_t x = 0; x < w; ++x)
            sink.store(l.logo_x + x, l.logo_y + y, grey(coverage[y * w + x]));
}

// Repaints columns [from, to) of the bar for a fill width of `filled`.
template <typename Sink>
void draw_bar(Sink &sink, const Layout &l, uint32_t from, uint32_t to, uint32_t filled) noexcept {
    if (to > kBarWidth) to = kBarWidth;
    for (uint32_t y = 0; y < kBarHeight; ++y)
        for (uint32_t x = from; x < to; ++x)
            sink.store(l.bar_x + x, l.bar_y + y, bar_pixel(x, y, filled));
}

/* Monotonic: a stage at or below the current fill changes nothing. */
struct Progress {
    uint32_t filled = 0;

    // Returns the newly filled column range [from, to); empty when nothing advances.
    struct Span {
        uint32_t from, to;
    };
    Span advance(Stage stage) noexcept {
        const uint32_t target = fill_width(permille(stage));
        if (target <= filled) return {filled, filled};
        const Span span{filled, target};
        filled = target;
        return span;
    }
};

/* Kernel side (bootlogo_rk3568.cpp). Serialized ROCK 3A boot hook only, after
 * display::register_display succeeded. show() draws the logo and the kDisplay fill and returns
 * false (drawing nothing) unless XNU runs a graphics console on the expected framebuffer; then
 * advance() is a no-op. */
bool show() noexcept;
void advance(Stage stage) noexcept;

} // namespace ravyn::bootlogo
