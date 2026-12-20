// Host driver for malum-kext/rock3a/pcie_dwc_rk3568.hpp (run by tests/test_rock3a.py).
#include "rock3a/pcie_dwc_rk3568.hpp"

#include <cstdio>
#include <cstring>
#include <map>

using namespace ravyn::rk3568_pcie;

#define CHECK(cond)                                                                                          \
    do {                                                                                                     \
        if (!(cond)) {                                                                                       \
            std::printf("FAIL %s:%d %s\n", __FILE__, __LINE__, #cond);                                       \
            return 1;                                                                                        \
        }                                                                                                    \
    } while (0)

namespace {

struct FakeAtu {
    mutable std::map<uint32_t, uint32_t> regs;
    bool sticky_disabled = false; /* enable bit never reads back */
    uint32_t rd32(uint32_t off) const {
        const uint32_t v = regs[off];
        return sticky_disabled && (off & 0x1ffu) == kAtuCtrl2 ? (v & ~kAtuEnable) : v;
    }
    void wr32(uint32_t off, uint32_t v) const { regs[off] = v; }
};

int bar_plans() {
    /* 16 KiB 64-bit non-prefetchable BAR (typical NVMe) */
    Bar0Plan p = plan_bar0(0xffffc004u, 0xffffffffu);
    CHECK(p.ok && p.is_64bit && p.size == 0x4000u && p.pci_addr == kMemWindowPa);
    /* 32-bit 64 KiB BAR */
    p = plan_bar0(0xffff0000u, 0u);
    CHECK(p.ok && !p.is_64bit && p.size == 0x10000u && p.pci_addr == kMemWindowPa);
    /* 4 MiB BAR is placed naturally aligned inside the window */
    p = plan_bar0(0xffc00004u, 0xffffffffu);
    CHECK(p.ok && p.size == 0x400000u && p.pci_addr == 0xf0400000u && (p.pci_addr % p.size) == 0u);
    CHECK(p.pci_addr + p.size <= kMemWindowPa + kMemWindowSize);
    return 0;
}

int bar_rejects() {
    CHECK(!plan_bar0(0xfffff000u, 0u).ok);          // no space for NVMe doorbells
    CHECK(!plan_bar0(0xffffff01u, 0u).ok);          /* I/O BAR */
    CHECK(!plan_bar0(0xfffff002u, 0u).ok);          /* reserved type 1 */
    CHECK(!plan_bar0(0x00000000u, 0u).ok);          /* unimplemented */
    CHECK(!plan_bar0(0x00000004u, 0xfffffff0u).ok); /* 64-bit BAR larger than 4 GiB */
    CHECK(!plan_bar0(0xfe000004u, 0xffffffffu).ok); /* 32 MiB > 30 MiB window */
    CHECK(!plan_bar0(0xfff0f000u, 0u).ok);          /* not a power of two */
    return 0;
}

int bridge_values() {
    CHECK(mem_window(kMemWindowPa, kMemWindowPa + kMemWindowSize - 1u) == 0xf1f0f020u);
    CHECK(bus_numbers(0x0000ff00u) == 0x00010100u);
    CHECK(bus_numbers(0x40ff0000u) == 0x40010100u); /* latency timer byte kept */
    CHECK(cfg_target(1u, 0u, 0u) == 0x01000000u);
    CHECK(cfg_target(1u, 31u, 7u) == 0x01ff0000u);
    CHECK(link_up(0x00030011u));
    CHECK(!link_up(0xffffffffu));
    CHECK(!link_up(0x00010011u));
    CHECK(!link_up(0x00020011u));
    return 0;
}

int atu_program() {
    unsigned waited = 0;
    auto delay = [&](unsigned us) { waited += us; };
    FakeAtu atu;
    CHECK(
        program_outbound(atu, kAtuRegionMem, kAtuTypeMem, kMemWindowPa, kMemWindowSize, kMemWindowPa, delay));
    const uint32_t r = kAtuRegionMem << 9;
    CHECK(atu.regs[r + kAtuLowerBase] == 0xf0200000u && atu.regs[r + kAtuUpperBase] == 0u);
    CHECK(atu.regs[r + kAtuLimit] == 0xf1ffffffu && atu.regs[r + kAtuUpperLimit] == 0u);
    CHECK(atu.regs[r + kAtuLowerTarget] == 0xf0200000u && atu.regs[r + kAtuUpperTarget] == 0u);
    CHECK(atu.regs[r + kAtuCtrl1] == kAtuTypeMem && atu.regs[r + kAtuCtrl2] == kAtuEnable);

    FakeAtu cfg;
    CHECK(program_outbound(cfg, kAtuRegionCfg, kAtuTypeCfg0, kCfgWindowPa, kCfgWindowSize,
                           cfg_target(1u, 0u, 0u), delay));
    CHECK(cfg.regs[kAtuCtrl1] == kAtuTypeCfg0 && cfg.regs[kAtuLowerTarget] == 0x01000000u);
    CHECK(cfg.regs[kAtuLimit] == 0xf00fffffu);
    CHECK(waited == 0);
    FakeAtu delayed;
    auto settle = [&](unsigned us) {
        waited += us;
        if (waited == 18000u) delayed.regs[kAtuCtrl2] = kAtuEnable;
    };
    CHECK(atu_ready(delayed, kAtuCtrl2, true, settle) && waited == 18000u);
    delayed.regs[kAtuCtrl2] = 0xffffffffu;
    CHECK(!atu_ready(delayed, kAtuCtrl2, true, delay));
    CHECK(!atu_ready(delayed, kAtuCtrl2, false, delay));
    return 0;
}

int atu_enable_fails() {
    unsigned waited = 0;
    auto delay = [&](unsigned us) { waited += us; };
    FakeAtu atu;
    CHECK(!program_outbound(atu, 2u, kAtuTypeMem, kMemWindowPa, kMemWindowSize, kMemWindowPa, delay));
    CHECK(!program_outbound(atu, 0u, kAtuTypeMem, kMemWindowPa, 0, kMemWindowPa, delay));
    CHECK(!program_outbound(atu, 0u, kAtuTypeMem, 0xfffff000u, 8192u, 0, delay));
    CHECK(atu.regs.empty());
    CHECK(waited == 0);
    atu.sticky_disabled = true;
    CHECK(!program_outbound(atu, 0u, kAtuTypeMem, kMemWindowPa, kMemWindowSize, kMemWindowPa, delay));
    CHECK(waited == 36000u);
    return 0;
}

struct Case {
    const char *name;
    int (*fn)();
};
const Case kCases[] = {
    {"bar_plans", bar_plans},     {"bar_rejects", bar_rejects},           {"bridge_values", bridge_values},
    {"atu_program", atu_program}, {"atu_enable_fails", atu_enable_fails},
};

} // namespace

int main(int argc, char **argv) {
    if (argc < 2) {
        for (const Case &c : kCases)
            std::printf("%s\n", c.name);
        return 0;
    }
    for (const Case &c : kCases) {
        if (std::strcmp(argv[1], c.name) == 0) return c.fn();
    }
    std::printf("unknown case %s\n", argv[1]);
    return 2;
}
