#include "tsadc_rk3568.hpp"
#include "vma2_kpi.hpp"

namespace ravyn::tsadc {
namespace {
// Single boot-time registration, then one reader for the lifetime of the platform service.
MmioRegion cru, adc;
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
} // namespace

bool start_monitor() noexcept {
    auto *svc = kpi_IOService_getPlatform();
    if (!svc || !cru.map(0xfdd20000ULL, 0x1000u) || !clocked(cru) || !adc.map(0xfe710000ULL, 0x100u) ||
        !update(svc)) {
        klog("[ROCK3A] no live TSADC reading from firmware; thermal settings unchanged\n");
        return false;
    }
    if (kpi_IOCreateThread(monitor, svc)) return true;
    kpi_IORegistryEntry_setPropBool(svc, "Rock3aCpuTempValid", false);
    kpi_IORegistryEntry_setPropBool(svc, "Rock3aGpuTempValid", false);
    return false;
}
} // namespace ravyn::tsadc
