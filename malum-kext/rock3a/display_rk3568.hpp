#pragma once

#include "hdmi_rk3568.hpp"
#include "vop2_rk3568.hpp"

namespace ravyn::display {

// One call from the serialized ROCK 3A boot hook, with exclusive ownership of an idle
// display pipeline. Success means observed scanout and PHY lock, not sink validation.
bool register_display() noexcept;

namespace rock3a {
using namespace rk3568_vo;

// Only after register_display has seen VP0 scan out the XNU console. Single boot-thread call.
void publish_boot_display() noexcept;
void start_presentation() noexcept;

// No HPD within the probe window. The caller may read the PHY status: PD_VO is up by then.
inline constexpr char kNoHpd[] = "no HDMI HPD";

template <typename Video> bool matches_console(const Video &v) noexcept {
    // PE_Video may carry XNU's low-bit physical address tag. Never derive DMA from it.
    return (v.v_baseAddr & ~1ULL) == kFramebuffer && v.v_rowBytes == kStride && v.v_width == kWidth &&
           v.v_height == kHeight && v.v_depth == 32 && !v.v_offset && !v.v_rotate &&
           (!v.v_length || (v.v_length >= kStride * kHeight && v.v_length <= kReserve));
}

// A null diagnostic is success. Fail before DMA on unknown hardware, non-identity
// addressing or a foreign scanout. Power domain and shared bus clocks stay up, including
// on failure: no firmware ownership transfer or safe power-down sequence is assumed.
template <typename Regs, typename Clock>
const char *bring_up(const Regs &cru, const Regs &pmucru, const Regs &pmu, const Regs &vop,
                     const Regs &hdmi_io, Clock &clock) noexcept {
    if (!bus_clocks_ready(cru)) return "VO bus clock unavailable or uses HPLL";
    cru.wr32(kClkgateCon20, kUngate20);
    cru.wr32(kClkgateCon21, kUngate21);
    if ((cru.rd32(kClkgateCon20) & kGates20) || (cru.rd32(kClkgateCon21) & kGates21))
        return "VO clocks gated";
    switch (power_on_vo(pmu, clock)) {
    case PdResult::kAlreadyOn:
    case PdResult::kPoweredOn:
        break;
    case PdResult::kPowerTimeout:
        return "PD_VO power timeout";
    case PdResult::kAckTimeout:
        return "PD_VO idle ack timeout";
    case PdResult::kIdleTimeout:
        return "PD_VO bus idle timeout";
    }
    cru.wr32(kSoftrstCon16, kDeassert16);
    if (cru.rd32(kSoftrstCon16) & kResets16) return "VO held in reset";
    if (!vop2::idle(vop)) return "unexpected VOP2 version, busy display or active/faulted IOMMU";
    const hdmi::Tx<Regs> tx{hdmi_io};
    using enum hdmi::Result;
    const auto probe = tx.probe(clock);
    if (probe == Unsupported) return "unsupported DW-HDMI TX/PHY";
    if (probe == Busy) return "HDMI PHY already active";
    if (probe != Ok) return kNoHpd;
    if (!set_pixel_clock(cru, pmucru, clock)) return "HPLL busy, unlocked or wrong pixel clock";

    const char *failure = "VP0 latch, fetch or frame failure";
    if (vop2::start(vop, clock)) {
        tx.compose();
        switch (tx.program_phy(clock)) {
        case Ok:
            tx.enable_video();
            if (vop2::frame(vop, clock) && tx.linked() && pixel_pll_ready(pmucru)) return nullptr;
            failure = "frame or HDMI link lost";
            break;
        case I2cError:
            failure = "PHY I2C error";
            break;
        case I2cTimeout:
            failure = "PHY I2C timeout";
            break;
        case NoLock:
            failure = "PHY lock timeout (check HDMI rails)";
            break;
        case PowerDown:
            failure = "PHY power-down timeout";
            break;
        default:
            failure = "HDMI link lost";
            break;
        }
        tx.write(hdmi::kClocks, 0x7f);
        if (!tx.power_down(clock)) failure = "PHY failed to power down after error";
    }
    return vop2::stop(vop, clock) ? failure : "VP0 standby timeout after error; clocks retained";
}

} // namespace rock3a
} // namespace ravyn::display
