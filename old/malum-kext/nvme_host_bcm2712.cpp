/* Raspberry Pi 5 PCIe1 (BCM2712 x1 root complex) side of the NVMe driver. Moved unchanged from
 * nvme_bcm2712.cpp register_nvme(). */

#include "nvme_pcie_host.hpp"
#include "boot_device.hpp"
#include "led_bcm2712.hpp"
#include "malum_platform.hpp"
#include "pcie_bcm2712.hpp"
#include "vma2_kpi.hpp"

namespace ravyn::nvme_host {
namespace {
inline constexpr uint32_t kPcieStatusPhylinkup = (1u << 4);
inline constexpr uint32_t kPcieStatusDlActive = (1u << 5);
inline constexpr uint32_t kPcieCapLinkStatusOff = 0xBCu;
} // namespace

bool attach(Endpoint &out) noexcept {
    MmioRegion rc{};
    if (!rc.map(platform::kPcie1RcBase, 0x10000u)) return false;

    const uint32_t pcie_st = rc.rd32(platform::kPcieMiscPcieStatus);
    if ((pcie_st & (kPcieStatusPhylinkup | kPcieStatusDlActive)) !=
        (kPcieStatusPhylinkup | kPcieStatusDlActive)) {
        /* Speed limit: boot-arg pi5_pcie_gen=1..3 wins, then config.txt dtparam=pciex1_gen
         * (firmware FDT max-link-speed, as Linux brcm_pcie_set_gen() uses it), then Gen 2. */
        const uint32_t dt_gen = bootdev::pcie1_link_speed();
        uint32_t gen = 0u;
        const bool from_arg =
            kpi_PE_parse_boot_argn("pi5_pcie_gen", &gen, sizeof(gen)) && gen >= 1u && gen <= 3u;
        if (!from_arg) gen = dt_gen ? dt_gen : 2u;
        klog("[PI5-NVME] PCIe1 link down (status=0x%08x); bringing up RC at Gen%u (%s)\n", pcie_st, gen,
             from_arg ? "pi5_pcie_gen"
             : dt_gen ? "dtparam=pciex1_gen"
                      : "default");
        if (!pcie::bring_up_pcie1(rc, static_cast<uint8_t>(gen))) {
            klog("[PI5-NVME] PCIe1 bring-up failed (no NVMe SSD attached?)\n");
            return false;
        }
    }

    const uint32_t lnksta = rc.rd32(kPcieCapLinkStatusOff) >> 16;
    const uint8_t link_gen = static_cast<uint8_t>(lnksta & 0xFu);
    const uint8_t link_width = static_cast<uint8_t>((lnksta >> 4) & 0x3Fu);

    /* Program proven BCM2712 64 GiB hole-free inbound DMA (RC_BAR4=0x15 + UBUS_BAR4_REMAP) */
    platform::configure_bcm2712_inbound_dma(rc);

    const uint32_t id = pcie::ep_rd32(rc, 0x00u);
    const uint32_t cls = pcie::ep_rd32(rc, 0x08u);
    if (id == 0xFFFFFFFFu || id == 0u || ((cls >> 8) & 0xFFFFFFu) != 0x010802u) {
        klog("[PI5-NVME] PCIe1 Gen%u x%u endpoint id=0x%08x class=0x%06x is not NVMe\n", link_gen, link_width,
             id, (cls >> 8) & 0xFFFFFFu);
        return false;
    }

    const uint32_t cmd_reg = pcie::ep_rd32(rc, 0x04u);
    pcie::ep_wr32(rc, 0x04u, (cmd_reg & 0xFFFFu) | 0x0006u);

    const uint32_t bar0_lo = pcie::ep_rd32(rc, 0x10u) & ~0xFu;
    const uint32_t bar0_hi = pcie::ep_rd32(rc, 0x14u);
    uint64_t bar0_pa = (static_cast<uint64_t>(bar0_hi) << 32) | bar0_lo;
    if (bar0_pa < platform::kPcie1MemBase) bar0_pa = platform::kPcie1MemBase | (bar0_pa & 0xFFFFFFFu);

    out.bar0_pa = bar0_pa;
    out.bar0_bytes = 0x10000u; // Existing Pi mapping.
    out.id = id;
    out.link_gen = link_gen;
    out.link_width = link_width;
    return true;
}

uint64_t dma_addr(uint64_t phys) noexcept {
    return platform::phys_to_bcm2712_dma(phys);
}

void activity() noexcept {
    led::activity();
}

const char *link_name() noexcept {
    return "PCIe1";
}

} // namespace ravyn::nvme_host
