#pragma once
/* Radxa ROCK 3A PMIC (RK809 at 0x20 on RK3568 I2C0): the two HDMI analog rails.
 *
 * The board DT supplies the DW-HDMI PHY from vdda0v9_image (RK809 LDO1, 0.9 V, "avdd-0v9") and
 * vcca1v8_image (LDO9, 1.8 V, "avdd-1v8"). Neither rail is boot-on or always-on, so Linux turns
 * them on in the HDMI driver and U-Boot without video leaves them as the PMIC reset left them.
 * Lauf 7 reported no HDMI HPD with a monitor that Debian saw as connected from its first sample.
 *
 * Policy: only switch a rail on whose ON voltage selector already holds the DT voltage. Never
 * change a voltage, never switch anything off.
 *
 * Sources: Linux include/linux/mfd/rk808.h (RK817_POWER_EN_REG(i) = 0xb1 + i,
 * RK817_LDO_ON_VSEL_REG(idx) = 0xcc + 2 * idx, RK817_ID_MSB/LSB = 0xed/0xee, RK809_ID = 0x8090),
 * drivers/regulator/rk808-regulator.c (rk809 LDO1: vsel 0xcc, en POWER_EN_REG(1), LDO9: vsel
 * 0xdc, en POWER_EN_REG(3), both ENABLE_MASK(0) = BIT(0) | BIT(4), 600..3400 mV in 25 mV,
 * VSEL mask 0x7f, enable time 400 us), drivers/clk/rockchip/clk-rk3568.c + clk.h (PCLK_I2C0
 * PMU_CLKGATE_CON(1) bit 0, CLK_I2C0 = clk_pdpmu / (PMU_CLKSEL_CON(3)[6:0] + 1) gated by
 * PMU_CLKGATE_CON(1) bit 1, clk_pdpmu = PMU_CLKSEL_CON(2)[15] ? gpll : ppll, PPLL at PMU_PLL_CON(0)
 * with mode shift 0 in PMU_MODE_CON0), rk356x-base.dtsi (i2c0 @ 0xfdd40000, pmucru @ 0xfdd00000).
 */

#include "i2c_rk3x.hpp"
#include "rk3568_vo_soc.hpp"

#include <stdint.h>

