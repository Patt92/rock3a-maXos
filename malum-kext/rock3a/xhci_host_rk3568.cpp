/* Radxa ROCK 3A (RK3568) side of the xHCI driver: the two on-chip DWC3 cores (usb_rk3568.hpp).
 *
 * Bring-up contract: this file does not depend on U-Boot `usb start`. Upstream U-Boot binds only
 * usb_host1_xhci (usb_host0_xhci is dr_mode "otg", which dwc3-generic does not bind as a host), and
 * its OHCI/EHCI/xHCI drivers lack DM_FLAG_OS_PREPARE, so after `usb start` they keep running across
 * booti with rings in memory XNU now owns. Instead, per controller, this file opens the CRU clock
 * gates and reset, drives the VBUS GPIO, hands the usb2phy0 port's suspend control to the controller
 * and puts the core in host mode with the DT's UTMI+ 16-bit setup. That gives USB 2.0 (high, full and
 * low speed). SuperSpeed needs the naneng combphy initialised (100 MHz reference, PHY tuning, PIPE
 * select), which only U-Boot does here: it is used when firmware left it enabled and locked.
 *
 * The OTG controller is off unless `rock3a_usb_otg=1`: forcing host mode drives 5 V onto that port,
 * which must not happen while it is cabled to another host. The black USB 2.0 ports hang off
 * EHCI/OHCI (usb2phy1), not xHCI, and are not supported.
 *
 * Interrupts: none. SPI 169/170 stay unused; xhci_rp1.cpp polls the event rings.
 * DMA: the controllers are not cache coherent (no dma-coherent in rk356x-base.dtsi) and have no
 * dma-ranges, so bus address == CPU physical address; XNU RAM ends below 0xf0000000 (board_rock3a.py).
 * The rings are uncached ml_io_map aliases and bulk buffers get explicit cache maintenance in
 * xhci_rp1.cpp; sync_for_cpu() covers the HID report buffers IOHIDDevice reads through the cache.
 */

#include "xhci_host.hpp"
#include "usb_rk3568.hpp"
#include "vma2_kpi.hpp"

