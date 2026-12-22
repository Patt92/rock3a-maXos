#pragma once
/* RK3568 SoC plumbing for the video output: power domain PD_VO (PMU), clocks and resets (CRU,
 * PMUCRU) and the HDMI DDC pin/GRF bits (SYS_GRF). Deterministic values plus polled sequences that
 * take any register type with rd32/wr32(uint32_t) and a clock with now_us()/delay_us(), so the host
 * tests (tests/rock3a_display_driver.cpp) can drive them with fakes.
 *
 * Sources (Linux master unless noted):
 *  - rk356x-base.dtsi: pmucru@fdd00000, cru@fdd20000, grf@fdc60000, pmu@fdd90000; the hdmi node's
 *    clocks (PCLK_HDMI_HOST, CLK_HDMI_SFR, CLK_HDMI_CEC, pmucru CLK_HDMI_REF, HCLK_VO) and the
 *    power-domain@RK3568_PD_VO clocks (HCLK_VO, PCLK_VO, ACLK_VOP_PRE).
 *  - rk3568-rock-3a.dts: DCLK_VOP0 is parented to pmucru PLL_HPLL; dw_hdmi-rockchip.c sets the
 *    "ref" clock (CLK_HDMI_REF, a mux of hpll / hpll_ph0) to the pixel clock. Both therefore run
 *    from HPLL, which is why HPLL (not VPLL) carries the 148.5 MHz pixel clock here.
 *  - drivers/clk/rockchip/clk-rk3568.c + clk.h: HPLL = PLL(pll_rk3328, RK3568_PMU_PLL_CON(16),
 *    RK3568_PMU_MODE_CON0, shift 2); CLKSEL_CON(38/39), CLKGATE_CON(20/21), PMU_CLKSEL_CON(8)
 *    bit 7; the 148.5 MHz rate-table entry {refdiv 1, fbdiv 99, postdiv1 4, postdiv2 4};
 *    softresets are linear (id / 16, id % 16) from SOFTRST_CON(0), HIWORD, 1 = assert.
 *  - drivers/clk/rockchip/clk-pll.c: RK3036_PLLCON* fields, LOCK_STATUS = CON1 bit 10 (1000 us
 *    budget), PWRDOWN = CON1 bit 13; pll_rk3328 mode mux is 1 bit (0 = xin24m, 1 = PLL).
 *  - U-Boot drivers/clk/rockchip/clk_pll.c: VCO_MIN_HZ 800 MHz, VCO_MAX_HZ 3200 MHz; set_rate order
 *    slow mode -> power down -> dividers -> power up -> lock -> normal mode.
 *  - include/dt-bindings/clock/rk3568-cru.h: SRST_A_VO_NIU 256 .. SRST_HDMI_HOST 271.
 *  - drivers/pmdomain/rockchip/pm-domains.c: rk3568_pmu {pwr 0xa0, status 0x98, req 0x50,
 *    idle 0x68, ack 0x60}; PD_VO = DOMAIN_RK3568("vo", BIT(7), BIT(4)): HIWORD power and idle
 *    requests, status bit 1 = off, 10 ms poll budgets.
 *  - dw_hdmi-rockchip.c: RK3568_GRF_VO_CON1 0x364, HDMI_SDAIN_MSK bit 15, HDMI_SCLIN_MSK bit 14.
 *  - drivers/pinctrl/pinctrl-rockchip.c (RK3568: 4-bit iomux, GRF banks 1..4 at 0x20 each, high
 *    register for pins 4..7) + rk3568-pinctrl.dtsi: hdmitx_scl GPIO4_C7 func 1, hdmitx_sda
 *    GPIO4_D0 func 1 (no iomux route entry for either pin).
 */

#include <stdint.h>

