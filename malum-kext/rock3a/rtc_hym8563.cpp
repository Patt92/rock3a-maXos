/* Radxa ROCK 3A real-time clock: HYM8563 at 0x51 on RK3568 I2C5 (M0 pins), published as IORTC.
 *
 * The IORTC glue mirrors rtc_bcm2712.cpp (same vtable slots, same retirement of the vma2 PL031
 * stand-in, same build-floor policy from rtc_policy.hpp) without the DA9091 mailbox, battery and
 * alarm parts, which the HYM8563 board wiring does not provide here.
 *
 * Bus bring-up: nothing in the boot chain configures I2C5, so this selects the M0 pin function,
 * ungates its clocks without changing the shared clk_i2c (I2C1..5) parent, then runs the
 * controller polled (no IRQ: the ROCK 3A GIC path takes only the timer and SGIs, see
 * malum_el1_gicv3_ns.h). Pull/Schmitt settings are left as reset; the board has external pull-ups.
 */

#include "rtc_hym8563.hpp"
#include "hym8563.hpp"
#include "i2c_rk3x.hpp"
#include "malum_platform.hpp"
#include "rtc_policy.hpp"
#include "vma2_kpi.hpp"

namespace ravyn::rtc {
namespace {
using namespace rk3x_i2c;

inline constexpr uint32_t kRtcInstanceSize = 0x200u;
inline constexpr IOOptionBits kTerminateRequired = 0x1u;

CustomMetaClass g_rtc_meta{};
uint64_t *g_rtc_vptr = nullptr;
IOService *g_rtc_svc = nullptr;
IOService *g_retired_rtcs[8] = {};
uint32_t g_retired_rtc_count = 0u;
IOLock *g_lock = nullptr;
MmioRegion g_i2c{};
bool g_ready = false;
bool g_logged_read = false;

// The boot thread configures the controller once. All later transfers hold g_lock.
using Bus = RegisterBus<MmioRegion, decltype(&kpi_IODelay)>;
Bus bus{g_i2c, &kpi_IODelay, hym8563::kI2cAddr};

bool bring_up_bus() noexcept {
    MmioRegion grf{}, cru{};
    if (!grf.map(kSysGrfPa, kMmioSize) || !cru.map(kCruPa, kMmioSize) || !g_i2c.map(kI2c5Pa, kMmioSize))
        return false;
    grf.wr32(kI2c5Route, kSelectM0);
    grf.wr32(kI2c5SclM0.offset, kI2c5SclM0.value);
    grf.wr32(kI2c5SdaM0.offset, kI2c5SdaM0.value);
    cru.wr32(kCruClkGate30, kUngateI2c5);
    cru.wr32(kCruClkGate32, kUngateClkI2c);
    const uint32_t hz = parent_hz(cru.rd32(kCruClkSel71));
    const uint32_t div = standard_mode_clkdiv(hz);
    if (!div || (cru.rd32(kCruClkGate30) & (3u << 8)) || (cru.rd32(kCruClkGate32) & (1u << 10))) return false;
    if (g_i2c.rd32(kRegCon) & kConEn) return false; // do not interrupt a firmware transfer
    g_i2c.wr32(kRegClkDiv, div);
    klog("[ROCK3A-RTC] I2C5 clk_i2c=%u Hz CLKDIV=0x%08x SCL=%u Hz\n", hz, div, scl_hz(hz, div));
    return g_i2c.rd32(kRegClkDiv) == div;
}

void publish_epoch(IOService *svc, uint32_t epoch, bool valid) noexcept {
    kpi_IORegistryEntry_setPropU64(svc, "RTCEpochSeconds", epoch, 64u);
    kpi_IORegistryEntry_setPropU64(svc, "RTCPlausible", valid && epoch_plausible(epoch), 32u);
}

/* Reads the chip. `valid` is false when VL says the oscillator stopped (dead backup cell). */
bool read_chip(uint32_t &epoch, bool &valid) noexcept {
    uint8_t regs[hym8563::kTimeRegs] = {};
    {
        platform::ScopedIoLock guard(g_lock);
        if (!bus.read_regs(hym8563::kRegSec, regs, hym8563::kTimeRegs)) return false;
    }
    const auto d = hym8563::decode(regs, epoch);
    if (d == hym8563::Decode::Malformed) return false;
    valid = d == hym8563::Decode::Ok;
    if (!valid) epoch = 0u;
    return true;
}

bool write_chip(uint32_t epoch) noexcept {
    uint8_t regs[hym8563::kTimeRegs] = {};
    if (!hym8563::encode(epoch, regs)) return false;
    const uint8_t stop_osc = hym8563::kCtl1Stop, run_osc = 0u;
    platform::ScopedIoLock guard(g_lock);
    /* Linux sequence: CTL1.STOP, time block, CTL1 = 0 (restart even if the block write failed). */
    const bool stopped = bus.write_regs(hym8563::kRegCtl1, &stop_osc, 1u);
    const bool wrote = stopped && bus.write_regs(hym8563::kRegSec, regs, hym8563::kTimeRegs);
    const bool restarted = bus.write_regs(hym8563::kRegCtl1, &run_osc, 1u);
    return wrote && restarted;
}

const OSMetaClass *rtc_getMetaClass(const void *) noexcept {
    return g_rtc_meta.as_meta();
}
OSObject *rtc_alloc(const OSMetaClass *) noexcept {
    return nullptr;
}
void rtc_dtor_noop(void *) noexcept {}

uint32_t reported_epoch(bool &ok) noexcept {
    uint32_t epoch = 0u;
    bool valid = false;
    ok = read_chip(epoch, valid);
    if (ok && g_rtc_svc) publish_epoch(g_rtc_svc, epoch, valid);
    if (!ok || !valid || !epoch_plausible(epoch)) return kFloorEpoch;
    return epoch;
}

long rtc_getGMTTimeOfDay(void *) noexcept {
    bool ok = false;
    return static_cast<long>(reported_epoch(ok));
}

void rtc_setGMTTimeOfDay(void *, long secs) noexcept {
    if (secs < 0L || static_cast<uint64_t>(secs) > 0xFFFFFFFFULL) return;
    const uint32_t epoch = static_cast<uint32_t>(secs);
    const bool ok = write_chip(epoch);
    if (ok && g_rtc_svc) publish_epoch(g_rtc_svc, epoch, true);
    klog("[ROCK3A-RTC] setGMTTimeOfDay(%u) -> %s\n", epoch, ok ? "OK" : "FAIL");
}

void rtc_getUTCTimeOfDay(void *, unsigned long *secs, unsigned int *microsecs) noexcept {
    bool ok = false;
    const uint32_t epoch = reported_epoch(ok);
    if (secs) *secs = epoch;
    if (microsecs) *microsecs = 0u;
    if (!__atomic_exchange_n(&g_logged_read, true, __ATOMIC_RELAXED)) {
        klog("[ROCK3A-RTC] getUTCTimeOfDay() -> epoch=%u (%s)\n", epoch, ok ? "OK" : "I2C FAIL");
    }
}

void rtc_setUTCTimeOfDay(void *self, unsigned long secs, unsigned int) noexcept {
    if (static_cast<uint64_t>(secs) > 0xFFFFFFFFULL) return;
    rtc_setGMTTimeOfDay(self, static_cast<long>(secs));
}

/* Same reason as rtc_bcm2712.cpp: AppleVirtualPlatformARMPE must resolve IORTC to this clock,
 * not to ApplePL031RTC on the zeroed stand-in page; terminated objects stay retained (UAF). */
void retire_virtual_rtcs() noexcept {
    for (uint32_t i = 0u; i < 8u; ++i) {
        OSDictionary *match = kpi_IOService_serviceMatching("IORTC", nullptr);
        if (!match) break;
        IOService *existing = kpi_IOService_copyMatchingService(match);
        kpi_OSObject_release(reinterpret_cast<const OSObject *>(match));
        if (!existing) break;
        if (existing == g_rtc_svc) {
            kpi_OSObject_release(reinterpret_cast<const OSObject *>(existing));
            break;
        }
        klog("[ROCK3A-RTC] Retiring preexisting virtual IORTC %p\n", existing);
        const bool ok = kpi_IOService_terminate(existing, kTerminateRequired);
        if (g_retired_rtc_count < 8u) {
            g_retired_rtcs[g_retired_rtc_count++] = existing;
        } else {
            kpi_OSObject_release(reinterpret_cast<const OSObject *>(existing));
        }
        if (!ok) break;
    }
}

} // namespace

bool register_rtc() noexcept {
    if (g_ready) return true;
    auto fail = []() noexcept {
        if (g_lock) kpi_IOLockFree(g_lock);
        g_lock = nullptr;
        return false;
    };
    g_lock = kpi_IOLockAlloc();
    if (!g_lock || !bring_up_bus()) {
        klog("[ROCK3A-RTC] I2C5 setup failed\n");
        return fail();
    }
    uint32_t epoch = 0u;
    bool valid = false;
    if (!read_chip(epoch, valid)) {
        klog("[ROCK3A-RTC] HYM8563 @0x51 did not answer (or returned malformed BCD)\n");
        return fail();
    }

    void *mod = kpi_OSMetaClass_preModLoad("com.apple.driver.FairPlayIOKit");
    const bool meta_ok =
        g_rtc_meta.init("MalumRock3aRTC", &kpi_gMetaClass_IORTC, kRtcInstanceSize, rtc_alloc);
    if (mod) kpi_OSMetaClass_postModLoad(mod);
    if (!meta_ok) return fail();

    g_rtc_vptr = clone_vtable(kpi_vtable_IORTC, kpi::kVtableSlotsIORTC);
    if (!g_rtc_vptr) return fail();
    set_vslot(g_rtc_vptr, kpi::kSlotDtorD1, rtc_dtor_noop);
    set_vslot(g_rtc_vptr, kpi::kSlotDtorD0, rtc_dtor_noop);
    set_vslot(g_rtc_vptr, kpi::kSlotGetMetaClass, rtc_getMetaClass);
    set_vslot(g_rtc_vptr, kpi::kSlotRtcGetGMTTimeOfDay, rtc_getGMTTimeOfDay);
    set_vslot(g_rtc_vptr, kpi::kSlotRtcSetGMTTimeOfDay, rtc_setGMTTimeOfDay);
    set_vslot(g_rtc_vptr, kpi::kSlotRtcGetUTCTimeOfDay, rtc_getUTCTimeOfDay);
    set_vslot(g_rtc_vptr, kpi::kSlotRtcSetUTCTimeOfDay, rtc_setUTCTimeOfDay);

    void *obj = kpi_IOMallocData(kRtcInstanceSize);
    if (!obj) {
        kpi_IOFreeData(g_rtc_vptr - 2, (kpi::kVtableSlotsIORTC + 2u) * sizeof(uint64_t));
        g_rtc_vptr = nullptr;
        return fail();
    }
    mem_zero(obj, kRtcInstanceSize);
    auto *svc = static_cast<IOService *>(obj);
    kpi_IORTC_ctor(svc, g_rtc_meta.as_meta());
    install_vptr(svc, g_rtc_vptr);
    kpi_OSMetaClass_instanceConstructed(g_rtc_meta.as_meta());

    IOService *resources = kpi_IOService_getResourceService();
    if (!kpi_IOService_init(svc, nullptr) || !resources || !kpi_IOService_attach(svc, resources)) {
        kpi_OSObject_release(reinterpret_cast<OSObject *>(svc));
        return fail();
    }
    kpi_IORegistryEntry_setName(svc, "MalumRock3aRTC", nullptr);
    kpi_IORegistryEntry_setPropStr(svc, "IOClass", "MalumRock3aRTC");
    publish_epoch(svc, epoch, valid);

    if (!kpi_IOService_start(svc, resources)) {
        kpi_IOService_detach(svc, resources);
        kpi_OSObject_release(reinterpret_cast<OSObject *>(svc));
        return fail();
    }
    // Never retire the previous provider before a working replacement exists.
    g_rtc_svc = svc;
    retire_virtual_rtcs();
    kpi_IOService_registerService(svc, 0u);
    kpi_IOService_publishResource("IORTC", reinterpret_cast<OSObject *>(svc));
    g_ready = true;

    kpi_clock_initialize_calendar();
    klog("[ROCK3A-RTC] ONLINE! HYM8563 IORTC epoch=%u%s\n", epoch,
         !valid ? " (VL set: clock lost power, using build floor)"
                : (epoch_plausible(epoch) ? "" : " (before build floor, using floor)"));
    return true;
}

} // namespace ravyn::rtc
