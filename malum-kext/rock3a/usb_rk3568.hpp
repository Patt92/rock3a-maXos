#pragma once
/* RK3568 USB 3.0 controllers (two Synopsys DWC3 cores, "rockchip,rk3568-dwc3") as wired on the
 * Radxa ROCK 3A, for xhci_host_rk3568.cpp. Pure constexpr so tests/rock3a_usb_driver.cpp can check
 * the values on the host.
 *
 * Sources (Linux master unless noted):
 *   controllers, PHYs, GRFs     arch/arm64/boot/dts/rockchip/rk356x-base.dtsi, rk3568.dtsi
 *   VBUS GPIOs                  rk3568-rock-3a.dts (vcc5v0_usb_otg GPIO0_A5, vcc5v0_usb_host GPIO0_A6,
 *                               both enable-active-high)
 *   CRU / PMUCRU bits           drivers/clk/rockchip/clk-rk3568.c, clk.h, softrst.c (linear ids, 16
 *                               per register), include/dt-bindings/clock/rk3568-cru.h
 *   GPIO v2 / GPIO0 iomux       drivers/gpio/gpio-rockchip.c, drivers/pinctrl/pinctrl-rockchip.c
 *   USB2 PHY suspend control    drivers/phy/rockchip/phy-rockchip-inno-usb2.c rk3568_phy_cfgs
 *   USB3 port enable / PHY lock drivers/phy/rockchip/phy-rockchip-naneng-combphy.c rk3568 grfcfg
 *                               (same values in U-Boot drivers/phy/rockchip/)
 *   DWC3 globals                drivers/usb/dwc3/core.h, core.c dwc3_hs_phy_setup(); the DT asks for
 *                               phy_type = "utmi_wide" and snps,dis_u2_susphy_quirk
 *
 * Rockchip GRF, CRU and GPIO v2 registers take a write-enable mask in bits 31:16 for bits 15:0. */

#include <stdint.h>