namespace ravyn::rk3568_vo {

inline constexpr uint64_t kPmuCruPa = 0xfdd00000ULL;
inline constexpr uint64_t kCruPa = 0xfdd20000ULL;
inline constexpr uint64_t kPmuPa = 0xfdd90000ULL;
inline constexpr uint64_t kGrfPa = 0xfdc60000ULL;
inline constexpr uint32_t kBlockSize = 0x1000u; /* every register used below is under 0x1000 */

inline constexpr uint64_t kOscHz = 24000000ULL;

// malum-xlate/board_rock3a.py and display_edid.cpp VIC 16, progressive, +H/+V.
inline constexpr uint32_t kWidth = 1920, kHeight = 1080, kStride = kWidth * 4;
inline constexpr uint32_t kHFront = 88, kHSync = 44, kHBack = 148;
/* Measured on the ROCK 3A with Linux 6.18 and this sink: 1080/1082/1087/1125, i.e. V front
 * porch 2 and back porch 38 around the same 5-line sync. The total stays 2200x1125 at
 * 148.5 MHz, so the pixel clock and HPLL settings do not change. */
inline constexpr uint32_t kVFront = 2, kVSync = 5, kVBack = 38;
inline constexpr uint32_t kHTotal = kWidth + kHFront + kHSync + kHBack;
inline constexpr uint32_t kVTotal = kHeight + kVFront + kVSync + kVBack;
inline constexpr uint32_t kPixelHz = kHTotal * kVTotal * 60;
/* The refresh the boot output uses: 1080p60 (CTA VIC 16) by default, 1080p50 (VIC 31) with boot-arg
 * rock3a_hdmi_hz=50 for capture devices that stop at 50 Hz (PiKVM V1-V3 on a Raspberry Pi 4). Only the
 * horizontal front porch differs (88 -> 528, 2200 -> 2640 per line), so the 148.5 MHz pixel clock, the HPLL
 * and the PHY settings stay the same. Selected once in the kext entry, before the display is programmed. */
struct HdmiTiming {
    uint32_t hfront, htotal, vic, refresh_mhz;
};
inline constexpr HdmiTiming kHdmi60{kHFront, kHTotal, 16u, 60000u};
inline constexpr HdmiTiming kHdmi50{528u, kWidth + 528u + kHSync + kHBack, 31u, 50000u};
static_assert(kHdmi50.htotal * kVTotal * 50u == kPixelHz);
inline HdmiTiming g_hdmi_timing = kHdmi60;
inline const HdmiTiming &hdmi_timing() noexcept { return g_hdmi_timing; }
inline void select_hdmi_refresh(uint32_t hz) noexcept { g_hdmi_timing = hz == 50u ? kHdmi50 : kHdmi60; }
inline constexpr uint32_t kFramebuffer = 0xef800000u, kReserve = 8u << 20;
inline constexpr uint32_t kXnuDramBase = 0x02f04000u; // board_rock3a.py PHYS_BASE: XNU RAM is kXnuDramBase..kFramebuffer
static_assert(kPixelHz == 148500000 && kStride == 7680);
static_assert(kStride * kHeight <= kReserve && kFramebuffer + uint64_t{kReserve} == 0xf0000000ULL);

// Bound both elapsed time and iterations, including a non-advancing uptime source.
template <typename Clock, typename Predicate>
bool poll(Clock &clock, uint32_t timeout_us, uint32_t step_us, Predicate ready) noexcept {
    const uint64_t start = clock.now_us();
    for (uint32_t elapsed = 0;; elapsed += step_us) {
        if (ready()) return true;
        if (elapsed >= timeout_us || clock.now_us() - start >= timeout_us) return false;
        clock.delay_us(step_us);
    }
}

/* Rockchip HIWORD registers: bits 31:16 select which of bits 15:0 a write changes. */
constexpr uint32_t hiword(uint32_t mask, uint32_t value) noexcept {
    return ((mask & 0xffffu) << 16) | (value & mask & 0xffffu);
}
constexpr uint32_t hiword_field(uint32_t shift, uint32_t width, uint32_t value) noexcept {
    const uint32_t mask = ((1u << width) - 1u) << shift;
    return hiword(mask, value << shift);
}
/* Low half a HIWORD register holds after `write` is applied to `current`. */
constexpr uint32_t apply_hiword(uint32_t current, uint32_t write) noexcept {
    const uint32_t mask = write >> 16;
    return (current & ~mask & 0xffffu) | (write & mask);
}

/* ---- PLL (pll_rk3328 type: HPLL) ------------------------------------------------------------ */

struct PllParams {
    uint32_t refdiv;   /* CON1[5:0] */
    uint32_t fbdiv;    /* CON0[11:0] */
    uint32_t postdiv1; /* CON0[14:12] */
    uint32_t postdiv2; /* CON1[8:6] */
};

inline constexpr uint64_t kVcoMinHz = 800000000ULL;
inline constexpr uint64_t kVcoMaxHz = 3200000000ULL;

inline constexpr uint32_t kPllCon0 = 0x0u;
inline constexpr uint32_t kPllCon1 = 0x4u;
inline constexpr uint32_t kPllCon2 = 0x8u;
inline constexpr uint32_t kPllLockStatus = 1u << 10; /* CON1 */
inline constexpr uint32_t kPllFracMask = 0xffffffu;  /* CON2, not HIWORD */
inline constexpr uint32_t kPllLockTimeoutUs = 1000u;

/* Integer mode (DSMPD = 1): FOUTVCO = 24 MHz / REFDIV * FBDIV, FOUT = FOUTVCO / POSTDIV1 / POSTDIV2. */
constexpr bool pll_fields_valid(const PllParams &p) noexcept {
    return p.refdiv >= 1u && p.refdiv <= 0x3fu && p.fbdiv >= 1u && p.fbdiv <= 0xfffu && p.postdiv1 >= 1u &&
           p.postdiv1 <= 7u && p.postdiv2 >= 1u && p.postdiv2 <= 7u;
}
constexpr uint64_t pll_vco_hz(const PllParams &p) noexcept {
    return kOscHz * p.fbdiv / p.refdiv;
}
constexpr uint64_t pll_out_hz(const PllParams &p) noexcept {
    return kOscHz * p.fbdiv / (static_cast<uint64_t>(p.refdiv) * p.postdiv1 * p.postdiv2);
}
constexpr bool pll_valid(const PllParams &p) noexcept {
    if (!pll_fields_valid(p) || (kOscHz * p.fbdiv) % p.refdiv != 0u) return false;
    const uint64_t vco = pll_vco_hz(p);
    return vco >= kVcoMinHz && vco <= kVcoMaxHz;
}

struct PllChoice {
    bool ok;
    PllParams p;
};

/* Exact integer-mode settings for `rate_hz`: smallest REFDIV first (24 MHz phase detector, as in
 * all low-rate Linux table entries), then the largest post-divider product (highest VCO). For
 * 148.5 MHz this yields the Linux rk3568_pll_rates entry {1, 99, 4, 4}. */
constexpr PllChoice find_pll(uint64_t rate_hz) noexcept {
    if (rate_hz == 0u || rate_hz > kVcoMaxHz) return {false, {}};
    for (uint32_t refdiv = 1u; refdiv <= 0x3fu; ++refdiv) {
        for (uint32_t prod = 49u; prod >= 1u; --prod) {
            for (uint32_t p1 = 7u; p1 >= 1u; --p1) {
                if (prod % p1 != 0u || prod / p1 > 7u) continue;
                const uint64_t num = rate_hz * refdiv * prod;
                if (num % kOscHz != 0u) continue;
                const PllParams p{refdiv, static_cast<uint32_t>(num / kOscHz), p1, prod / p1};
                if (num / kOscHz <= 0xfffu && pll_valid(p) && pll_out_hz(p) == rate_hz) return {true, p};
            }
        }
    }
    return {false, {}};
}

constexpr uint32_t pll_con0(const PllParams &p) noexcept {
    return hiword_field(0u, 12u, p.fbdiv) | hiword_field(12u, 3u, p.postdiv1);
}
/* REFDIV, POSTDIV2 and DSMPD = 1 (integer mode). */
constexpr uint32_t pll_con1(const PllParams &p) noexcept {
    return hiword_field(0u, 6u, p.refdiv) | hiword_field(6u, 3u, p.postdiv2) | hiword_field(12u, 1u, 1u);
}
constexpr uint32_t pll_powerdown(bool down) noexcept {
    return hiword_field(13u, 1u, down ? 1u : 0u);
}
constexpr PllParams pll_decode(uint32_t con0, uint32_t con1) noexcept {
    return {con1 & 0x3fu, con0 & 0xfffu, (con0 >> 12) & 7u, (con1 >> 6) & 7u};
}
/* DSMPD = 0 means fractional mode, which pll_decode does not describe. */
constexpr bool pll_integer_mode(uint32_t con1) noexcept {
    return (con1 >> 12) & 1u;
}

/* HPLL in PMUCRU */
inline constexpr uint32_t kHpllCon = 0x40u;      /* RK3568_PMU_PLL_CON(16) */
inline constexpr uint32_t kPmuModeCon0 = 0x80u;  /* RK3568_PMU_MODE_CON0 */
inline constexpr uint32_t kHpllModeShift = 2u;   /* 1 bit: 0 = xin24m (slow), 1 = PLL */
inline constexpr uint32_t kPmuClkselCon8 = 0x120u; /* RK3568_PMU_CLKSEL_CON(8) */
inline constexpr uint32_t kHdmiRefFromHpll = hiword_field(7u, 1u, 0u); /* clk_hdmi_ref = hpll */

enum class PllResult : uint8_t { kOk, kInvalid, kNoLock };

/* U-Boot rk3036_pll_set_rate order. On kNoLock the PLL stays in slow mode (24 MHz bypass). */
template <typename Regs, typename Clock>
PllResult program_pll(const Regs &crum, uint32_t con, uint32_t mode_reg, uint32_t mode_shift, const PllParams &p,
                      Clock &clock) noexcept {
    if (!pll_valid(p)) return PllResult::kInvalid;
    crum.wr32(mode_reg, hiword_field(mode_shift, 1u, 0u));
    crum.wr32(con + kPllCon1, pll_powerdown(true));
    crum.wr32(con + kPllCon0, pll_con0(p));
    crum.wr32(con + kPllCon1, pll_con1(p));
    crum.wr32(con + kPllCon2, crum.rd32(con + kPllCon2) & ~kPllFracMask);
    crum.wr32(con + kPllCon1, pll_powerdown(false));
    if (!poll(clock, kPllLockTimeoutUs, 1, [&] { return crum.rd32(con + kPllCon1) & kPllLockStatus; }))
        return PllResult::kNoLock;
    crum.wr32(mode_reg, hiword_field(mode_shift, 1u, 1u));
    return PllResult::kOk;
}

/* ---- CRU (clocks, resets) --------------------------------------------------------------------- */

inline constexpr uint32_t kClkselCon37 = 0x194u; /* aclk_vo mux [1:0], hclk_vo div [11:8], pclk_vo div [15:12] */
inline constexpr uint32_t kClkselCon38 = 0x198u; /* aclk_vop_pre mux [7:6] (cpll, gpll, hpll, vpll), div [4:0] */
inline constexpr uint32_t kClkselCon39 = 0x19cu; /* dclk_vop0 mux [11:10] (hpll, vpll, gpll, cpll), div [7:0] */
inline constexpr uint32_t kClkgateCon20 = 0x350u;
inline constexpr uint32_t kClkgateCon21 = 0x354u;
inline constexpr uint32_t kSoftrstCon16 = 0x440u;

inline constexpr uint32_t kAclkVopPreSelHpll = 2u;
constexpr uint32_t aclk_vop_pre_sel(uint32_t clksel38) noexcept {
    return (clksel38 >> 6) & 3u;
}

/* dclk_vop0 = hpll / 1 */
inline constexpr uint32_t kDclkVop0FromHpll = hiword_field(10u, 2u, 0u) | hiword_field(0u, 8u, 0u);

/* CLKGATE_CON(20): aclk_vo 0, hclk_vo 1, pclk_vo 2, aclk_vop_pre 6, aclk_vop 8, hclk_vop 9,
 * dclk_vop0 10. CLKGATE_CON(21): pclk_hdmi_host 3, clk_hdmi_sfr 4. A set bit gates the clock. */
inline constexpr uint32_t kGates20 = (1u << 0) | (1u << 1) | (1u << 2) | (1u << 6) | (1u << 8) | (1u << 9) | (1u << 10);
inline constexpr uint32_t kGates21 = (1u << 3) | (1u << 4);
inline constexpr uint32_t kUngate20 = hiword(kGates20, 0u);
inline constexpr uint32_t kUngate21 = hiword(kGates21, 0u);

/* SOFTRST_CON(16): A/H/P_VO_NIU 0..2, A_VOP_NIU 3, A_VOP 4, H_VOP 5, VOP0 6, P_HDMI_HOST 14,
 * HDMI_HOST 15. A set bit holds the block in reset. */
inline constexpr uint32_t kResets16 =
    0x7fu /* bits 0..6 */ | (1u << 14) | (1u << 15);
inline constexpr uint32_t kDeassert16 = hiword(kResets16, 0u);

/* ---- PMU power domain PD_VO --------------------------------------------------------------------- */

inline constexpr uint32_t kPmuBusIdleSftcon0 = 0x50u;
inline constexpr uint32_t kPmuBusIdleAck = 0x60u;
inline constexpr uint32_t kPmuBusIdleSt = 0x68u;
inline constexpr uint32_t kPmuPwrDmnSt = 0x98u;
inline constexpr uint32_t kPmuPwrGateSftcon = 0xa0u;
inline constexpr uint32_t kPdVoPwr = 1u << 7;  /* power gate request and status (1 = off) */
inline constexpr uint32_t kPdVoIdle = 1u << 4; /* NIU idle request, ack and status */
inline constexpr uint32_t kPdTimeoutUs = 10000u;

enum class PdResult : uint8_t { kAlreadyOn, kPoweredOn, kPowerTimeout, kAckTimeout, kIdleTimeout };

/* pm-domains.c rockchip_pd_power(on) for one DOMAIN_RK3568(pwr, req) entry: power up, then release the
 * NIU idle request. The domain's clocks must be ungated by the caller. QoS restore and the SIP "keep on"
 * notice are skipped: the QoS registers are at reset values and nothing here suspends. */
template <typename Regs, typename Clock>
PdResult power_on_domain(const Regs &pmu, Clock &clock, uint32_t pwr, uint32_t idle) noexcept {
    if (!(pmu.rd32(kPmuPwrDmnSt) & pwr) && !(pmu.rd32(kPmuBusIdleSt) & idle) &&
        !(pmu.rd32(kPmuBusIdleAck) & idle) && !(pmu.rd32(kPmuBusIdleSftcon0) & idle) &&
        !(pmu.rd32(kPmuPwrGateSftcon) & pwr))
        return PdResult::kAlreadyOn;
    auto wait = [&](uint32_t reg, uint32_t bit) {
        return poll(clock, kPdTimeoutUs, 10, [&] { return !(pmu.rd32(reg) & bit); });
    };
    pmu.wr32(kPmuPwrGateSftcon, hiword(pwr, 0u));
    if (!wait(kPmuPwrDmnSt, pwr)) return PdResult::kPowerTimeout;
    pmu.wr32(kPmuBusIdleSftcon0, hiword(idle, 0u));
    if (!wait(kPmuBusIdleAck, idle)) return PdResult::kAckTimeout;
    if (!wait(kPmuBusIdleSt, idle)) return PdResult::kIdleTimeout;
    return PdResult::kPoweredOn;
}

template <typename Regs, typename Clock> PdResult power_on_vo(const Regs &pmu, Clock &clock) noexcept {
    return power_on_domain(pmu, clock, kPdVoPwr, kPdVoIdle);
}

// Inherit U-Boot's bus dividers as Linux does. Verify the parent clocks *before* touching
// either VO peripheral. clk-rk3568.c: CRU MODE_CON0, PLL_CON(16/24/40), CLKGATE_CON(35).
template <typename Regs> bool bus_clocks_ready(const Regs &cru) noexcept {
    const uint32_t mode = cru.rd32(0xc0);
    auto running = [&](uint32_t con, uint32_t shift) {
        return (mode & (1u << shift)) &&
               (cru.rd32(con + kPllCon1) & (kPllLockStatus | (1u << 13))) == kPllLockStatus;
    };
    const bool gpll = running(0x40, 6), cpll = running(0x60, 4);
    const uint32_t gates = cru.rd32(0x38c);
    switch (cru.rd32(kClkselCon37) & 3u) {
    case 0:
        if (!gpll || (gates & (1u << 1))) return false;
        break;
    case 1:
        if (!cpll || (gates & (1u << 9))) return false;
        break;
    case 2:
        if (!gpll || (gates & (1u << 4))) return false;
        break;
    case 3:
        break; // xin24m
    }
    switch (aclk_vop_pre_sel(cru.rd32(kClkselCon38))) {
    case 0:
        return cpll;
    case 1:
        return gpll;
    case 3:
        return running(0xa0, 12);
    default:
        return false; // never change a PLL feeding the VOP's memory bus
    }
}

template <typename Regs> bool pixel_pll_ready(const Regs &pmucru) noexcept {
    const uint32_t con1 = pmucru.rd32(kHpllCon + kPllCon1);
    const auto p = pll_decode(pmucru.rd32(kHpllCon), con1);
    return (pmucru.rd32(kPmuModeCon0) & (1u << kHpllModeShift)) && pll_integer_mode(con1) &&
           (con1 & (kPllLockStatus | (1u << 13))) == kPllLockStatus && pll_valid(p) &&
           kOscHz * p.fbdiv == uint64_t{kPixelHz} * p.refdiv * p.postdiv1 * p.postdiv2;
}

// Called only after rejecting live outputs on all three VPs. In clk-rk3568.c the
// only HPLL mux outside VO is CLK_ISP (CLKSEL_CON35 / CLKGATE_CON19).
template <typename Regs, typename Clock>
bool set_pixel_clock(const Regs &cru, const Regs &pmucru, Clock &clock) noexcept {
    if (!pixel_pll_ready(pmucru)) {
        const uint32_t sel = cru.rd32(0x18c), gates = cru.rd32(0x34c);
        if (((sel >> 6) & 3) == 2 && !(gates & (1u << 2))) return false;
        constexpr PllParams pixel{1, 99, 4, 4};
        static_assert(pll_valid(pixel) && pll_out_hz(pixel) == kPixelHz);
        if (program_pll(pmucru, kHpllCon, kPmuModeCon0, kHpllModeShift, pixel, clock) != PllResult::kOk ||
            !pixel_pll_ready(pmucru))
            return false;
    }
    pmucru.wr32(kPmuClkselCon8, kHdmiRefFromHpll);
    cru.wr32(kClkselCon39, kDclkVop0FromHpll);
    return !(pmucru.rd32(kPmuClkselCon8) & (1u << 7)) && !(cru.rd32(kClkselCon39) & 0xcffu);
}

/* ---- SYS_GRF ------------------------------------------------------------------------------------ */

inline constexpr uint32_t kGrfGpio4cIomuxH = 0x74u;
inline constexpr uint32_t kGrfGpio4dIomuxL = 0x78u;
inline constexpr uint32_t kGrfVoCon1 = 0x364u;
inline constexpr uint32_t kHdmitxSclMux = hiword_field(12u, 4u, 1u); /* GPIO4_C7 */
inline constexpr uint32_t kHdmitxSdaMux = hiword_field(0u, 4u, 1u);  /* GPIO4_D0 */
inline constexpr uint32_t kHdmiDdcInputs = hiword((1u << 15) | (1u << 14), (1u << 15) | (1u << 14));

} // namespace ravyn::rk3568_vo
