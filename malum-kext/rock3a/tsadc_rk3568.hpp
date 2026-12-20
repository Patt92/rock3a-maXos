#pragma once
/* Read-only handoff. RK3568 TRM ch.18; Linux rockchip_thermal.c rk3568_tsadc_data,
 * rk3568_code_table (5 C breakpoints), rk_tsadcv3_control, rk_tsadcv2_get_temp.
 * rk356x-base.dtsi: channel 0 CPU, 1 GPU. No firmware thresholds, clocks or routes are changed. */
#include <stdint.h>

namespace ravyn::tsadc {

// clk-rk3568.c CLKGATE_CON(26) and rk3568-cru.h SRST_P_TSADC, SRST_TSADC, SRST_TSADCPHY.
template <class Regs> bool clocked(const Regs &cru) noexcept {
    return !(cru.rd32(0x368u) & 0x70u) && !(cru.rd32(0x460u) & 6u) && !(cru.rd32(0x474u) & 0x80u);
}

constexpr bool convert(uint32_t code, int32_t &millic) noexcept {
    constexpr uint16_t points[] = {1584, 1620, 1652, 1688, 1720, 1756, 1788, 1824, 1856, 1892, 1924, 1956,
                                   1992, 2024, 2060, 2092, 2128, 2160, 2196, 2228, 2264, 2300, 2332, 2368,
                                   2400, 2436, 2468, 2500, 2536, 2572, 2604, 2636, 2672, 2704};
    if (code < points[0]) return false;
    for (unsigned i = 1; i < sizeof(points) / sizeof(*points); ++i) {
        if (code > points[i]) continue;
        const int32_t fraction =
            static_cast<int32_t>((code - points[i - 1]) * 5000u / (points[i] - points[i - 1]));
        millic = -40000 + (static_cast<int32_t>(i) - 1) * 5000 + fraction;
        return true;
    }
    return false; // Unknown, not a saturated or fabricated temperature.
}

template <class Regs> bool sample(const Regs &adc, unsigned ch, int32_t &millic) noexcept {
    if (ch > 1u) return false;
    const uint32_t required = 3u | (1u << (4u + ch)); // AUTO_EN, Q_SEL, channel source
    if ((adc.rd32(0x04u) & required) != required) return false;
    return convert(adc.rd32(0x20u + ch * 4u) & 0xfffu, millic);
}

bool start_monitor() noexcept;
} // namespace ravyn::tsadc
