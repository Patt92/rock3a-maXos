#pragma once
/* RK3568 PCIe3x2 root port (Synopsys DesignWare PCIe RC, Rockchip "rockchip,rk3568-pcie").
 *
 * Bring-up contract: U-Boot trains the link before booti (`pci enum` / `nvme scan`): power
 * domain, clocks, PCIe 3.0 PHY, 3V3 regulator GPIO and PERST# are not touched here. This file
 * re-programs only the root port's bridge header and two outbound iATU regions, then assigns the
 * endpoint's BAR0 itself, so it does not depend on U-Boot's bus or BAR numbering.
 *
 * Addresses: Linux arch/arm64/boot/dts/rockchip/rk3568.dtsi (pcie3x2: reg dbi/apb/config, ranges).
 * Registers: Linux drivers/pci/controller/dwc/pcie-designware.h and pcie-dw-rockchip.c.
 * Everything below is deterministic; the templates take any type with rd32/wr32(uint32_t) so the
 * host tests can drive them with a fake register file.
 */

#include <stdint.h>

namespace ravyn::rk3568_pcie {

inline constexpr uint64_t kApbPa = 0xfe280000ULL; /* Rockchip client (glue) registers */
inline constexpr uint32_t kApbSize = 0x10000u;
inline constexpr uint64_t kDbiPa = 0x3c0800000ULL; /* DWC DBI: RC type-1 header at offset 0 */
inline constexpr uint32_t kDbiHeaderSize = 0x1000u;
inline constexpr uint32_t kAtuUnrollOffset = 0x300000u; /* DEFAULT_DBI_ATU_OFFSET */
inline constexpr uint32_t kAtuSize = 0x1000u;

/* CPU windows. Both are identity mapped (PCI address == CPU address), as in the Linux ranges. */
inline constexpr uint64_t kCfgWindowPa = 0xf0000000ULL;
inline constexpr uint64_t kCfgWindowSize = 0x100000ULL;
inline constexpr uint64_t kMemWindowPa = 0xf0200000ULL; /* 32-bit non-prefetchable MEM */
inline constexpr uint64_t kMemWindowSize = 0x1e00000ULL;

/* PCIE_CLIENT_LTSSM_STATUS: smlh_link_up | rdlh_link_up */
inline constexpr uint32_t kClientLtssmStatus = 0x300u;
inline constexpr uint32_t kLinkUpMask = 3u << 16;
inline constexpr uint32_t kLtssmStateMask = 0x3fu;

/* Legacy iATU viewport register reads all-ones when the unrolled iATU layout is in use. */
inline constexpr uint32_t kIatuViewport = 0x900u;

inline constexpr uint32_t kAtuCtrl1 = 0x00u;
inline constexpr uint32_t kAtuCtrl2 = 0x04u;
inline constexpr uint32_t kAtuLowerBase = 0x08u;
inline constexpr uint32_t kAtuUpperBase = 0x0cu;
inline constexpr uint32_t kAtuLimit = 0x10u;
inline constexpr uint32_t kAtuLowerTarget = 0x14u;
inline constexpr uint32_t kAtuUpperTarget = 0x18u;
inline constexpr uint32_t kAtuUpperLimit = 0x20u;
inline constexpr uint32_t kAtuEnable = 1u << 31;
inline constexpr uint32_t kAtuTypeMem = 0x0u;
inline constexpr uint32_t kAtuTypeCfg0 = 0x4u;
/* Only regions 0 and 1 are used: the DT declares num-ob-windows = 2 for this controller. */
inline constexpr uint32_t kAtuRegionCfg = 0u;
inline constexpr uint32_t kAtuRegionMem = 1u;

inline constexpr uint8_t kSecondaryBus = 1u;

/* Type-1 / type-0 header offsets and bits */
inline constexpr uint32_t kCfgIdOff = 0x00u;
inline constexpr uint32_t kCfgCmdOff = 0x04u;
inline constexpr uint32_t kCfgClassOff = 0x08u;
inline constexpr uint32_t kCfgBar0Off = 0x10u;
inline constexpr uint32_t kCfgBar1Off = 0x14u;
inline constexpr uint32_t kCfgBusNumbersOff = 0x18u;
inline constexpr uint32_t kCfgMemWindowOff = 0x20u;
inline constexpr uint32_t kCfgPrefWindowOff = 0x24u;
inline constexpr uint32_t kCfgPrefBaseUpperOff = 0x28u;
inline constexpr uint32_t kCfgPrefLimitUpperOff = 0x2cu;
inline constexpr uint16_t kCmdMemory = 1u << 1;
inline constexpr uint16_t kCmdBusMaster = 1u << 2;
inline constexpr uint16_t kCmdDecodeMask = 0x7u; /* I/O | memory | bus master */
inline constexpr uint32_t kClassNvme = 0x010802u;

inline constexpr bool link_up(uint32_t ltssm_status) noexcept {
    return ltssm_status != 0xffffffffu && (ltssm_status & kLinkUpMask) == kLinkUpMask;
}

/* CFG0 target for bus/device/function (ATU_BUS/ATU_DEV/ATU_FUNC) */
inline constexpr uint32_t cfg_target(uint8_t bus, uint8_t dev, uint8_t fn) noexcept {
    return (static_cast<uint32_t>(bus) << 24) | (static_cast<uint32_t>(dev & 0x1fu) << 19) |
           (static_cast<uint32_t>(fn & 0x7u) << 16);
}

/* Primary 0, secondary = subordinate = kSecondaryBus; keeps the latency timer byte. */
inline constexpr uint32_t bus_numbers(uint32_t current) noexcept {
    return (current & 0xff000000u) | (static_cast<uint32_t>(kSecondaryBus) << 16) |
           (static_cast<uint32_t>(kSecondaryBus) << 8);
}

/* Non-prefetchable memory base/limit register for [base, limit] (1 MiB granularity). */
inline constexpr uint32_t mem_window(uint64_t base, uint64_t limit) noexcept {
    return static_cast<uint32_t>(((limit >> 16) & 0xfff0u) << 16) |
           static_cast<uint32_t>((base >> 16) & 0xfff0u);
}

/* Prefetchable window disabled: base 0xfff00000 above limit 0. */
inline constexpr uint32_t kPrefWindowDisabled = 0x0000fff0u;

struct Bar0Plan {
    bool ok;
    bool is_64bit;
    uint64_t size;
    uint64_t pci_addr; /* == CPU address (identity MEM window) */
};

/* Size BAR0 from the read-back after writing all ones (hi_readback is ignored for 32-bit BARs)
 * and place it, naturally aligned, in the MEM window. Rejects I/O, reserved-type and
 * non-power-of-two BARs, and BARs that do not fit. */
inline constexpr Bar0Plan plan_bar0(uint32_t lo_readback, uint32_t hi_readback) noexcept {
    Bar0Plan p{false, false, 0u, 0u};
    if ((lo_readback & 1u) != 0u) return p; /* I/O BAR */
    const uint32_t type = (lo_readback >> 1) & 3u;
    if (type != 0u && type != 2u) return p;
    p.is_64bit = type == 2u;
    uint64_t mask = lo_readback & ~0xfULL;
    mask |= p.is_64bit ? (static_cast<uint64_t>(hi_readback) << 32) : 0xffffffff00000000ULL;
    if ((mask & 0xffffffffULL) == 0u) return p; /* unimplemented or > 4 GiB */
    p.size = ~mask + 1ULL;
    if (p.size < 0x2000u || (p.size & (p.size - 1ULL)) != 0u || p.size > kMemWindowSize) return p;
    const uint64_t base = (kMemWindowPa + p.size - 1ULL) & ~(p.size - 1ULL);
    if (base + p.size > kMemWindowPa + kMemWindowSize) return p;
    p.pci_addr = base;
    p.ok = true;
    return p;
}

// A disabled or missing register bank may return all ones. It is not proof of ENABLE.
// Match Linux dw_pcie_prog_outbound_atu: five samples, separated by 9 ms, immediate fast path.
template <class Atu, class Delay>
bool atu_ready(const Atu &atu, uint32_t reg, bool enabled, Delay delay) noexcept {
    for (unsigned i = 0; i < 5; ++i) {
        if (i) delay(9000u);
        const uint32_t value = atu.rd32(reg);
        if (value == 0xffffffffu) return false;
        if (bool(value & kAtuEnable) == enabled) return true;
    }
    return false;
}

/* Program and enable one outbound iATU region. `atu` addresses the unrolled iATU block.
 * Returns false when the enable bit does not read back (bounded, like dw_pcie_prog_outbound_atu). */
template <class Atu, class Delay>
bool program_outbound(const Atu &atu, uint32_t index, uint32_t type, uint64_t cpu_addr, uint64_t size,
                      uint64_t pci_addr, Delay delay) noexcept {
    if (index > kAtuRegionMem || size == 0 || cpu_addr > 0xffffffffULL ||
        size - 1u > 0xffffffffULL - cpu_addr || pci_addr > ~0ULL - (size - 1u))
        return false;
    const uint32_t r = index << 9;
    const uint64_t limit = cpu_addr + size - 1ULL;
    atu.wr32(r + kAtuCtrl2, 0u);
    if (!atu_ready(atu, r + kAtuCtrl2, false, delay)) return false;
    atu.wr32(r + kAtuLowerBase, static_cast<uint32_t>(cpu_addr));
    atu.wr32(r + kAtuUpperBase, static_cast<uint32_t>(cpu_addr >> 32));
    atu.wr32(r + kAtuLimit, static_cast<uint32_t>(limit));
    atu.wr32(r + kAtuUpperLimit, static_cast<uint32_t>(limit >> 32));
    atu.wr32(r + kAtuLowerTarget, static_cast<uint32_t>(pci_addr));
    atu.wr32(r + kAtuUpperTarget, static_cast<uint32_t>(pci_addr >> 32));
    atu.wr32(r + kAtuCtrl1, type);
    atu.wr32(r + kAtuCtrl2, kAtuEnable);
    return atu_ready(atu, r + kAtuCtrl2, true, delay);
}

} // namespace ravyn::rk3568_pcie