namespace ravyn::rk3568_usb {

inline constexpr uint64_t kCruPa = 0xfdd20000ULL;
inline constexpr uint64_t kPmuCruPa = 0xfdd00000ULL;
inline constexpr uint64_t kPmuGrfPa = 0xfdc20000ULL;
inline constexpr uint64_t kGpio0Pa = 0xfdd60000ULL;
inline constexpr uint64_t kPipeGrfPa = 0xfdc50000ULL;
inline constexpr uint64_t kUsb2Phy0GrfPa = 0xfdca0000ULL; /* usb2phy0 "rockchip,usbgrf" */
inline constexpr uint32_t kSmallMapSize = 0x1000u;

/* CRU */
inline constexpr uint32_t kCruClkGateCon10 = 0x300u + 10u * 4u; /* RK3568_CLKGATE_CON(10) */
inline constexpr uint32_t kCruSoftRstCon9 = 0x400u + 9u * 4u;   /* SRST_USB3OTG0/1 = 148/149 */
inline constexpr uint32_t kGateAclkPipe = 1u << 0;
inline constexpr uint32_t kGatePclkPipe = 1u << 1;

/* PMUCRU */
inline constexpr uint32_t kPmuClkGateCon1 = 0x180u + 1u * 4u; /* RK3568_PMU_CLKGATE_CON(1) */
inline constexpr uint32_t kPmuClkGateCon2 = 0x180u + 2u * 4u;
inline constexpr uint32_t kPmuClkSelCon8 = 0x100u + 8u * 4u; /* RK3568_PMU_CLKSEL_CON(8) */
inline constexpr uint32_t kGatePclkGpio0 = 1u << 9;          /* PMU_CLKGATE_CON(1) */
inline constexpr uint32_t kGateClkRef24m = 1u << 0;          /* PMU_CLKGATE_CON(2) */
inline constexpr uint32_t kGateXinOsc0UsbPhy0 = 1u << 1;     /* PMU_CLKGATE_CON(2) */
inline constexpr uint32_t kSelUsbPhy0RefOsc = 1u << 0;       /* CLK_USBPHY0_REF parent 1 */

/* GPIO v2 */
inline constexpr uint32_t kGpioSwPortDrL = 0x00u;
inline constexpr uint32_t kGpioSwPortDdrL = 0x08u;
inline constexpr uint32_t kGpioVersionId = 0x78u;

/* PMU GRF GPIO0A_IOMUX_H: GPIO0_A4..A7, 4 bits each, function 0 = GPIO */
inline constexpr uint32_t kPmuGrfGpio0aIomuxH = 0x04u;

/* naneng combphy: pipe-phy-grf status, PLL ready when bit 6 reads 0 */
inline constexpr uint32_t kPipePhyStatus = 0x34u;
inline constexpr uint32_t kPipePhyStatusBit = 1u << 6;
inline constexpr uint32_t kU3PortEnabled = 0x1100u;
inline constexpr uint32_t kU3PortDisabled = 0x0181u;

/* Linux phy-rockchip-inno-usb2.c, rk3568_phy_cfgs[0].clkout_ctl: active low. */
inline constexpr uint32_t kPhyClock = 0x08u;
inline constexpr uint32_t kClockOff = 1u << 4;

/* DWC3 globals (offsets from the controller base) */
inline constexpr uint32_t kDwc3Id = 0xc120u;
constexpr bool dwc3_id(uint32_t id) noexcept {
    return (id >> 16) == 0x5533u || (id >> 16) == 0x3331u;
}
inline constexpr uint32_t kDwc3Gctl = 0xc110u;
inline constexpr uint32_t kDwc3Gusb2PhyCfg0 = 0xc200u;
inline constexpr uint32_t kDwc3Gusb3PipeCtl0 = 0xc2c0u;
inline constexpr uint32_t kGctlPrtCapMask = 3u << 12;
inline constexpr uint32_t kGctlPrtCapHost = 1u << 12;
inline constexpr uint32_t kU2PhyCfgSusPhy = 1u << 6;
inline constexpr uint32_t kU2PhyCfgPhyIf16 = 1u << 3; /* UTMI_PHYIF_16_BIT */
inline constexpr uint32_t kU2PhyCfgEnblSlpm = 1u << 8;
inline constexpr uint32_t kU2PhyCfgTrdTimShift = 10u;
inline constexpr uint32_t kU2PhyCfgTrdTimMask = 0xfu << kU2PhyCfgTrdTimShift;
inline constexpr uint32_t kTrdTimUtmi16 = 5u; /* USBTRDTIM_UTMI_16_BIT */

struct Controller {
    uint64_t base;          /* DWC3 / xHCI registers (4 MiB window, first 64 KiB used) */
    const char *dt_name;    /* Linux DT label */
    const char *port;       /* ROCK 3A connector */
    uint8_t vbus_pin;       /* GPIO0_Ax */
    uint32_t phy_sus_off;   /* usb2phy0 GRF, bits 8:0 */
    uint32_t phy_sus_on;    /* value that hands suspend control to the controller (port powered) */
    uint32_t u3_port_off;   /* pipe GRF, bits 15:0 */
    uint64_t pipe_phy_grf;  /* combphy feeding the controller's PIPE interface */
    uint32_t clk_gate_bits; /* CRU CLKGATE_CON(10): aclk, ref, suspend clocks and PD_PIPE's bus clocks */
    uint32_t reset_bit;     /* CRU SOFTRST_CON(9) */
};

/* Index 0 is usb_host0_xhci (OTG, usb2phy0 otg-port + combphy0), index 1 usb_host1_xhci (host,
 * usb2phy0 host-port + combphy1), as numbered in Linux. */
inline constexpr Controller kControllers[2] = {
    {0xfcc00000ULL, "usb_host0_xhci", "USB 3.0 OTG", 5u, 0x0000u, 0x000u, 0x0104u, 0xfdc70000ULL,
     kGateAclkPipe | kGatePclkPipe | (1u << 8) | (1u << 9) | (1u << 10), 1u << 4},
    {0xfd000000ULL, "usb_host1_xhci", "USB 3.0 host", 6u, 0x0004u, 0x1d2u, 0x0144u, 0xfdc80000ULL,
     kGateAclkPipe | kGatePclkPipe | (1u << 12) | (1u << 13) | (1u << 14), 1u << 5},
};

inline constexpr uint32_t hiword(uint32_t mask, uint32_t value) noexcept {
    return (mask << 16) | (value & mask);
}

/* CRU gates are clock-off when set; resets are asserted when set. */
inline constexpr uint32_t clear_bits(uint32_t bits) noexcept {
    return hiword(bits, 0u);
}

inline constexpr uint32_t gpio_out_high(uint8_t pin) noexcept {
    return hiword(1u << pin, 1u << pin);
}

/* GPIO0_A4..A7 live in GPIO0A_IOMUX_H; other pins are not used here. */
inline constexpr bool iomux_h_pin(uint8_t pin) noexcept {
    return pin >= 4u && pin <= 7u;
}
inline constexpr uint32_t iomux_gpio(uint8_t pin) noexcept {
    return hiword(0xfu << ((pin % 4u) * 4u), 0u);
}

inline constexpr bool known_gpio_version(uint32_t id) noexcept {
    return id == 0x01000C2Bu || id == 0x0101157Cu || id == 0x010219C8u;
}

inline constexpr uint32_t phy_sus(uint32_t value) noexcept {
    return hiword(0x1ffu, value);
}

/* The gate that feeds CLK_USBPHY0_REF, chosen by its mux. */
inline constexpr uint32_t usbphy0_ref_gate(uint32_t pmu_clksel8) noexcept {
    return (pmu_clksel8 & kSelUsbPhy0RefOsc) ? kGateXinOsc0UsbPhy0 : kGateClkRef24m;
}

enum class SuperSpeed { ready, off, stale };

/* `ready`: firmware ran the combphy USB3 init (port enabled, PLL locked). `off`: the port keeps
 * the value both drivers list as disabled (only USB 2.0 works). `stale`: the port is enabled but
 * the PHY is not locked, e.g. after U-Boot `usb stop` put combphy back in reset. */
inline constexpr SuperSpeed superspeed(uint32_t u3_port, uint32_t pipe_phy_status) noexcept {
    if ((u3_port & 0xffffu) != kU3PortEnabled) return SuperSpeed::off;
    return (pipe_phy_status & kPipePhyStatusBit) == 0u ? SuperSpeed::ready : SuperSpeed::stale;
}

inline constexpr uint32_t u3_port_disable() noexcept {
    return hiword(0xffffu, kU3PortDisabled);
}

inline constexpr uint32_t gctl_host(uint32_t gctl) noexcept {
    return (gctl & ~kGctlPrtCapMask) | kGctlPrtCapHost;
}

/* dwc3_hs_phy_setup() for UTMI+ 16 bit with snps,dis_u2_susphy_quirk. */
inline constexpr uint32_t gusb2phycfg_host(uint32_t reg) noexcept {
    reg &= ~(kU2PhyCfgSusPhy | kU2PhyCfgPhyIf16 | kU2PhyCfgTrdTimMask);
    return reg | kU2PhyCfgPhyIf16 | (kTrdTimUtmi16 << kU2PhyCfgTrdTimShift) | kU2PhyCfgEnblSlpm;
}

} // namespace ravyn::rk3568_usb
