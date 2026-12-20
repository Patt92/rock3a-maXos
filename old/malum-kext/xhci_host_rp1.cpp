/* Raspberry Pi 5 side of the xHCI driver: the two RP1 Synopsys DWC3 cores at RP1 BAR1 + 0x200000 and
 * + 0x300000, reached through the BCM2712 PCIe2 hole-free 64 GiB inbound DMA window
 * (0x10_0000_0000 -> host 0x0). The DWC3 setup is moved unchanged from xhci_rp1.cpp init_controller(). */

#include "xhci_host.hpp"
#include "dwc3_quirks.hpp"
#include "eth_rp1_macb.hpp"
#include "vma2_kpi.hpp"

namespace ravyn::xhci_host {
namespace {

inline constexpr uint64_t kRp1DmaHiMask = 0x1000000000ULL; /* RC_BAR4 64 GiB @ 0x10_0000_0000 */

/* Synopsys DWC3 global registers (relative to controller base) */
inline constexpr uint32_t kDwc3Gsbuscfg0 = 0xC100u;
inline constexpr uint32_t kDwc3Gsbuscfg1 = 0xC104u;
inline constexpr uint32_t kDwc3Gctl = 0xC110u;

bool quirks_enabled() noexcept {
    uint32_t quirks_arg = 1u;
    kpi_PE_parse_boot_argn("malum_usb_quirks", &quirks_arg, sizeof(quirks_arg));
    return quirks_arg != 0u;
}

} // namespace

const bool kEnableInterrupts = true;

const Names kNames = {
    .bus = "RP1",
    .provider_class = "RavynRP1USBHost",
    .manufacturer = "Project Malum RP1 USB",
    .keyboard = "RP1 USB Keyboard",
    .mouse = "RP1 USB Mouse",
    .hid = "RP1 USB HID Device",
    .storage_product = "RP1 USB Storage",
    .storage_description = "RP1 USB 3.0 Mass Storage",
};

uint64_t controller_base(uint32_t idx) noexcept {
    if (idx >= kMaxControllers) return 0u;
    return ravyn::eth::rp1_bar1_phys() + (idx == 0u ? 0x200000ULL : 0x300000ULL);
}

uint64_t dma_addr(uint64_t phys) noexcept {
    return phys | kRp1DmaHiMask;
}

/* Configure Synopsys DWC3 global registers (rp1.dtsi: host mode + axi-pipe-limit=8).
 * malum_usb_quirks=0 restores the earlier values exactly (pipe field 8, no quirk bits). */
void dwc3_before_reset(const MmioRegion &mmio, uint8_t, uint32_t snpsid) noexcept {
    const bool quirks = quirks_enabled();
    if ((snpsid >> 16) == 0x5533u || (snpsid >> 16) == 0x3331u) {
        uint32_t gctl = mmio.rd32(kDwc3Gctl);
        gctl = (gctl & ~(3u << 12)) | (1u << 12); /* PRTCAPDIR = Host */
        mmio.wr32(kDwc3Gctl, gctl);
        mmio.wr32(kDwc3Gsbuscfg0, (mmio.rd32(kDwc3Gsbuscfg0) & ~0xFFu) | 0x0Eu);
        /* The field holds the limit minus one: the DT's limit of 8 is written as 7. */
        const uint32_t bus1 = mmio.rd32(kDwc3Gsbuscfg1);
        mmio.wr32(kDwc3Gsbuscfg1, quirks ? dwc3::gsbuscfg1_with_pipe_limit(bus1, dwc3::kAxiPipeLimit)
                                         : ((bus1 & ~0xF00u) | (dwc3::kLegacyPipeField << 8)));
    }
}

/* Pi 5 DT quirk bits (dwc3_quirks.hpp), applied after HCRST and before Run/Stop so they hold
 * whether or not the reset touches the global block. DWC_usb3 only: the GTXTHRCFG layout
 * differs on DWC_usb31/32. The log shows the read-back so a missing bit is visible. */
void dwc3_after_reset(const MmioRegion &mmio, uint8_t idx, uint32_t snpsid) noexcept {
    const bool quirks = quirks_enabled();
    if (quirks && dwc3::is_dwc_usb3(snpsid)) {
        const uint32_t bus1_was = mmio.rd32(dwc3::kGsbuscfg1);
        mmio.wr32(dwc3::kGsbuscfg1, dwc3::gsbuscfg1_with_pipe_limit(bus1_was, dwc3::kAxiPipeLimit));
        mmio.wr32(dwc3::kGtxthrcfg, dwc3::gtxthrcfg_host(mmio.rd32(dwc3::kGtxthrcfg)));
        mmio.wr32(dwc3::kGusb3pipectl0, dwc3::pipectl_with_quirks(mmio.rd32(dwc3::kGusb3pipectl0)));
        if (dwc3::has_guctl1(snpsid))
            mmio.wr32(dwc3::kGuctl1, dwc3::guctl1_with_quirks(mmio.rd32(dwc3::kGuctl1)));
        klog("[RAVYN-USB] xHCI%u DWC3 quirks: GSBUSCFG1 0x%08x->0x%08x GTXTHRCFG=0x%08x GUCTL1=0x%08x "
             "GUSB3PIPECTL0=0x%08x\n",
             idx, bus1_was, mmio.rd32(dwc3::kGsbuscfg1), mmio.rd32(dwc3::kGtxthrcfg),
             mmio.rd32(dwc3::kGuctl1), mmio.rd32(dwc3::kGusb3pipectl0));
    } else {
        klog("[RAVYN-USB] xHCI%u DWC3 quirks skipped (%s, GSNPSID=0x%08x)\n", idx,
             quirks ? "not DWC_usb3" : "malum_usb_quirks=0", snpsid);
    }
}

/* The Pi 5 path has always handed report buffers to IOHIDDevice without CPU cache maintenance and
 * is hardware-verified that way; it stays unchanged. */
void sync_for_cpu(IOBufferMemoryDescriptor *, uint32_t) noexcept {}

} // namespace ravyn::xhci_host
