#pragma once

#include "rk3568_vo_soc.hpp"

// Synopsys HDMI TX, CTA VIC 16 (1080p60) or 31 (1080p50, rock3a_hdmi_hz=50). Register names/ordering: Linux dw-hdmi.{c,h},
// dw_hdmi-rockchip.c and barebox include/video/dw_hdmi.h (CONFIG2_ID PHY codes).
namespace ravyn::rk3568_vo::hdmi {

inline constexpr uint64_t kPa = 0xfe0a0000;
inline constexpr uint32_t kSize = 0x20000;
inline constexpr uint32_t kPhyConf = 0x3000, kPhyStatus = 0x3004, kI2cStatus = 0x108;
inline constexpr uint32_t kClocks = 0x4001, kInput = 0x1000;
inline constexpr uint8_t kLock = 1, kHpd = 2, kTxPower = 8, kPddq = 16;

enum class Result { Ok, Unsupported, NoSink, Busy, PowerDown, I2cError, I2cTimeout, NoLock, LinkLost };

// rk356x-base.dtsi reg-io-width=4: each 8-bit DW register occupies one aligned word.
// Only internal register numbers are accepted; the largest used is 0x5009.
template <typename Regs> struct Tx {
    const Regs &io;
    uint8_t read(uint32_t reg) const noexcept { return static_cast<uint8_t>(io.rd32(reg * 4)); }
    void write(uint32_t reg, uint8_t data) const noexcept { io.wr32(reg * 4, data); }
    void update(uint32_t reg, uint8_t mask, uint8_t data) const noexcept {
        write(reg, (read(reg) & ~mask) | (data & mask));
    }
    void pair(uint32_t low, uint16_t data) const noexcept {
        write(low + 1, data >> 8);
        write(low, data & 0xff);
    }

    template <typename Clock> Result probe(Clock &clock) const noexcept {
        if (read(2) != 0xa0 || (read(3) & 0x3f) != 1 || read(6) != 0xf3) return Result::Unsupported;
        if ((read(kPhyStatus) & kLock) || (read(kPhyConf) & kTxPower)) return Result::Busy;
        // Some sinks assert HPD late on a cold start. Allow a bounded one-second window,
        // without delaying a connected sink or programming the PHY in the absence of HPD.
        return poll(clock, 1000000, 1000, [&] { return read(kPhyStatus) & kHpd; }) ? Result::Ok : Result::NoSink;
    }

    template <typename Clock> bool power_down(Clock &clock) const noexcept {
        update(kPhyConf, kTxPower, 0);
        const bool off = poll(clock, 5000, 100, [&] { return !(read(kPhyStatus) & kLock); });
        update(kPhyConf, kPddq, kPddq);
        return off;
    }

    template <typename Clock> Result program_phy(Clock &clock) const noexcept {
        // rockchip_mpll_cfg <=184 MHz, rockchip_cur_ctr 8 bpc, rockchip_phy_config
        // <=165 MHz, in hdmi_phy_configure_dwc_hdmi_3d_tx order. Internal PHY bus,
        // not connector DDC. Abort on ERROR even if DONE is also latched.
        struct Setting {
            uint8_t reg;
            uint16_t value;
        };
        constexpr Setting settings[] = {
            {0x06, 0x0051}, {0x15, 2},      {0x10, 0},                     // CPCE, GMP, current
            {0x13, 0},      {0x17, 6},                                     // PLL phase, feedback clock
            {0x19, 4},      {0x09, 0x802b}, {0x0e, 0x0209}, {0x05, 0x8000} // term, symbol, level, CKCAL
        };
        write(0x3027, 0x08); // done polarity
        write(0x3028, 0x88); // NACK and arbitration polarity
        // dw_hdmi_phy_init requires two complete power/configure/lock passes.
        for (unsigned pass = 0; pass < 2; ++pass) {
            update(kPhyConf, 3, 2); // external interface, DE positive
            if (!power_down(clock)) return Result::PowerDown;
            update(kPhyConf, 0x20, 0x20); // SVSRET on HDMI 2.0 PHY
            write(0x4005, 1);             // active-high Gen2 reset
            write(0x4005, 0);
            write(0x4007, 1); // HEAC PHY remains reset
            update(0x3001, 0x20, 0x20);
            write(0x3020, 0x69);
            update(0x3001, 0x20, 0);
            for (auto s : settings) {
                write(kI2cStatus, 3);
                if (read(kI2cStatus) & 3) return Result::I2cError;
                write(0x3021, s.reg);
                write(0x3022, s.value >> 8);
                write(0x3023, s.value & 0xff);
                write(0x3026, 0x10);
                uint8_t status = 0;
                if (!poll(clock, 5000, 10, [&] {
                        status = read(kI2cStatus) & 3;
                        return status != 0;
                    }))
                    return Result::I2cTimeout;
                write(kI2cStatus, status);
                if (status != 2) return Result::I2cError;
            }
            if (!(read(kPhyStatus) & kHpd)) return Result::LinkLost;
            update(kPhyConf, kTxPower, kTxPower);
            update(kPhyConf, kPddq, 0);
            if (!poll(clock, 5000, 100, [&] { return read(kPhyStatus) & kLock; })) return Result::NoLock;
        }
        return Result::Ok;
    }

    void compose() const noexcept {
        write(0x1ff, 3); // polled only, mute external IRQs, not IH status
        write(kClocks, 0x7f);
        write(kInput, 0x78); // HDMI progressive, H/V/DE active high
        // dw-hdmi.c hdmi_av_composer: this 148.5 MHz path never negotiates
        // scrambling. Clear inherited HDMI 2.0 TX state before the TMDS reset.
        if (((read(0) << 8) | read(1)) >= 0x200a) {
            write(0x10e1, 0); // FC_SCRAMBLER_CTRL
            write(0x4002, 0xfd);
        }
        pair(0x1001, kWidth);
        pair(0x1005, kHeight);
        const HdmiTiming &t = hdmi_timing();
        pair(0x1003, t.htotal - kWidth);
        write(0x1007, kVTotal - kHeight);
        pair(0x1008, t.hfront);
        write(0x100c, kVFront);
        pair(0x100a, kHSync);
        write(0x100d, kVSync);
    }

    void enable_video() const noexcept {
        write(0x1011, 12); // control period, extended period and spacing
        write(0x1012, 32);
        write(0x1013, 1);
        write(0x1014, 0x0b); // TMDS channel preambles
        write(0x1015, 0x16);
        write(0x1016, 0x21);
        write(kClocks, 0x7e); // pixel, then TMDS, then CSC
        write(kClocks, 0x7c);
        write(kClocks, 0x6c);
        write(0x4004, 1); // CSC in path

        // AVI: RGB, 16:9, coded aspect, default (limited for VIC 16), no repetition.
        write(0x1019, 0x40);
        write(0x101a, 0x28);
        write(0x101b, 0);
        write(0x101c, static_cast<uint8_t>(hdmi_timing().vic));
        write(0x10e0, 0x10);
        write(0x1017, 0);
        for (uint32_t reg = 0x101d; reg <= 0x1024; ++reg)
            write(reg, 0);
        write(0x801, 0x40);   // VP_PR_CD: 8 bpc
        update(0x10b7, 4, 0); // no deep-color GCP
        write(0x802, 0x27);   // stuffing, default phase
        write(0x803, 0);
        write(0x804, 0x47); // bypass pixel packing/repetition

        // dw-hdmi.c csc_coeff_rgb_full_to_rgb_limited. The console is full-range;
        // VIC 16 expects studio levels. Coefficients are MSB first in address order.
        write(0x4100, 0);
        for (unsigned col = 0; col < 4; ++col) {
            for (unsigned row = 0; row < 3; ++row) {
                const uint16_t value = col == 3 ? 0x20 : (row == col ? 0x1b7c : 0);
                const uint32_t msb = 0x4102 + 8 * row + 2 * col;
                write(msb + 1, value & 0xff);
                write(msb, value >> 8);
            }
        }
        write(0x4101, 1); // 24 bpp, scale 1
        write(0x200, 1);  // TX_INVID0 RGB888, external DE
        write(0x201, 7);
        for (uint32_t reg = 0x202; reg <= 0x207; ++reg)
            write(reg, 0);
        update(0x5009, 0x10, 0x10); // VIDPOLCFG DE high
        write(0x4002, 0xfd);        // FC overflow workaround: TMDS software reset, rewrite input
        write(kInput, 0x78);
    }

    bool linked() const noexcept {
        return (read(kPhyStatus) & (kHpd | kLock)) == (kHpd | kLock) && read(kInput) == 0x78 &&
               (read(kClocks) & 0x13) == 0 && read(0x101c) == hdmi_timing().vic;
    }
};

} // namespace ravyn::rk3568_vo::hdmi
