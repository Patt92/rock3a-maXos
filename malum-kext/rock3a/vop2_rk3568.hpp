#pragma once

#include "rk3568_vo_soc.hpp"

// Linux rockchip_drm_vop2.{c,h}, rockchip_vop2_reg.c (rk3568_vop_video_ports,
// rk3568_vop_win_data, rk3568_vop2_setup_layer_mixer), rockchip-iommu.c;
// barebox rockchip_drm_vop2.c (single framebuffer enable order).
namespace ravyn::rk3568_vo::vop2 {

// rk356x-base.dtsi: the two separate IOMMU banks are in the same 16 KiB page.
inline constexpr uint64_t kPa = 0xfe040000;
inline constexpr uint32_t kSize = 0x4000;
inline constexpr uint32_t kCfg = 0, kVersion = 4, kAutoGate = 8, kIfEn = 0x28, kIfPol = 0x30;
inline constexpr uint32_t kVp0 = 0xc00, kSmart = 0x1c00, kRegion = kSmart + 0x10;
inline constexpr uint32_t kIntClr = 0xa4, kRaw = 0xac;
inline constexpr uint32_t kFrame = 1u << 5, kUnderflow = 1u << 4, kHold = 1u << 6;
inline constexpr uint32_t kGlobal = 1u << 15, kCommit = kGlobal | hiword(1, 1);
inline constexpr uint32_t kStandby = 1u << 31, kHdmi = 1u << 1;
inline constexpr uint32_t kLayers = 0x762103; // bottom to top: Smart0, C0, C1, E0, E1, Smart1
inline constexpr uint32_t kPorts = 0x885;     // six layers for VP0; VP1/2 unused
inline constexpr uint32_t kImage = ((kHeight - 1) << 16) | (kWidth - 1);
inline constexpr uint32_t kTimeoutUs = 50000;

template <typename Regs> bool direct_dma(const Regs &vop) noexcept {
    // Never disable translation or reset somebody else's IOMMU. Reject paging, page
    // fault, stall, and pending page-fault/bus-error events on either master.
    for (uint32_t bank = 0x3e00; bank <= 0x3f00; bank += 0x100)
        if ((vop.rd32(bank + 4) & 7) || (vop.rd32(bank + 0x14) & 3)) return false;
    return true;
}

template <typename Regs> bool idle(const Regs &vop) noexcept {
    if (vop.rd32(kVersion) != 0x40158023 || (vop.rd32(kCfg) & 7) || (vop.rd32(kIfEn) & 0x0110003b) ||
        !direct_dma(vop))
        return false;
    for (uint32_t cluster = 0x1000; cluster <= 0x1200; cluster += 0x200)
        if ((vop.rd32(cluster) | vop.rd32(cluster + 0x100)) & 1) return false;
    for (uint32_t win = 0x1800; win <= 0x1e00; win += 0x200)
        for (uint32_t region = 0x10; region <= 0xa0; region += 0x30)
            if (vop.rd32(win + region) & 1) return false;
    return true;
}

template <typename Regs, typename Clock> bool frame(const Regs &vop, Clock &clock) noexcept {
    // Linux vop2_isr defers completion if FS_FIELD precedes the VP's CFG_DONE
    // latch. Discard those events and require a fresh frame after the latch.
    if (!poll(clock, kTimeoutUs, 10, [&] { return !(vop.rd32(kCfg) & 1); })) return false;
    if (!poll(clock, kTimeoutUs, 50, [&] {
            vop.wr32(kIntClr, hiword(kFrame, kFrame));
            return !(vop.rd32(kRaw) & kFrame);
        }))
        return false;
    if (!poll(clock, kTimeoutUs, 50, [&] { return vop.rd32(kRaw) & (kFrame | kUnderflow); })) return false;
    return (vop.rd32(kRaw) & (kFrame | kUnderflow)) == kFrame && !(vop.rd32(kCfg) & 1) &&
           !((vop.rd32(0x88) | vop.rd32(0x98)) & 2) && direct_dma(vop);
}

template <typename Regs> void timing(const Regs &vop) noexcept {
    constexpr uint32_t x = kHSync + kHBack, y = kVSync + kVBack;
    constexpr uint32_t hact = (x << 16) | (x + kWidth), vact = (y << 16) | (y + kHeight);
    constexpr uint32_t bg = 42; // VP0 pre_scan_max_dly[3], SDR -> SDR
    vop.wr32(kCfg, kGlobal);
    vop.wr32(kAutoGate, vop.rd32(kAutoGate) & ~(1u << 31)); // window-enable shift erratum
    vop.wr32(kIfEn, (vop.rd32(kIfEn) & ~(3u << 10)) | kHdmi);
    vop.wr32(kIfPol, (vop.rd32(kIfPol) & ~0xf0u) | (1u << 28) | 0x30); // immediate, +H/+V
    vop.wr32(kVp0 + 0x48, (hdmi_timing().htotal << 16) | kHSync); // rock3a_hdmi_hz (rk3568_vo_soc.hpp)
    vop.wr32(kVp0 + 0x4c, hact);
    vop.wr32(kVp0 + 0x50, (kVTotal << 16) | kVSync);
    vop.wr32(kVp0 + 0x54, vact);
    vop.wr32(0x70, (y + kHeight) * 0x10001u); // both line flags at active end
    vop.wr32(kVp0 + 4, 0);                    // no MIPI
    vop.wr32(0x6e0, bg << 24);
    vop.wr32(kVp0 + 0x30, ((bg + kWidth / 2 - 1) << 16) | kHSync);
    vop.wr32(kVp0 + 0x34, hact);
    vop.wr32(kVp0 + 0x38, vact);
    vop.wr32(kVp0 + 0x3c, 0x10001000); // unity post-scale, Q12
    vop.wr32(kVp0 + 0x40, 0);
    vop.wr32(kVp0 + 0x2c, 0); // black background
    vop.wr32(kCfg, kCommit);
    vop.wr32(kVp0, 15); // leave standby, OUT_MODE_AAAA (VP0 HDMI RGB888)
}

template <typename Regs, typename Clock> bool start(const Regs &vop, Clock &clock) noexcept {
    timing(vop);
    // Port mux must take effect before layer selection. Use VP0 vsync, RGB overlay.
    vop.wr32(0x600, vop.rd32(0x600) & ~0xd0000001u);
    vop.wr32(0x608, kPorts);
    vop.wr32(kCfg, kCommit);
    if (!poll(clock, kTimeoutUs, 10, [&] { return !(vop.rd32(kCfg) & 1) && vop.rd32(0x608) == kPorts; }))
        return false;
    vop.wr32(0x604, kLayers);
    vop.wr32(0x6c0, 0);          // opaque bottom layer; X byte is not pixel alpha
    vop.wr32(0x6f0, 0);          // cluster delays
    vop.wr32(0x6f8, 0x14141414); // default Smart and Esmart delays: 20 clocks

    // Stage and verify the whole fetch geometry while disabled. Window reads reflect
    // the old configuration until CFG_DONE, so never RMW a pending window write.
    vop.wr32(kSmart, vop.rd32(kSmart) & ~0xfu);               // no YUV conversion
    vop.wr32(kSmart + 4, vop.rd32(kSmart + 4) & ~(1u << 31)); // no mirror
    vop.wr32(kSmart + 0xd0, 0);                               // color key off
    vop.wr32(kSmart + 0x30, 0);                               // no scaling
    vop.wr32(kRegion, 0);                                     // format ARGB8888 = 0, no swaps
    vop.wr32(kSmart + 0x14, kFramebuffer);
    vop.wr32(kSmart + 0x1c, kStride / 4);
    vop.wr32(kSmart + 0x20, kImage);
    vop.wr32(kSmart + 0x24, kImage);
    vop.wr32(kSmart + 0x28, 0);
    vop.wr32(kCfg, kCommit);
    if (!poll(clock, kTimeoutUs, 10, [&] { return !(vop.rd32(kCfg) & 1); }) ||
        (vop.rd32(0x604) & 0xffffff) != kLayers || (vop.rd32(kIfEn) & 0xc02) != kHdmi ||
        vop.rd32(kSmart + 0x14) != kFramebuffer || vop.rd32(kSmart + 0x1c) != kStride / 4 ||
        vop.rd32(kSmart + 0x20) != kImage || vop.rd32(kSmart + 0x24) != kImage ||
        (vop.rd32(kSmart + 4) & (1u << 31)) || !direct_dma(vop))
        return false;
    vop.wr32(kIntClr, hiword(kUnderflow, kUnderflow));
    vop.wr32(kRegion, 1);
    vop.wr32(kCfg, kCommit);
    return frame(vop, clock) && (vop.rd32(kRegion) & 0x1503f) == 1;
}

template <typename Regs, typename Clock> bool stop(const Regs &vop, Clock &clock) noexcept {
    vop.wr32(kRegion, 0);
    vop.wr32(kIfEn, vop.rd32(kIfEn) & ~kHdmi);
    vop.wr32(kCfg, kCommit);
    vop.wr32(kIntClr, hiword(kHold, kHold));
    vop.wr32(kVp0, kStandby);
    // Linux vop2_crtc_atomic_disable: cutting ACLK before HOLD_VALID can hang the bus.
    // Never gate the bus, even on timeout; boot memory stays permanently reserved.
    return poll(clock, kTimeoutUs, 50, [&] { return vop.rd32(kRaw) & kHold; });
}

} // namespace ravyn::rk3568_vo::vop2
