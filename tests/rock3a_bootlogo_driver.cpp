// Boot logo placement and progress bar against a host copy of the 1080p console RAM.
// Built by test_rock3a_display.test_boot_logo with the synthetic KPI and logo headers.
#include "vma2_kpi.hpp"
#include "bootlogo_mask.h"
#include "rock3a/bootlogo_rk3568.hpp"
#include "rock3a/display_rk3568.hpp"
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <vector>

#define CHECK(x) do { if (!(x)) { std::fprintf(stderr, "%d: %s\n", __LINE__, #x); std::abort(); } } while (0)
using namespace ravyn;
using namespace ravyn::bootlogo;
namespace {
constexpr uint32_t kW = display::rock3a::kWidth, kH = display::rock3a::kHeight;
constexpr uint32_t kSentinel = 0xdeadbeefu;
enum class Console { Graphics, Text, Foreign, MapFails } console_kind;
std::vector<uint32_t> ram;
unsigned maps;

uint32_t at(uint32_t x, uint32_t y) { return ram[size_t{y} * (display::rock3a::kStride / 4) + x]; }

bool in_box(uint32_t x, uint32_t y, uint32_t bx, uint32_t by, uint32_t bw, uint32_t bh) {
    return x >= bx && x < bx + bw && y >= by && y < by + bh;
}

// Every pixel outside the logo and bar boxes is untouched; the logo box holds the mask in grey.
void check_logo(const Layout &l) {
    for (uint32_t y = 0; y < kH; ++y) {
        for (uint32_t x = 0; x < kW; ++x) {
            if (in_box(x, y, l.logo_x, l.logo_y, data::kWidth, data::kHeight)) {
                const uint8_t c = data::kCoverage[(y - l.logo_y) * data::kWidth + (x - l.logo_x)];
                CHECK(at(x, y) == grey(c));
            } else if (!in_box(x, y, l.bar_x, l.bar_y, kBarWidth, kBarHeight)) {
                CHECK(at(x, y) == kSentinel);
            }
        }
    }
}

void check_bar(const Layout &l, uint32_t filled) {
    for (uint32_t y = 0; y < kBarHeight; ++y) {
        for (uint32_t x = 0; x < kBarWidth; ++x) {
            const uint32_t want = bar_corner(x, y) ? kBlack : x < filled ? kFill : kTrack;
            CHECK(at(l.bar_x + x, l.bar_y + y) == want);
        }
    }
}

struct Grid {
    uint32_t w, h;
    std::vector<uint32_t> px;
    void store(uint32_t x, uint32_t y, uint32_t v) {
        CHECK(x < w && y < h);
        px[size_t{y} * w + x] = v;
    }
};

void pure() {
    constexpr Layout l = layout(1920, 1080, 152, 186);
    static_assert(l.valid && l.logo_x == 884 && l.logo_y == 447 && l.bar_x == 800 && l.bar_y == 729);
    CHECK(!layout(1920, 1080, 0, 186).valid);
    CHECK(!layout(100, 1080, 152, 186).valid);                     // logo wider than the screen
    CHECK(!layout(300, 1080, 152, 186).valid);                     // bar wider than the screen
    CHECK(!layout(1920, 186 + kBarGap + kBarHeight - 1, 152, 186).valid);
    // The logo stays centred, so the bar needs its column below the centre line: 389 rows here.
    uint32_t rows = 186;
    while (!layout(kBarWidth, rows, 152, 186).valid) ++rows;
    CHECK(rows == 389);
    const Layout tight = layout(kBarWidth, rows, 152, 186);
    CHECK(tight.logo_x == 84 && tight.logo_y == 101 && tight.bar_x == 0 && tight.bar_y + kBarHeight == rows);
    // The tightest valid layout only addresses the screen (Grid::store checks every write).
    Grid g{kBarWidth, rows, {}};
    g.px.assign(size_t{g.w} * g.h, kSentinel);
    std::vector<uint8_t> cov(152 * 186, 255);
    draw_logo(g, tight, cov.data(), 152, 186);
    draw_bar(g, tight, 0, kBarWidth + 50, kBarWidth);

    CHECK(fill_width(0) == 0 && fill_width(1000) == kBarWidth && fill_width(5000) == kBarWidth);
    CHECK(permille(Stage::kDisplay) < permille(Stage::kDrivers) && permille(Stage::kDrivers) < permille(Stage::kRoot) &&
          permille(Stage::kRoot) < permille(Stage::kUsb) && permille(Stage::kUsb) < 1000);
    Progress p;
    auto s = p.advance(Stage::kDrivers);
    CHECK(s.from == 0 && s.to == 128 && p.filled == 128);
    s = p.advance(Stage::kDisplay);  // never moves back
    CHECK(s.from == s.to && p.filled == 128);
    s = p.advance(Stage::kDrivers);
    CHECK(s.from == s.to);
    s = p.advance(Stage::kUsb);
    CHECK(s.from == 128 && s.to == 208);
}

void boot(Console kind) {
    console_kind = kind;
    ram.assign(display::rock3a::kReserve / 4, kSentinel);
    const bool graphics = kind == Console::Graphics;
    CHECK(show() == graphics);
    CHECK(maps == (kind == Console::Graphics || kind == Console::MapFails ? 1u : 0u));
    if (!graphics) {
        advance(Stage::kUsb);
        for (uint32_t v : ram) CHECK(v == kSentinel);
        return;
    }
    constexpr Layout l = layout(kW, kH, data::kWidth, data::kHeight);
    check_logo(l);
    check_bar(l, fill_width(permille(Stage::kDisplay)));
    CHECK(show());  // already shown: no second mapping, nothing redrawn
    CHECK(maps == 1);
    uint32_t expected = fill_width(permille(Stage::kDisplay));
    for (Stage stage : {Stage::kDrivers, Stage::kRoot, Stage::kRoot, Stage::kDisplay, Stage::kUsb}) {
        advance(stage);
        if (fill_width(permille(stage)) > expected) expected = fill_width(permille(stage));
        check_bar(l, expected);
    }
    CHECK(expected == 208);
    check_logo(l);
}
} // namespace