namespace ravyn::rk809 {

inline constexpr uint64_t kI2c0Pa = 0xfdd40000ULL;
inline constexpr uint64_t kPmuCruPa = 0xfdd00000ULL;
inline constexpr uint8_t kI2cAddr = 0x20u;

inline constexpr uint8_t kRegIdMsb = 0xedu;
inline constexpr uint16_t kChipId = 0x8090u;
constexpr bool is_rk809(uint8_t msb, uint8_t lsb) noexcept {
    return ((static_cast<uint16_t>(msb) << 8 | lsb) & 0xfff0u) == kChipId;
}

inline constexpr uint32_t kPmuClksel2 = 0x108u; /* PMU_CLKSEL_CON(2): bit 15 clk_pdpmu = gpll */
inline constexpr uint32_t kPmuClksel3 = 0x10cu; /* PMU_CLKSEL_CON(3): [6:0] clk_i2c0 divider */
inline constexpr uint32_t kPmuGate1 = 0x184u;   /* PMU_CLKGATE_CON(1): bit 0 pclk, bit 1 clk */
inline constexpr uint32_t kPpllCon = 0x00u;     /* PMU_PLL_CON(0) */
inline constexpr uint32_t kUngateI2c0 = rk3x_i2c::hiword(3u, 0u);

/* clk_i2c0 in Hz, or 0 when it is not derived from a normal-mode integer PPLL (no GPLL decode). */
constexpr uint32_t i2c0_hz(uint32_t sel2, uint32_t sel3, uint32_t mode0, uint32_t ppll0, uint32_t ppll1) noexcept {
    using namespace rk3568_vo;
    if ((sel2 >> 15) & 1u) return 0u;
    if ((mode0 & 3u) != 1u || !pll_integer_mode(ppll1)) return 0u;
    const PllParams p = pll_decode(ppll0, ppll1);
    if (!pll_fields_valid(p)) return 0u;
    const uint64_t hz = pll_out_hz(p) / ((sel3 & 0x7fu) + 1u);
    return hz <= 0xffffffffULL ? static_cast<uint32_t>(hz) : 0u;
}

struct Ldo {
    const char *name;
    uint8_t vsel_reg;
    uint8_t en_reg;
    uint8_t target_sel;
};
inline constexpr uint8_t kVselMask = 0x7fu;
inline constexpr uint8_t kEnable = 0x11u; /* ENABLE_MASK(0): state bit 0 plus write-mask bit 4 */
inline constexpr uint32_t kEnableUs = 400u;

constexpr uint8_t ldo_sel(uint32_t uv) noexcept {
    return static_cast<uint8_t>((uv - 600000u) / 25000u);
}
constexpr uint32_t ldo_uv(uint8_t sel) noexcept {
    return 600000u + 25000u * (sel & kVselMask);
}
inline constexpr Ldo kHdmiRails[] = {
    {"LDO1 vdda0v9_image", 0xccu, 0xb2u, ldo_sel(900000u)},
    {"LDO9 vcca1v8_image", 0xdcu, 0xb4u, ldo_sel(1800000u)},
};

constexpr bool ldo_on(uint8_t en) noexcept {
    return en & 1u;
}
/* regmap_update_bits(en_reg, ENABLE_MASK(0), ENABLE_MASK(0)), as rk808-regulator.c enables. */
constexpr uint8_t enable_write(uint8_t en) noexcept {
    return static_cast<uint8_t>((en & ~kEnable) | kEnable);
}

/* vdd_gpu = RK809 DCDC2 (board DT), read only. rk808-regulator.c rk809_reg RK817_ID_DCDC2: vsel
 * RK817_BUCK2_ON_VSEL_REG 0xbe, mask 0x7f, rk817_buck1_voltage_ranges (500 mV + 12.5 mV * sel up to 80),
 * enable POWER_EN_REG(0) bit 1. */
inline constexpr uint8_t kGpuBuckEnReg = 0xb1u, kGpuBuckEnBit = 1u << 1, kGpuBuckVselReg = 0xbeu;

/* 0 for selectors above 1.5 V, which no GPU operating point uses. */
constexpr uint32_t buck_uv(uint8_t vsel) noexcept {
    const uint32_t sel = vsel & kVselMask;
    return sel <= 80u ? 500000u + 12500u * sel : 0u;
}

/* The rail's voltage, or 0 when it is off, out of range or not readable. */
template <class Bus> uint32_t read_vdd_gpu(const Bus &bus) noexcept {
    uint8_t en = 0u, vsel = 0u;
    if (!bus.read_regs(kGpuBuckEnReg, &en, 1u) || !bus.read_regs(kGpuBuckVselReg, &vsel, 1u)) return 0u;
    return (en & kGpuBuckEnBit) ? buck_uv(vsel) : 0u;
}

/* Setting vdd_gpu: only to an exact selector and never above kVddGpuMaxUv, the highest voltage of every point in
 * rk356x.dtsi gpu_opp_table (opp-800000000: 1.000 V; the board DTB reads the same). A rail that is off stays off.
 * After the write the converter ramps (RK809 DCDC: microseconds per 12.5 mV step); the selector is read back. */
inline constexpr uint32_t kVddGpuMaxUv = 1000000u;
inline constexpr uint32_t kVddRampUs = 1000u;
constexpr int buck_sel(uint32_t uv) noexcept {
    return uv >= 500000u && uv <= kVddGpuMaxUv && (uv - 500000u) % 12500u == 0u ? int((uv - 500000u) / 12500u) : -1;
}
enum class VddSet : uint8_t { kSet, kAlready, kRefused, kRailOff, kIoError, kNoEffect };
inline constexpr const char *kVddSetText[] = {"set", "already set", "refused (not an allowed voltage)", "rail is off",
                                              "I2C error", "selector did not latch"};
template <class Bus, class Delay> VddSet set_vdd_gpu(const Bus &bus, Delay delay, uint32_t uv) noexcept {
    const int sel = buck_sel(uv);
    if (sel < 0) return VddSet::kRefused;
    uint8_t en = 0u, vsel = 0u;
    if (!bus.read_regs(kGpuBuckEnReg, &en, 1u) || !bus.read_regs(kGpuBuckVselReg, &vsel, 1u)) return VddSet::kIoError;
    if (!(en & kGpuBuckEnBit)) return VddSet::kRailOff;
    if ((vsel & kVselMask) == sel) return VddSet::kAlready;
    const uint8_t value = static_cast<uint8_t>((vsel & ~kVselMask) | sel);
    if (!bus.write_regs(kGpuBuckVselReg, &value, 1u)) return VddSet::kIoError;
    delay(kVddRampUs);
    uint8_t back = 0u;
    if (!bus.read_regs(kGpuBuckVselReg, &back, 1u)) return VddSet::kIoError;
    return (back & kVselMask) == sel ? VddSet::kSet : VddSet::kNoEffect;
}

/* vdd_cpu: TCS4525 at I2C0 0x1c (board DT regulator@1c, "tcs,tcs4525", fcs,suspend-voltage-selector = 1, so the
 * running selector is VSEL0, fan53555.c fan53526_voltages_setup_tcs): 600 mV + 6.25 mV * NSEL[6:0], bit 7 the
 * enable, kept. The DT allows at most 1.150 V (regulator-max-microvolt, every cpu0_opp_table point's maximum);
 * ramp 2.3 mV/us, so 300 mV take 130 us. A selector outside 800..1150 mV is not this regulator's. */
inline constexpr uint8_t kCpuRegAddr = 0x1cu, kCpuVsel0 = 0x11u;
inline constexpr uint32_t kVddCpuMinUv = 800000u, kVddCpuMaxUv = 1150000u, kVddCpuRampUs = 1000u;
constexpr uint32_t tcs_uv(uint8_t vsel) noexcept {
    return 600000u + 6250u * (vsel & kVselMask);
}
constexpr int tcs_sel(uint32_t uv) noexcept {
    return uv >= kVddCpuMinUv && uv <= kVddCpuMaxUv && (uv - 600000u) % 6250u == 0u ? int((uv - 600000u) / 6250u)
                                                                                      : -1;
}
template <class Bus> uint32_t read_vdd_cpu(const Bus &bus) noexcept {
    uint8_t vsel = 0u;
    if (!bus.read_regs(kCpuVsel0, &vsel, 1u)) return 0u;
    const uint32_t uv = tcs_uv(vsel);
    return uv >= kVddCpuMinUv && uv <= kVddCpuMaxUv ? uv : 0u;
}
template <class Bus, class Delay> VddSet set_vdd_cpu(const Bus &bus, Delay delay, uint32_t uv) noexcept {
    const int sel = tcs_sel(uv);
    if (sel < 0) return VddSet::kRefused;
    uint8_t vsel = 0u;
    if (!bus.read_regs(kCpuVsel0, &vsel, 1u)) return VddSet::kIoError;
    if (tcs_uv(vsel) < kVddCpuMinUv || tcs_uv(vsel) > kVddCpuMaxUv) return VddSet::kRefused; // not a known state
    if ((vsel & kVselMask) == sel) return VddSet::kAlready;
    const uint8_t value = static_cast<uint8_t>((vsel & ~kVselMask) | sel);
    if (!bus.write_regs(kCpuVsel0, &value, 1u)) return VddSet::kIoError;
    delay(kVddCpuRampUs);
    uint8_t back = 0u;
    if (!bus.read_regs(kCpuVsel0, &back, 1u)) return VddSet::kIoError;
    return (back & kVselMask) == sel ? VddSet::kSet : VddSet::kNoEffect;
}

enum class Rail : uint8_t { kWasOn, kSwitchedOn, kWrongVoltage, kIoError, kNoEffect };
inline constexpr const char *kRailText[] = {"already on", "switched on", "voltage differs, left off",
                                            "I2C error", "enable did not latch"};

/* One rail through `bus` (RegisterBus-like read_regs/write_regs) and `delay(us)`. */
template <class Bus, class Delay>
Rail bring_up_rail(const Bus &bus, Delay delay, const Ldo &ldo, uint8_t &en, uint8_t &vsel) noexcept {
    if (!bus.read_regs(ldo.en_reg, &en, 1u) || !bus.read_regs(ldo.vsel_reg, &vsel, 1u)) return Rail::kIoError;
    if (ldo_on(en)) return Rail::kWasOn;
    if ((vsel & kVselMask) != ldo.target_sel) return Rail::kWrongVoltage;
    const uint8_t value = enable_write(en);
    if (!bus.write_regs(ldo.en_reg, &value, 1u)) return Rail::kIoError;
    delay(kEnableUs);
    if (!bus.read_regs(ldo.en_reg, &en, 1u)) return Rail::kIoError;
    return ldo_on(en) ? Rail::kSwitchedOn : Rail::kNoEffect;
}

/* Boot thread only, before the HDMI probe. True when both rails are on afterwards. */
bool enable_hdmi_rails() noexcept;

/* Boot thread only: vdd_gpu in microvolts, 0 when unknown. Writes no PMIC register. */
uint32_t vdd_gpu_uv() noexcept;
/* Boot thread only, before the GPU runs: set_vdd_gpu to `uv`; returns the voltage read back afterwards (0 when
 * unknown). */
uint32_t set_vdd_gpu_uv(uint32_t uv) noexcept;
/* Boot thread only: vdd_cpu (TCS4525) read, or set_vdd_cpu then read back; 0 when unknown. */
uint32_t vdd_cpu_uv() noexcept;
uint32_t set_vdd_cpu_uv(uint32_t uv) noexcept;

} // namespace ravyn::rk809
