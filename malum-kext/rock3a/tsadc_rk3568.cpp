#include "tsadc_rk3568.hpp"
#include "vma2_kpi.hpp"

namespace ravyn::tsadc {
namespace {
// Single boot-time setup, then one reader for the lifetime of the platform service.
MmioRegion cru, grf, adc;
constexpr unsigned kFirstSampleMs = 50; // 20 auto periods of 2.5 ms

bool update(IOService *svc) noexcept {
    const bool ready = clocked(cru);
    bool any = false;
    for (unsigned ch = 0; ch < 2; ++ch) {
        const char *valid = ch ? "Rock3aGpuTempValid" : "Rock3aCpuTempValid";
        const char *key = ch ? "Rock3aGpuMilliC" : "Rock3aCpuMilliC";
        int32_t temp = 0;
        const bool ok = ready && sample(adc, ch, temp) &&
                        kpi_IORegistryEntry_setPropU64(svc, key, static_cast<uint32_t>(temp), 32u);
        if (kpi_IORegistryEntry_setPropBool(svc, valid, ok) && ok) any = true;
    }
    return any;
}

void monitor(void *arg) {
    auto *svc = static_cast<IOService *>(arg);
    for (;;) {
        kpi_IOSleep(2000u);
        update(svc);
    }
}

bool both(int32_t &cpu, int32_t &gpu) noexcept {
    return clocked(cru) && sample(adc, 0, cpu) && sample(adc, 1, gpu);
}

// Firmware left the TSADC off (the case on this board): run Linux's setup, then wait for a conversion.
bool set_up(int32_t &cpu, int32_t &gpu) noexcept {
    uint32_t enable = 1;
    kpi_PE_parse_boot_argn("rock3a_tsadc", &enable, sizeof(enable));
    if (enable != 1u) {
        klog("[ROCK3A-TSADC] off (rock3a_tsadc=%u)\n", enable);
        return false;
    }
    if (!bring_up(cru, grf, adc, [](uint32_t us) { udelay(us); })) {
        klog("[ROCK3A-TSADC] gpll_100m not running; TSADC left off\n");
        return false;
    }
    for (unsigned ms = 0; ms < kFirstSampleMs; ++ms) {
        if (both(cpu, gpu)) return true;
        udelay(1000u);
    }
    klog("[ROCK3A-TSADC] no conversion: AUTO_CON=0x%x DATA0=0x%x DATA1=0x%x\n", adc.rd32(kAutoCon),
         adc.rd32(kData0), adc.rd32(kData0 + 4u));
    adc.wr32(kAutoCon, 0u);
    return false;
}
} // namespace

bool start_monitor() noexcept {
    auto *svc = kpi_IOService_getPlatform();
    if (!svc || !cru.map(0xfdd20000ULL, 0x1000u) || !grf.map(0xfdc60000ULL, 0x1000u) ||
        !adc.map(0xfe710000ULL, 0x100u))
        return false;
    int32_t cpu = 0, gpu = 0;
    const bool firmware = both(cpu, gpu);
    if (!firmware && !set_up(cpu, gpu)) return false;
    if (!plausible_at_boot(cpu) || !plausible_at_boot(gpu)) {
        klog("[ROCK3A-TSADC] implausible first reading CPU %d mC GPU %d mC (DATA0=0x%x DATA1=0x%x); stopped\n",
             cpu, gpu, adc.rd32(kData0), adc.rd32(kData0 + 4u));
        if (!firmware) adc.wr32(kAutoCon, 0u);
        return false;
    }
    klog(firmware ? "[ROCK3A-TSADC] firmware setup: CPU %d mC, GPU %d mC; its TSHUT settings unchanged\n"
                  : "[ROCK3A-TSADC] Malum setup: CPU %d mC, GPU %d mC; no hardware shutdown routing\n",
         cpu, gpu);
    if (update(svc) && kpi_IOCreateThread(monitor, svc)) return true;
    kpi_IORegistryEntry_setPropBool(svc, "Rock3aCpuTempValid", false);
    kpi_IORegistryEntry_setPropBool(svc, "Rock3aGpuTempValid", false);
    return false;
}
} // namespace ravyn::tsadc
