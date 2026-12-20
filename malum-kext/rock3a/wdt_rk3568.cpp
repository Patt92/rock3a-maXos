#include "wdt_rk3568.hpp"
#include "vma2_kpi.hpp"

namespace ravyn::rk3568_wdt {
namespace {
MmioRegion g_wdt{};
uint64_t g_until_us = 0u;

void keepalive_thread(void *) {
    while (now_usec() < g_until_us) {
        g_wdt.wr32(kCrr, kRestart);
        kpi_IOSleep(kKickIntervalMs);
    }
    klog("[ROCK3A-WDT] keep-alive ended; the watchdog resets the board within 3 minutes\n");
    kpi_IOExitThread();
}
} // namespace

bool start_keepalive(uint32_t minutes) noexcept {
    if (!g_wdt.map(kPa, kSize)) {
        klog("[ROCK3A-WDT] mapping failed\n");
        return false;
    }
    const uint32_t cr = g_wdt.rd32(kCr);
    const uint64_t span_us = keepalive_us(cr, minutes);
    if (!span_us) {
        klog("[ROCK3A-WDT] no keep-alive (CR=0x%08x, %u min)\n", cr, minutes);
        return false;
    }
    g_wdt.wr32(kCrr, kRestart);
    g_until_us = now_usec() + span_us;
    if (!kpi_IOCreateThread(keepalive_thread, nullptr)) {
        klog("[ROCK3A-WDT] cannot start keep-alive thread\n");
        return false;
    }
    klog("[ROCK3A-WDT] keep-alive for %u min (CR=0x%08x CCVR=0x%08x), reset follows within 3 minutes\n", minutes, cr,
         g_wdt.rd32(kCcvr));
    return true;
}

} // namespace ravyn::rk3568_wdt
