#pragma once
/* Rockchip RK3x I2C controller ("rockchip,rk3399-i2c" layout, used by RK3568) and the RK3568
 * clock/pinmux values the ROCK 3A RTC bus (I2C5, M0 pins) needs. The caller serializes access.
 *
 * Sources: Linux drivers/i2c/busses/i2c-rk3x.c (registers, CON bits, v1 timing formulas),
 * drivers/clk/rockchip/clk-rk3568.c + clk.h (CLK_I2C mux CLKSEL_CON(71)[9:8], gates
 * CLKGATE_CON(30)[9:8], CLKGATE_CON(32)[10]), drivers/pinctrl/pinctrl-rockchip.c (RK3568 4-bit
 * iomux in SYS_GRF, banks 1..4 at 0x20 each), rk3568-pinctrl.dtsi (i2c5m0: GPIO3_B3/B4 func 4),
 * rk356x-base.dtsi (i2c5 @ 0xfe5e0000, grf @ 0xfdc60000, cru @ 0xfdd20000).
 */

#include <stdint.h>

namespace ravyn::rk3x_i2c {

inline constexpr uint64_t kI2c5Pa = 0xfe5e0000ULL;
inline constexpr uint64_t kSysGrfPa = 0xfdc60000ULL;
inline constexpr uint64_t kCruPa = 0xfdd20000ULL;
inline constexpr uint32_t kMmioSize = 0x1000u;

inline constexpr uint32_t kRegCon = 0x00u;
inline constexpr uint32_t kRegClkDiv = 0x04u;
inline constexpr uint32_t kRegMrxAddr = 0x08u;
inline constexpr uint32_t kRegMrxRAddr = 0x0cu;
inline constexpr uint32_t kRegMtxCnt = 0x10u;
inline constexpr uint32_t kRegMrxCnt = 0x14u;
inline constexpr uint32_t kRegIen = 0x18u;
inline constexpr uint32_t kRegIpd = 0x1cu;
inline constexpr uint32_t kRegTxData0 = 0x100u;
inline constexpr uint32_t kRegRxData0 = 0x200u;
inline constexpr uint32_t kFifoBytes = 32u;

inline constexpr uint32_t kConEn = 1u << 0;
inline constexpr uint32_t kConModTx = 0u << 1;
inline constexpr uint32_t kConModRegisterTx = 1u << 1; /* write register address, restart, read */
inline constexpr uint32_t kConStart = 1u << 3;
inline constexpr uint32_t kConStop = 1u << 4;
inline constexpr uint32_t kConLastAck = 1u << 5; /* NACK the last received byte */
inline constexpr uint32_t kConActAck = 1u << 6;  /* stop on a received NACK */
inline constexpr uint32_t kMrxAddrValid0 = 1u << 24;

inline constexpr uint32_t kIntStart = 1u << 4;
inline constexpr uint32_t kIntStop = 1u << 5;
inline constexpr uint32_t kIntMbtf = 1u << 2;
inline constexpr uint32_t kIntMbrf = 1u << 3;
inline constexpr uint32_t kIntNakRcv = 1u << 6;
inline constexpr uint32_t kIntAll = 0x7fu;

/* Keep the I2C1..5 parent selected by firmware. Nominal parent rates: clk_i2c_p in clk-rk3568.c. */
constexpr uint32_t parent_hz(uint32_t sel71) noexcept {
    constexpr uint32_t hz[] = {200000000u, 100000000u, 24000000u, 100000000u};
    return hz[(sel71 >> 8) & 3u];
}

/* REGISTER_TX starts with address + W. The controller adds the read bit after repeated START. */
constexpr uint32_t register_tx_address(uint8_t addr) noexcept {
    return kMrxAddrValid0 | (static_cast<uint32_t>(addr) << 1);
}
inline constexpr uint32_t kCruClkSel71 = 0x100u + 71u * 4u;
inline constexpr uint32_t kCruClkGate30 = 0x300u + 30u * 4u;
inline constexpr uint32_t kCruClkGate32 = 0x300u + 32u * 4u;
inline constexpr uint32_t kXin24mHz = 24000000u;

constexpr uint32_t hiword(uint32_t mask, uint32_t value) noexcept {
    return (mask << 16) | (value & mask);
}

// pinctrl-rockchip.c: GPIO3_B4 function 4 selects I2C5 M0 via GRF_IOFUNC_SEL.
inline constexpr uint32_t kI2c5Route = 0x304u;
inline constexpr uint32_t kSelectM0 = hiword(1u << 4, 0u);
inline constexpr uint32_t kUngateI2c5 = hiword(3u << 8, 0u); /* PCLK_I2C5 bit 8, CLK_I2C5 bit 9 */
inline constexpr uint32_t kUngateClkI2c = hiword(1u << 10, 0u);

/* RK3568 SYS_GRF 4-bit iomux register and write value for GPIO<bank>_<group><pin>, bank 1..4. */
struct IomuxWrite {
    uint32_t offset;
    uint32_t value;
};
constexpr IomuxWrite iomux(uint32_t bank, uint32_t group, uint32_t pin, uint32_t func) noexcept {
    const uint32_t reg = (bank - 1u) * 0x20u + group * 0x8u + ((pin % 8u) >= 4u ? 0x4u : 0x0u);
    const uint32_t shift = (pin % 4u) * 4u;
    return {reg, hiword(0xfu << shift, func << shift)};
}
inline constexpr uint32_t kGroupB = 1u;
inline constexpr IomuxWrite kI2c5SclM0 = iomux(3u, kGroupB, 3u, 4u);
inline constexpr IomuxWrite kI2c5SdaM0 = iomux(3u, kGroupB, 4u, 4u);

/* CLKDIV for standard mode from the v1 timing model with zero SDA/START/STOP tuning:
 * tLow = 8 * (divl + 1) * T >= 5.3 us, tHigh = 8 * (divh + 1) * T >= 4.7 us (I2C minimum 4.7 /
 * 4.0 us plus margin). The resulting SCL is just under 100 kHz. Returns 0 if clk_hz is too low. */
constexpr uint32_t standard_mode_clkdiv(uint32_t clk_hz) noexcept {
    const uint64_t per_8t_ns = 8ULL * 1000000000ULL; /* 8 * T in ns = per_8t_ns / clk_hz */
    if (clk_hz < 2000000u) return 0u;
    const uint64_t l = (5300ULL * clk_hz + per_8t_ns - 1ULL) / per_8t_ns;
    const uint64_t h = (4700ULL * clk_hz + per_8t_ns - 1ULL) / per_8t_ns;
    if (l < 2u || h < 2u || l > 0x10000u || h > 0x10000u) return 0u;
    return static_cast<uint32_t>(((h - 1u) << 16) | (l - 1u));
}

constexpr uint32_t scl_hz(uint32_t clk_hz, uint32_t clkdiv) noexcept {
    const uint32_t l = (clkdiv & 0xffffu) + 1u;
    const uint32_t h = (clkdiv >> 16) + 1u;
    return clk_hz / (8u * (l + h));
}

/* Byte i of a TXDATA/RXDATA FIFO image (little-endian words). */
constexpr uint32_t fifo_word(uint32_t byte_index) noexcept {
    return (byte_index / 4u) * 4u;
}
constexpr uint32_t fifo_shift(uint32_t byte_index) noexcept {
    return (byte_index % 4u) * 8u;
}

// Single FIFO transaction for an 8-bit register. No retry of a partial write. Each phase
// polls for at most 20 ms of delay even if the kernel's wall clock is not initialized yet.
template <class Io, class Delay> struct RegisterBus {
    Io &io;
    Delay delay;
    uint8_t address;

    bool wait(uint32_t wanted) const noexcept {
        for (unsigned attempt = 0; attempt < 2000; ++attempt) {
            const uint32_t pending = io.rd32(kRegIpd);
            if (pending & kIntNakRcv) return false;
            if (pending & wanted) return true;
            delay(10u);
        }
        return false;
    }

    bool start(uint32_t mode) const noexcept {
        io.wr32(kRegIpd, kIntAll);
        io.wr32(kRegIen, kIntStart | kIntNakRcv);
        io.wr32(kRegCon, kConEn | mode | kConStart | kConActAck);
        if (!wait(kIntStart)) return false;
        io.wr32(kRegIpd, kIntStart);
        io.wr32(kRegCon, kConEn | mode | kConActAck);
        return true;
    }

    bool stop() const noexcept {
        io.wr32(kRegIpd, kIntAll);
        io.wr32(kRegIen, kIntStop);
        io.wr32(kRegCon, (io.rd32(kRegCon) & ~kConStart) | kConStop);
        const bool ok = wait(kIntStop);
        io.wr32(kRegIen, 0);
        io.wr32(kRegIpd, kIntAll);
        io.wr32(kRegCon, 0);
        return ok;
    }

    bool read_regs(uint8_t reg, uint8_t *out, uint32_t n) const noexcept {
        if (!out || !n || n > kFifoBytes || address > 0x7f) return false;
        io.wr32(kRegMrxAddr, register_tx_address(address));
        io.wr32(kRegMrxRAddr, reg | kMrxAddrValid0);
        bool ok = start(kConModRegisterTx);
        uint32_t words[kFifoBytes / 4]{};
        if (ok) {
            io.wr32(kRegIen, kIntMbrf | kIntNakRcv);
            io.wr32(kRegCon, io.rd32(kRegCon) | kConLastAck);
            io.wr32(kRegMrxCnt, n);
            ok = wait(kIntMbrf);
            for (unsigned i = 0; ok && i < n; i += 4)
                words[i / 4] = io.rd32(kRegRxData0 + i);
        }
        if (!stop() || !ok) return false;
        for (unsigned i = 0; i < n; ++i)
            out[i] = static_cast<uint8_t>(words[i / 4] >> fifo_shift(i));
        return true;
    }

    bool write_regs(uint8_t reg, const uint8_t *data, uint32_t n) const noexcept {
        if (!data || !n || n > kFifoBytes - 2u || address > 0x7f) return false;
        bool ok = start(kConModTx);
        if (ok) {
            io.wr32(kRegIen, kIntMbtf | kIntNakRcv);
            uint32_t words[kFifoBytes / 4]{};
            words[0] = (address << 1) | (reg << 8);
            for (unsigned i = 0; i < n; ++i)
                words[(i + 2) / 4] |= static_cast<uint32_t>(data[i]) << fifo_shift(i + 2);
            for (unsigned i = 0; i < n + 2; i += 4)
                io.wr32(kRegTxData0 + i, words[i / 4]);
            io.wr32(kRegMtxCnt, n + 2);
            ok = wait(kIntMbtf);
        }
        return stop() && ok;
    }
};
} // namespace ravyn::rk3x_i2c
