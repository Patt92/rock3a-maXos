#include "display_rk3568.hpp"
#include "vma2_kpi.hpp"

namespace ravyn::display {

bool register_display() noexcept {
    using namespace rk3568_vo;
    PE_Video console{};
    auto *platform = kpi_IOService_getPlatform();
    if (!platform || kpi_IOPlatformExpert_getConsoleInfo(platform, &console) != kIOReturnSuccess ||
        !rock3a::matches_console(console)) {
        klog("[ROCK3A-DISPLAY] missing or incompatible boot console pa=0x%lx %lux%lu stride=%lu depth=%lu\n",
             console.v_baseAddr, console.v_width, console.v_height, console.v_rowBytes, console.v_depth);
        return false;
    }

    // ml_io_map mappings live for the kernel lifetime. MmioRegion supplies aligned
    // word accesses with load/store barriers. Do not alias or write the console RAM:
    // its producer must use a DMA-visible mapping (or clean its own cached writes).
    MmioRegion cru, pmucru, pmu, vop, tx;
    if (!cru.map(kCruPa, kBlockSize) || !pmucru.map(kPmuCruPa, kBlockSize) || !pmu.map(kPmuPa, kBlockSize) ||
        !vop.map(vop2::kPa, vop2::kSize) || !tx.map(hdmi::kPa, hdmi::kSize)) {
        klog("[ROCK3A-DISPLAY] VO register mapping failed\n");
        return false;
    }
    struct BootClock {
        uint64_t now_us() const noexcept { return now_usec(); }
        void delay_us(uint32_t us) const noexcept { kpi_IODelay(us); }
    } clock;
    if (const char *failure = rock3a::bring_up(cru, pmucru, pmu, vop, tx, clock)) {
        if (failure == rock3a::kNoHpd) {
            const hdmi::Tx<MmioRegion> io{tx};
            klog("[ROCK3A-DISPLAY] %s (PHY_CONF0=0x%02x PHY_STAT0=0x%02x)\n", failure, io.read(hdmi::kPhyConf),
                 io.read(hdmi::kPhyStatus));
        } else {
            klog("[ROCK3A-DISPLAY] %s\n", failure);
        }
        return false;
    }
    klog("[ROCK3A-DISPLAY] VP0 frame and HDMI lock: 1080p60 XRGB8888 pa=0x%08x stride=%u\n", kFramebuffer,
         kStride);
    return true;
}

} // namespace ravyn::display
