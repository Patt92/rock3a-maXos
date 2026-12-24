/* ROCK 3A CPU clock (cpufreq_rk3568.hpp). */
#include "cpufreq_rk3568.hpp"

#include "pmic_rk809.hpp"
#include "vma2_kpi.hpp"

namespace ravyn::rk3568_cpu {
namespace {
RateReply hvc_rate(uint64_t set_hz) noexcept {
    register uint64_t x0 __asm__("x0") = kHvcCpuRate;
    register uint64_t x1 __asm__("x1") = set_hz;
    __asm__ volatile("hvc #0" : "+r"(x0), "+r"(x1) : : "memory");
    return {static_cast<int64_t>(x0), x1};
}

unsigned g_level = kLevelCount, g_top = kLevelCount; // kLevelCount: not raised, no thermal levels

struct BoardOps {
    uint32_t vdd() const noexcept { return rk809::vdd_cpu_uv(); }
    uint32_t set_vdd(uint32_t uv) const noexcept { return rk809::set_vdd_cpu_uv(uv); }
    RateReply rate(uint64_t hz) const noexcept { return hvc_rate(hz); }
};
} // namespace

bool raise() noexcept {
    uint32_t cap = kDefaultCapMhz;
    kpi_PE_parse_boot_argn("rock3a_cpu_mhz", &cap, sizeof(cap));
    const unsigned top = top_level(cap);
    if (top == kLevelCount) {
        klog("[ROCK3A-CPU] ARMCLK left at the boot rate (rock3a_cpu_mhz=%u)\n", cap);
        return false;
    }
    const unsigned start = top > kStartLevel ? top : kStartLevel;
    BoardOps ops;
    uint64_t hz = 0;
    uint32_t uv = 0;
    const Raise r = raise(ops, kLevels[start].opp, hz, uv);
    if (r == Raise::kRaised || r == Raise::kAlready) {
        g_level = start;
        g_top = top;
    }
    klog("[ROCK3A-CPU] ARMCLK %s: %llu Hz, vdd_cpu %u uV (levels from %llu Hz)\n", describe(r),
         static_cast<unsigned long long>(hz), uv, static_cast<unsigned long long>(kLevels[top].opp.hz));
    if (auto *platform = kpi_IOService_getPlatform()) {
        kpi_IORegistryEntry_setPropU64(platform, "Rock3aCpuHz", hz, 64u);
        kpi_IORegistryEntry_setPropU64(platform, "Rock3aVddCpuUv", uv, 32u);
        kpi_IORegistryEntry_setPropU64(platform, "Rock3aCpuRaise", static_cast<uint64_t>(r), 32u);
        kpi_IORegistryEntry_setPropU64(platform, "Rock3aCpuLevel", g_level, 32u);
    }
    return g_level != kLevelCount;
}

void thermal(int32_t cpu_mc) noexcept {
    if (g_level == kLevelCount) return;
    const unsigned to = next_level(g_level, cpu_mc, g_top);
    if (to == g_level) return;
    BoardOps ops;
    uint64_t hz = 0;
    uint32_t uv = 0;
    const unsigned reached = change_level(ops, g_level, to, hz, uv);
    klog("[ROCK3A-CPU] %d mC: level %u -> %u (asked %u), ARMCLK %llu Hz, vdd_cpu %u uV\n", cpu_mc, g_level, reached,
         to, static_cast<unsigned long long>(hz), uv);
    if (to < g_level && reached == g_level) g_top = g_level; // the firmware refused the faster level: not again
    g_level = reached;
    if (auto *platform = kpi_IOService_getPlatform()) {
        kpi_IORegistryEntry_setPropU64(platform, "Rock3aCpuHz", hz, 64u);
        kpi_IORegistryEntry_setPropU64(platform, "Rock3aVddCpuUv", uv, 32u);
        kpi_IORegistryEntry_setPropU64(platform, "Rock3aCpuLevel", g_level, 32u);
    }
}

} // namespace ravyn::rk3568_cpu