extern "C" {
void ravyn_darwin_iolog_tramp(const char *, const uint64_t *, size_t) {}
void ravyn_mlog_klog(const char *, const uint64_t *, size_t) {}
IOService *kpi_IOService_getPlatform() { return reinterpret_cast<IOService *>(&ram); }
IOReturn kpi_IOPlatformExpert_getConsoleInfo(IOService *, PE_Video *v) {
    v->v_baseAddr = 0xef800000 | 1;  // XNU's physical-address tag
    v->v_width = kW;
    v->v_height = kH;
    v->v_rowBytes = console_kind == Console::Foreign ? 4096 : display::rock3a::kStride;
    v->v_depth = 32;
    v->v_display = console_kind == Console::Text ? 0 : 1;
    return kIOReturnSuccess;
}
uintptr_t kpi_ml_io_map(uint64_t pa, uint64_t size) {
    ++maps;
    CHECK(pa == display::rock3a::kFramebuffer && size >= uint64_t{display::rock3a::kStride} * kH &&
          size <= ram.size() * 4 && size % kHostPageSize == 0);
    return console_kind == Console::MapFails ? 0 : reinterpret_cast<uintptr_t>(ram.data());
}
void kpi_clock_get_uptime(uint64_t *t) { *t = 0; }
void kpi_absolutetime_to_nanoseconds(uint64_t t, uint64_t *ns) { *ns = t; }
}

int main(int argc, char **argv) {
    CHECK(argc == 2);
    const char *mode = argv[1];
    if (!std::strcmp(mode, "pure")) pure();
    else if (!std::strcmp(mode, "graphics")) boot(Console::Graphics);
    else if (!std::strcmp(mode, "text")) boot(Console::Text);
    else if (!std::strcmp(mode, "foreign")) boot(Console::Foreign);
    else if (!std::strcmp(mode, "map-fails")) boot(Console::MapFails);
    else CHECK(!"unknown mode");
}
