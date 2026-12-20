/* ROCK 3A boot logo and progress bar in the XNU console RAM (geometry in bootlogo_rk3568.hpp).
 *
 * Access policy: only the serialized IOFindBSDRoot hook calls show()/advance(), before launchd and
 * before any client can open a framebuffer. XNU itself draws nothing there while it runs a graphics
 * console (v_display 1, malum_pack.py) with -noprogress: gc_enable(FALSE) and no vc_progress.
 * The alias is an ml_io_map (Device) mapping. XNU maps the same RAM non-cacheable as well
 * (initialize_screen: VM_WIMG_WCOMB or VM_WIMG_IO), so neither side holds dirty cache lines and
 * VOP2 fetches what the stores wrote once the final DSB completes. The mapping stays for the
 * kernel lifetime; it is never used after the hook returns. */
#include "bootlogo_rk3568.hpp"
#include "bootlogo_mask.h"
#include "display_rk3568.hpp"
#include "vma2_kpi.hpp"

namespace ravyn::bootlogo {
namespace {
using namespace display::rock3a;

constexpr Layout kLayout = layout(kWidth, kHeight, data::kWidth, data::kHeight);
static_assert(kLayout.valid);
static_assert(sizeof(data::kCoverage) == data::kWidth * data::kHeight);
constexpr size_t kMapBytes = (size_t{kStride} * kHeight + kHostPageSize - 1) & ~(kHostPageSize - 1);
static_assert(kMapBytes <= kReserve);

struct Console {
    volatile uint32_t *pixels;
    // Layout keeps x < kWidth and y < kHeight for every store.
    void store(uint32_t x, uint32_t y, uint32_t xrgb) const noexcept { pixels[y * (kStride / 4) + x] = xrgb; }
};

Console console{nullptr};
Progress progress{};

// Complete every console store before VOP2 fetches the next frame.
void publish() noexcept {
#if defined(__aarch64__)
    __asm__ volatile("dsb sy" ::: "memory");
#else
    __atomic_thread_fence(__ATOMIC_SEQ_CST);
#endif
}
} // namespace

bool show() noexcept {
    if (console.pixels) return true;
    PE_Video video{};
    auto *platform = kpi_IOService_getPlatform();
    if (!platform || kpi_IOPlatformExpert_getConsoleInfo(platform, &video) != kIOReturnSuccess ||
        !matches_console(video)) {
        klog("[ROCK3A-LOGO] console layout changed, no boot logo\n");
        return false;
    }
    if (video.v_display != 1) {
        klog("[ROCK3A-LOGO] text console (v_display=%lu), no boot logo\n", video.v_display);
        return false;
    }
    const uintptr_t va = kpi_ml_io_map(kFramebuffer, kMapBytes);
    if (!va) {
        klog("[ROCK3A-LOGO] console mapping failed\n");
        return false;
    }
    console.pixels = reinterpret_cast<volatile uint32_t *>(va);
    const uint64_t start = now_usec();
    draw_logo(console, kLayout, data::kCoverage, data::kWidth, data::kHeight);
    const auto span = progress.advance(Stage::kDisplay);
    draw_bar(console, kLayout, 0, kBarWidth, span.to);
    publish();
    klog("[ROCK3A-LOGO] logo %ux%u at %u,%u, bar %u/%u px, %llu us\n", data::kWidth, data::kHeight,
         kLayout.logo_x, kLayout.logo_y, span.to, kBarWidth, now_usec() - start);
    return true;
}

void advance(Stage stage) noexcept {
    if (!console.pixels) return;
    const auto span = progress.advance(stage);
    if (span.from == span.to) return;
    draw_bar(console, kLayout, span.from, span.to, span.to);
    publish();
    klog("[ROCK3A-LOGO] stage %u: bar %u/%u px\n", static_cast<unsigned>(stage), span.to, kBarWidth);
}

} // namespace ravyn::bootlogo
