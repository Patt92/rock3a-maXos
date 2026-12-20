/* Radxa ROCK 3A PCIe3x2 (RK3568 DesignWare root port) side of the NVMe driver.
 *
 * Requires the link U-Boot trained (see pcie_dwc_rk3568.hpp). The NVMe driver polls completions,
 * so no INTx, MSI or ITS setup is needed. DMA: the RC has no inbound translation and Linux uses
 * no dma-ranges for this controller, so bus addresses equal CPU physical addresses. XNU only
 * manages RAM below 0xf0000000 on this board (board_rock3a.py), so every buffer is below 4 GiB.
 * The PCIe port is not cache coherent; the driver already does explicit cache maintenance.
 */

#include "nvme_pcie_host.hpp"
#include "pcie2_diag.hpp"
#include "pcie_dwc_rk3568.hpp"
#include "vma2_kpi.hpp"

namespace ravyn::nvme_host {
namespace {
using namespace rk3568_pcie;

/* Device memory window for bus 1 config space through iATU region kAtuRegionCfg. */
struct EndpointConfig {
    MmioRegion window;
    uint32_t rd32(uint32_t off) const noexcept { return window.rd32(off); }
    void wr32(uint32_t off, uint32_t v) const noexcept { window.wr32(off, v); }
};

void log_link_down(uint32_t ltssm) noexcept {
    klog("[ROCK3A-NVME] PCIe3x2 link down (LTSSM_STATUS=0x%08x state=0x%02x). Run `pci enum` or "
         "`nvme scan` in U-Boot before booti; this driver does not power or train the link.\n",
         ltssm, ltssm & kLtssmStateMask);
}
} // namespace

bool attach(Endpoint &out) noexcept {
    // Check PIPE clocks and the PCIe3x2 power-up reset before reading a possibly gated APB.
    // Linux clk-rk3568.c: CLKGATE_CON(10/13); rk3568-cru.h: SRST_PCIE30X2_POWERUP = 193.
    MmioRegion cru{};
    if (!cru.map(0xfdd20000ULL, 0x1000u) || (cru.rd32(0x328u) & 3u) || (cru.rd32(0x334u) & 0x1fu) ||
        (cru.rd32(0x430u) & 2u)) {
        klog("[ROCK3A-NVME] PCIe3x2 clock gated or port in reset\n");
        return false;
    }
    MmioRegion apb{}, dbi{}, atu{};
    EndpointConfig cfg{};
    if (!apb.map(kApbPa, kApbSize) || !dbi.map(kDbiPa, kDbiHeaderSize) ||
        !atu.map(kDbiPa + kAtuUnrollOffset, kAtuSize) || !cfg.window.map(kCfgWindowPa, 0x1000u)) {
        klog("[ROCK3A-NVME] failed to map PCIe3x2 registers\n");
        return false;
    }

    // Firmware did the training; give an in-progress recovery a bounded 100 ms to settle.
    uint32_t ltssm = apb.rd32(kClientLtssmStatus);
    for (unsigned i = 0; i < 20 && ltssm != 0xffffffffu && !link_up(ltssm); ++i) {
        kpi_IODelay(5000u);
        ltssm = apb.rd32(kClientLtssmStatus);
    }
    if (!link_up(ltssm)) {
        log_link_down(ltssm);
        return false;
    }
    if (dbi.rd32(kIatuViewport) != 0xffffffffu) {
        klog("[ROCK3A-NVME] DWC iATU uses the legacy viewport layout; only the unrolled layout is "
             "supported\n");
        return false;
    }

    /* Root port: bus 0 -> 1, 32-bit MEM window = kMemWindow, no prefetchable window. */
    dbi.wr32(kCfgBusNumbersOff, bus_numbers(dbi.rd32(kCfgBusNumbersOff)));
    dbi.wr32(kCfgMemWindowOff, mem_window(kMemWindowPa, kMemWindowPa + kMemWindowSize - 1u));
    dbi.wr32(kCfgPrefWindowOff, kPrefWindowDisabled);
    dbi.wr32(kCfgPrefBaseUpperOff, 0u);
    dbi.wr32(kCfgPrefLimitUpperOff, 0u);
    const uint32_t rc_cmd = dbi.rd32(kCfgCmdOff);
    dbi.wr32(kCfgCmdOff, (rc_cmd & 0xffffu) | kCmdMemory | kCmdBusMaster);

    if (!program_outbound(atu, kAtuRegionCfg, kAtuTypeCfg0, kCfgWindowPa, kCfgWindowSize,
                          cfg_target(kSecondaryBus, 0u, 0u), kpi_IODelay) ||
        !program_outbound(atu, kAtuRegionMem, kAtuTypeMem, kMemWindowPa, kMemWindowSize, kMemWindowPa,
                          kpi_IODelay)) {
        klog("[ROCK3A-NVME] iATU region did not acknowledge disable/enable\n");
        return false;
    }

    const uint32_t pcie_cap = pcie2diag::find_cap(dbi, pcie2diag::kCapIdPcie);
    const uint32_t lnksta = pcie_cap ? (dbi.rd32(pcie_cap + pcie2diag::kPcieLnkCtlSta) >> 16) : 0u;
    const uint8_t link_gen = static_cast<uint8_t>(lnksta & 0xFu);
    const uint8_t link_width = static_cast<uint8_t>((lnksta >> 4) & 0x3Fu);

    const uint32_t id = cfg.rd32(kCfgIdOff);
    const uint32_t cls = cfg.rd32(kCfgClassOff) >> 8;
    if (id == 0xFFFFFFFFu || id == 0u || cls != kClassNvme) {
        klog("[ROCK3A-NVME] PCIe3x2 Gen%u x%u endpoint id=0x%08x class=0x%06x is not NVMe\n", link_gen,
             link_width, id, cls);
        return false;
    }

    /* Size and place BAR0 with decoding off. */
    const uint32_t cmd = cfg.rd32(kCfgCmdOff);
    cfg.wr32(kCfgCmdOff, cmd & ~static_cast<uint32_t>(kCmdDecodeMask) & 0xffffu);
    const uint32_t bar0_orig = cfg.rd32(kCfgBar0Off);
    const bool bar0_64 = ((bar0_orig >> 1) & 3u) == 2u;
    const uint32_t bar1_orig = bar0_64 ? cfg.rd32(kCfgBar1Off) : 0u;
    cfg.wr32(kCfgBar0Off, 0xffffffffu);
    if (bar0_64) cfg.wr32(kCfgBar1Off, 0xffffffffu);
    const uint32_t lo_rb = cfg.rd32(kCfgBar0Off);
    const uint32_t hi_rb = bar0_64 ? cfg.rd32(kCfgBar1Off) : 0u;
    const Bar0Plan plan = plan_bar0(lo_rb, hi_rb);
    if (!plan.ok || plan.is_64bit != bar0_64) {
        cfg.wr32(kCfgBar0Off, bar0_orig);
        if (bar0_64) cfg.wr32(kCfgBar1Off, bar1_orig);
        klog("[ROCK3A-NVME] BAR0 readback 0x%08x:%08x does not fit the %u MiB MEM window\n", hi_rb, lo_rb,
             static_cast<uint32_t>(kMemWindowSize >> 20));
        return false;
    }
    cfg.wr32(kCfgBar0Off, static_cast<uint32_t>(plan.pci_addr));
    if (plan.is_64bit) cfg.wr32(kCfgBar1Off, static_cast<uint32_t>(plan.pci_addr >> 32));
    if ((cfg.rd32(kCfgBar0Off) & ~0xfu) != plan.pci_addr || (bar0_64 && cfg.rd32(kCfgBar1Off) != 0u)) {
        klog("[ROCK3A-NVME] BAR0 did not latch; decoding stays disabled\n");
        return false;
    }
    cfg.wr32(kCfgCmdOff, (cmd & 0xfff8u) | kCmdMemory | kCmdBusMaster);
    if ((cfg.rd32(kCfgCmdOff) & kCmdDecodeMask) != (kCmdMemory | kCmdBusMaster)) return false;

    out.bar0_pa = plan.pci_addr;
    out.bar0_bytes = static_cast<uint32_t>(plan.size);
    out.id = id;
    out.link_gen = link_gen;
    out.link_width = link_width;
    klog("[ROCK3A-NVME] PCIe3x2 Gen%u x%u %04x:%04x BAR0=0x%llx (%llu KiB)\n", link_gen, link_width,
         id & 0xffffu, id >> 16, plan.pci_addr, plan.size >> 10);
    return true;
}

uint64_t dma_addr(uint64_t phys) noexcept {
    return phys;
}

/* The ROCK 3A has no storage-activity LED (its user LED on GPIO0_B7 has no driver here). */
void activity() noexcept {}

const char *link_name() noexcept {
    return "PCIe3x2";
}

} // namespace ravyn::nvme_host
