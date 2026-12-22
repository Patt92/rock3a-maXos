#pragma once
/* RK3568 TSADC (TRM ch.18). Sources: Linux 6.18 rockchip_thermal.c (rk3568_tsadc_data, rk3568_code_table,
 * rk_tsadcv7_initialize, rk_tsadcv3_control, rk_tsadcv2_tshut_temp, rk_tsadcv2_get_temp), clk-rk3568.c,
 * rk3568-cru.h and rk356x-base.dtsi (channel 0 CPU, 1 GPU; CLK_TSADC_TSEN 17 MHz, CLK_TSADC 700 kHz).
 * U-Boot 2026.04 clk_rk3568.c derives the same rates from gpll_100m. */
#include <stdint.h>

namespace ravyn::tsadc {

// CRU: MODE_CON0, PLL_CON(17), CLKSEL_CON(51), CLKGATE_CON(26/35), SOFTRST_CON(24/29).
inline constexpr uint32_t kCruModeCon0 = 0xc0u, kGpllCon1 = 0x44u, kClkselCon51 = 0x1ccu, kGateCon26 = 0x368u,
                          kGateCon35 = 0x38cu, kSoftrstCon24 = 0x460u, kSoftrstCon29 = 0x474u;
// TSADC registers (TSADCV2_*) and GRF_TSADC_CON.
inline constexpr uint32_t kUserCon = 0x00u, kAutoCon = 0x04u, kIntEn = 0x08u, kData0 = 0x20u, kCompShut0 = 0x40u,
                          kIntDebounce = 0x60u, kShutDebounce = 0x64u, kAutoPeriod = 0x68u, kAutoPeriodHt = 0x6cu;
inline constexpr uint32_t kGrfTsadcCon = 0x600u;
inline constexpr uint32_t kAutoEn = 1u << 0, kQSel = 1u << 1;
constexpr uint32_t source(unsigned ch) noexcept { return 1u << (4u + ch); }

/* clk_tsadc_tsen = gpll_100m / 6 (sel 1, div 5), clk_tsadc = tsen / 24: 16.5 MHz and 687 kHz with GPLL at
 * 1188 MHz, the rates Linux and U-Boot pick for the DT's 17 MHz / 700 kHz. */
inline constexpr uint32_t kClksel51 = (0x7f37u << 16) | (23u << 8) | (1u << 4) | 5u;
inline constexpr int32_t kTshutMilliC = 95000; // rk3568_tsadc_data and rk356x-base.dtsi hw-tshut-temp
/* Wait between enabling the channel sources and auto mode. Measured on the board (2026-12-22, each count is
 * switch-ons from a switched-off sensor): with the two AUTO_CON writes back to back, auto mode ran (AUTO_CON
 * bit 16) but both DATA registers stayed 0 for as long as it ran in 29 of 40 and 9 of 30, and in three boots
 * in a row; with this wait in 0 of 70. A 1 ms reset pulse, 1 ms after the clock select or 1 ms after the
 * reset release did not help (14, 10 and 12 of 30 failed). Linux registers its thermal zones between the
 * two writes. */
inline constexpr uint32_t kSourceSettleUs = 5000u;

inline constexpr uint16_t kCodes[] = {1584, 1620, 1652, 1688, 1720, 1756, 1788, 1824, 1856, 1892, 1924, 1956,
                                      1992, 2024, 2060, 2092, 2128, 2160, 2196, 2228, 2264, 2300, 2332, 2368,
                                      2400, 2436, 2468, 2500, 2536, 2572, 2604, 2636, 2672, 2704};
inline constexpr unsigned kCodeCount = sizeof(kCodes) / sizeof(*kCodes); // -40 C to 125 C in 5 C steps

// clk-rk3568.c CLKGATE_CON(26) and rk3568-cru.h SRST_P_TSADC, SRST_TSADC, SRST_TSADCPHY.
template <class Regs> bool clocked(const Regs &cru) noexcept {
    return !(cru.rd32(kGateCon26) & 0x70u) && !(cru.rd32(kSoftrstCon24) & 6u) && !(cru.rd32(kSoftrstCon29) & 0x80u);
}

constexpr bool convert(uint32_t code, int32_t &millic) noexcept {
    if (code < kCodes[0]) return false;
    for (unsigned i = 1; i < kCodeCount; ++i) {
        if (code > kCodes[i]) continue;
        const int32_t fraction = static_cast<int32_t>((code - kCodes[i - 1]) * 5000u / (kCodes[i] - kCodes[i - 1]));
        millic = -40000 + (static_cast<int32_t>(i) - 1) * 5000 + fraction;
        return true;
    }
    return false; // Unknown, not a saturated or fabricated temperature.
}

// rk_tsadcv2_temp_to_code for a table temperature; 0 outside the table.
constexpr uint32_t code_for(int32_t millic) noexcept {
    if (millic < -40000 || millic > 125000 || (millic + 40000) % 5000) return 0;
    return kCodes[(millic + 40000) / 5000];
}

template <class Regs> bool sample(const Regs &adc, unsigned ch, int32_t &millic) noexcept {
    if (ch > 1u) return false;
    const uint32_t required = kAutoEn | kQSel | source(ch);
    if ((adc.rd32(kAutoCon) & required) != required) return false;
    return convert(adc.rd32(kData0 + ch * 4u) & 0xfffu, millic);
}

/* A board that just booted is neither below -20 C nor at 105 C; a first reading outside that range means a
 * wrong clock or analog setup, so the sensor is stopped instead of publishing it. */
constexpr bool plausible_at_boot(int32_t millic) noexcept { return millic > -20000 && millic < 105000; }

// gpll_100m is usable: GPLL in normal mode, locked, powered, its 100 MHz output ungated.
template <class Regs> bool source_running(const Regs &cru) noexcept {
    const uint32_t con1 = cru.rd32(kGpllCon1);
    return ((cru.rd32(kCruModeCon0) >> 6) & 3u) == 1u && (con1 & (1u << 10)) && !(con1 & (1u << 13)) &&
           !(cru.rd32(kGateCon35) & (1u << 4));
}

/* Linux's probe order: clock rates and gates, controller reset pulse, rk_tsadcv7_initialize (timing, GRF
 * analog enable with the TRM's 10 us and 90 us waits), per-channel TSHUT threshold and source, then, after
 * kSourceSettleUs, auto mode. Deliberately different: INT_EN stays 0, so neither the alarm interrupt nor TSHUT is routed to the
 * PMIC GPIO or the CRU. The 95 C comparator is set but has no effect; there is no hardware over-temperature
 * shutdown (there was none before either: firmware leaves the TSADC off). Writes touch only TSADC bits
 * (CRU and GRF registers are hi-word masked). Returns false without any write if the clock source is off. */
template <class Regs, class Delay>
bool bring_up(const Regs &cru, const Regs &grf, const Regs &adc, Delay &&delay_us) noexcept {
    if (!source_running(cru)) return false;
    cru.wr32(kClkselCon51, kClksel51);
    cru.wr32(kGateCon26, 0x70u << 16);
    cru.wr32(kSoftrstCon24, (6u << 16) | 6u);
    cru.wr32(kSoftrstCon29, (0x80u << 16) | 0x80u);
    delay_us(15u);
    cru.wr32(kSoftrstCon24, 6u << 16);
    cru.wr32(kSoftrstCon29, 0x80u << 16);
    adc.wr32(kUserCon, 0xfc0u); // TSADCV5_USER_INTER_PD_SOC, 97 us
    adc.wr32(kAutoPeriod, 1622u);
    adc.wr32(kIntDebounce, 4u);
    adc.wr32(kAutoPeriodHt, 1622u);
    adc.wr32(kShutDebounce, 4u);
    adc.wr32(kAutoCon, 0u); // TSHUT polarity low (rk3568_tsadc_data)
    grf.wr32(kGrfTsadcCon, 0x01000100u); // tsadc_tsen_en
    delay_us(15u);
    grf.wr32(kGrfTsadcCon, 0x00010001u); // tsadc_ana_reg_0/1/2
    grf.wr32(kGrfTsadcCon, 0x00020002u);
    grf.wr32(kGrfTsadcCon, 0x00040004u);
    delay_us(200u);
    adc.wr32(kIntEn, 0u);
    for (unsigned ch = 0; ch < 2; ++ch) adc.wr32(kCompShut0 + ch * 4u, code_for(kTshutMilliC));
    adc.wr32(kAutoCon, source(0) | source(1));
    delay_us(kSourceSettleUs);
    adc.wr32(kAutoCon, source(0) | source(1) | kAutoEn | kQSel);
    return true;
}

bool start_monitor() noexcept;
} // namespace ravyn::tsadc
