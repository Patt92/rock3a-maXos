// 26B131, opt-in. The boot console remains the sole owner of its memory. No extra
// mapping or user client: the stock IOBootFramebuffer obtains the aperture from PE_Video.
#include "display_rk3568.hpp"
#include "vma2_kpi.hpp"

namespace ravyn::display::rock3a {
namespace {
// Apple IOGraphicsFamily/IOBootFramebuffer.cpp: getApertureRange adds 128 bytes.
static_assert(kStride * kHeight + 128u + 1u <= kReserve);
static_assert(kpi::kSlotStart < kpi::kVtableSlotsIOService && kpi::kSlotStop < kpi::kVtableSlotsIOService);

// Own the allocation until publication. Unwind in child-before-parent order on failure.
// This fixed display has no detach/hotplug path; successful references live until reset.
struct Service {
    IOService *object;
    IOService *parent = nullptr;
    bool started = false;

    bool attach(IOService *provider) noexcept {
        if (!kpi_IOService_attach(object, provider)) return false;
        parent = provider;
        return true;
    }
    bool start() noexcept {
        // 26B131: IOBootFramebuffer inherits IOFramebuffer::start, not IOService::start.
        const auto *vt = *reinterpret_cast<const uint64_t *const *>(object);
        using Start = bool (*)(IOService *, IOService *);
        if (!vt || !vt[kpi::kSlotStart] || !vt[kpi::kSlotStop]) return false;
        started = reinterpret_cast<Start>(vt[kpi::kSlotStart])(object, parent);
        return started;
    }
    ~Service() {
        if (!object) return;
        if (started) {
            const auto *vt = *reinterpret_cast<const uint64_t *const *>(object);
            using Stop = void (*)(IOService *, IOService *);
            reinterpret_cast<Stop>(vt[kpi::kSlotStop])(object, parent);
        }
        if (parent) kpi_IOService_detach(object, parent);
        kpi_OSObject_release(reinterpret_cast<const OSObject *>(object));
    }
};

IOService *provider_ref = nullptr;
IOService *display_ref = nullptr;

const char *publish() noexcept {
    auto *resources = kpi_IOService_getResourceService();
    if (!resources) return "IOResources missing";
    const int rc = kpi_OSKextLoadKextWithIdentifier("com.apple.iokit.IOGraphicsFamily");
    klog("[ROCK3A-GUI] IOGraphicsFamily load=0x%x\n", rc);
    if (rc || !*reinterpret_cast<const volatile uint64_t *>(&kpi_gMetaClass_IOBootFramebuffer))
        return "IOBootFramebuffer class unavailable";

    auto *match = kpi_IOService_serviceMatching("IOBootFramebuffer", nullptr);
    if (!match) return "matching dictionary failed";
    auto *existing = kpi_IOService_copyMatchingService(match);
    kpi_OSObject_release(reinterpret_cast<const OSObject *>(match));
    if (existing) {
        kpi_OSObject_release(reinterpret_cast<const OSObject *>(existing));
        return "existing IOBootFramebuffer left alone";
    }
    PE_Video video{};
    auto *pe = kpi_IOService_getPlatform();
    if (!pe || kpi_IOPlatformExpert_getConsoleInfo(pe, &video) != kIOReturnSuccess || !matches_console(video))
        return "console layout changed";

    Service provider{kpi_IOService_alloc(&kpi_gMetaClass_IOService)};
    auto *p = provider.object;
    if (!p || !kpi_IOService_init(p, nullptr)) return "provider init failed";
    kpi_IORegistryEntry_setName(p, "MalumRock3aDisplay", nullptr);
    if (!kpi_IORegistryEntry_setPropStr(p, "device_type", "display") ||
        !kpi_IORegistryEntry_setPropU64(p, "AAPL,boot-display", 1, 32) ||
        !kpi_IORegistryEntry_setPropU64(p, "width", kWidth, 32) ||
        !kpi_IORegistryEntry_setPropU64(p, "height", kHeight, 32) ||
        !kpi_IORegistryEntry_setPropU64(p, "stride", kStride, 32)) return "provider properties failed";
    if (!provider.attach(resources) || !provider.start()) return "provider attach/start failed";

    Service fb{kpi_IOBootFramebuffer_alloc(&kpi_gMetaClass_IOBootFramebuffer)};
    if (!fb.object || !kpi_IOService_init(fb.object, nullptr)) return "IOBootFramebuffer init failed";
    if (!fb.attach(p)) return "IOBootFramebuffer attach failed";
    int32_t score = 0;
    if (kpi_IOBootFramebuffer_probe(fb.object, p, &score) != fb.object) return "IOBootFramebuffer probe rejected";
    klog("[ROCK3A-GUI] IOBootFramebuffer probe passed, starting\n");
    // IOFramebuffer::start registers the child itself. Do not register it twice.
    if (!fb.start()) return "IOFramebuffer start failed";
    provider_ref = p;
    display_ref = fb.object;
    provider.object = fb.object = nullptr;
    kpi_IOService_registerService(p, 0u);
    klog("[ROCK3A-GUI] IOBootFramebuffer started id=0x%llx %ux%u stride=%u\n",
         kpi_IORegistryEntry_getRegistryEntryID(display_ref), kWidth, kHeight, kStride);
    return nullptr;
}
} // namespace

IOService *boot_provider() noexcept { return provider_ref; }

void publish_boot_display() noexcept {
    if (provider_ref || display_ref) return;
    if (const char *reason = publish()) klog("[ROCK3A-GUI] %s\n", reason);
}
} // namespace ravyn::display::rock3a