namespace ravyn::xhci_host {
namespace {
using namespace rk3568_usb;

struct SocRegs {
    bool mapped;
    bool failed;
    MmioRegion cru, pmucru, pmugrf, gpio0, usbgrf, pipegrf;
};
SocRegs g_soc{};

bool map_soc() noexcept {
    if (g_soc.mapped) return true;
    if (g_soc.failed) return false;
    if (!g_soc.cru.map(kCruPa, kSmallMapSize) || !g_soc.pmucru.map(kPmuCruPa, kSmallMapSize) ||
        !g_soc.pmugrf.map(kPmuGrfPa, kSmallMapSize) || !g_soc.gpio0.map(kGpio0Pa, kSmallMapSize) ||
        !g_soc.usbgrf.map(kUsb2Phy0GrfPa, kSmallMapSize) || !g_soc.pipegrf.map(kPipeGrfPa, kSmallMapSize)) {
        klog("[ROCK3A-USB] failed to map CRU/GRF/GPIO0 registers\n");
        g_soc.failed = true;
        return false;
    }
    g_soc.mapped = true;
    return true;
}

uint32_t boot_arg(const char *name, uint32_t fallback) noexcept {
    uint32_t v = fallback;
    if (!kpi_PE_parse_boot_argn(name, &v, sizeof(v))) return fallback;
    return v;
}

/* Clears any of `bits` set in a write-masked gate or reset register; false if one stays set. */
bool clear_and_check(const MmioRegion &r, uint32_t off, uint32_t bits, uint32_t idx,
                     const char *what) noexcept {
    const uint32_t set = r.rd32(off) & bits;
    if (!set) return true;
    r.wr32(off, clear_bits(set));
    const uint32_t left = r.rd32(off) & bits;
    klog("[ROCK3A-USB] xHCI%u: %s bits 0x%x were set, now 0x%x\n", idx, what, set, left);
    return left == 0u;
}

bool enable_vbus(uint32_t idx, uint8_t pin) noexcept {
    static_assert(iomux_h_pin(kControllers[0].vbus_pin) && iomux_h_pin(kControllers[1].vbus_pin));
    if (!clear_and_check(g_soc.pmucru, kPmuClkGateCon1, kGatePclkGpio0, idx, "PMU_CLKGATE_CON1 (pclk_gpio0)"))
        return false;
    const uint32_t version = g_soc.gpio0.rd32(kGpioVersionId);
    if (!known_gpio_version(version)) {
        klog("[ROCK3A-USB] xHCI%u: GPIO0 version 0x%08x is not a Rockchip GPIO v2; VBUS not driven\n", idx,
             version);
        return false;
    }
    g_soc.pmugrf.wr32(kPmuGrfGpio0aIomuxH, iomux_gpio(pin));
    /* Output value first, then direction, as gpio-rockchip.c direction_output() does. */
    g_soc.gpio0.wr32(kGpioSwPortDrL, gpio_out_high(pin));
    g_soc.gpio0.wr32(kGpioSwPortDdrL, gpio_out_high(pin));
    return true;
}

const char *superspeed_name(SuperSpeed s) noexcept {
    switch (s) {
    case SuperSpeed::ready:
        return "SuperSpeed enabled (combphy set up by firmware)";
    case SuperSpeed::off:
        return "USB 2.0 only (combphy not set up for USB3)";
    case SuperSpeed::stale:
        return "USB 2.0 only (USB3 port was enabled but combphy PLL lock unconfirmed; port disabled)";
    }
    return "?";
}

} // namespace

const bool kEnableInterrupts = false;

const Names kNames = {
    .bus = "RK3568",
    .provider_class = "RavynRK3568USBHost",
    .manufacturer = "Project Malum RK3568 USB",
    .keyboard = "RK3568 USB Keyboard",
    .mouse = "RK3568 USB Mouse",
    .hid = "RK3568 USB HID Device",
    .storage_product = "RK3568 USB Storage",
    .storage_description = "RK3568 USB 3.0 Mass Storage",
};

uint64_t controller_base(uint32_t idx) noexcept {
    if (idx >= kMaxControllers) return 0u;
    const Controller &c = kControllers[idx];
    if (boot_arg("rock3a_usb", 1u) == 0u) {
        klog("[ROCK3A-USB] xHCI%u (%s) disabled by rock3a_usb=0\n", idx, c.dt_name);
        return 0u;
    }
    if (idx == 0u && boot_arg("rock3a_usb_otg", 0u) != 1u) {
        klog("[ROCK3A-USB] xHCI0 (%s, %s port) left alone; rock3a_usb_otg=1 forces host mode and VBUS\n",
             c.dt_name, c.port);
        return 0u;
    }
    if (!map_soc()) return 0u;

    /* Clock gates, then reset, in the order Linux and U-Boot's dwc3 glue use. */
    if (!clear_and_check(g_soc.cru, kCruClkGateCon10, c.clk_gate_bits, idx, "CLKGATE_CON10 (USB3/PIPE)") ||
        !clear_and_check(g_soc.cru, kCruSoftRstCon9, c.reset_bit, idx, "SOFTRST_CON9 (SRST_USB3OTG)") ||
        !clear_and_check(g_soc.pmucru, kPmuClkGateCon2, usbphy0_ref_gate(g_soc.pmucru.rd32(kPmuClkSelCon8)),
                         idx, "PMU_CLKGATE_CON2 (usbphy0 ref)")) {
        klog("[ROCK3A-USB] xHCI%u (%s): clock or reset did not release; controller not used\n", idx,
             c.dt_name);
        return 0u;
    }
    // As in rockchip_usb2phy_clk480m_prepare(), ungate the shared 480 MHz clock first.
    if (g_soc.usbgrf.rd32(kPhyClock) & kClockOff) {
        if (!clear_and_check(g_soc.usbgrf, kPhyClock, kClockOff, idx, "USB2PHY0 clkout")) return 0u;
        udelay(1300u);
    }

    /* phy-rockchip-inno-usb2.c power_on: leave suspend to the controller, then wait 1.5-2 ms for the
     * UTMI clock. U-Boot `usb stop` leaves the port suspended, so this is done every time. */
    g_soc.usbgrf.wr32(c.phy_sus_off, phy_sus(c.phy_sus_on));
    udelay(2000u);

    const uint32_t port = g_soc.pipegrf.rd32(c.u3_port_off);
    SuperSpeed ss = SuperSpeed::off;
    if ((port & 0xffffu) == kU3PortEnabled) {
        // Never sample the shared combphy through a gated PCLK or while in reset.
        // clk-rk3568.c CLKGATE_CON(34)[4:5], rk3568-cru.h SRST_PIPEPHY0/1 = 453/455.
        const bool accessible = !(g_soc.cru.rd32(0x388u) & (1u << (4u + idx))) &&
                                !(g_soc.cru.rd32(0x470u) & (1u << (5u + 2u * idx)));
        MmioRegion phy_grf{};
        ss = accessible && phy_grf.map(c.pipe_phy_grf, kSmallMapSize)
                 ? superspeed(port, phy_grf.rd32(kPipePhyStatus))
                 : SuperSpeed::stale;
    }
    if (ss == SuperSpeed::stale) g_soc.pipegrf.wr32(c.u3_port_off, u3_port_disable());

    /* Host mode before the first xHCI register access: the OTG core's reset mode is not known here. */
    MmioRegion dwc{};
    if (!dwc.map(c.base, 0x10000u)) {
        klog("[ROCK3A-USB] xHCI%u: failed to map 0x%llx\n", idx, c.base);
        return 0u;
    }
    const uint32_t id = dwc.rd32(kDwc3Id);
    if (!dwc3_id(id)) {
        klog("[ROCK3A-USB] xHCI%u: unexpected DWC3 ID 0x%08x, skipping\n", idx, id);
        return 0u;
    }
    if (!enable_vbus(idx, c.vbus_pin)) return 0u;
    dwc.wr32(kDwc3Gctl, gctl_host(dwc.rd32(kDwc3Gctl)));
    dwc.wr32(kDwc3Gusb2PhyCfg0, gusb2phycfg_host(dwc.rd32(kDwc3Gusb2PhyCfg0)));
    klog(
        "[ROCK3A-USB] xHCI%u %s (%s port) @ 0x%llx: VBUS GPIO0_A%u on, GCTL=0x%08x GUSB2PHYCFG0=0x%08x, %s\n",
        idx, c.dt_name, c.port, c.base, c.vbus_pin, dwc.rd32(kDwc3Gctl), dwc.rd32(kDwc3Gusb2PhyCfg0),
        superspeed_name(ss));
    return c.base;
}

uint64_t dma_addr(uint64_t phys) noexcept {
    return phys;
}

/* Host mode and the PHY interface are set in controller_base(), before the xHCI capability read. */
void dwc3_before_reset(const MmioRegion &, uint8_t, uint32_t) noexcept {}

/* HCRST is not expected to touch the DWC3 globals; the read-back shows it if it does. */
void dwc3_after_reset(const MmioRegion &mmio, uint8_t idx, uint32_t snpsid) noexcept {
    klog("[ROCK3A-USB] xHCI%u after HCRST: GSNPSID=0x%08x GCTL=0x%08x GUSB2PHYCFG0=0x%08x "
         "GUSB3PIPECTL0=0x%08x\n",
         idx, snpsid, mmio.rd32(kDwc3Gctl), mmio.rd32(kDwc3Gusb2PhyCfg0), mmio.rd32(kDwc3Gusb3PipeCtl0));
}

/* The controller wrote the report straight to RAM; drop any line the CPU cached from an earlier
 * report. The CPU never writes this buffer through a cacheable mapping, so the clean half is a
 * no-op, and maintenance by this VA covers the physical descriptor's alias (Cortex-A55 data caches
 * are physically indexed and tagged). */
void sync_for_cpu(IOBufferMemoryDescriptor *buffer, uint32_t len) noexcept {
    if (!buffer || !len) return;
    if (void *va = kpi_IOBufferMemoryDescriptor_getBytesNoCopy(buffer)) cpu_cache_clean_inv(va, len);
}

} // namespace ravyn::xhci_host
