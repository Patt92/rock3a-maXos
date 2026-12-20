// Registry-only IOAccelerator so Metal.framework can discover the CPU renderer in
// MalumRock3aMetal.bundle. It owns no hardware, submits no GPU work and has no user
// client (no IOUserClientClass, so IOService::newUserClient refuses opens). Metal
// enumerates IOAccelerator services and loads MetalPluginName; see the Pi 5 service
// (malum_v3d_service.cpp) for the same 26B131 discovery contract.
#include "accel_rk3568.hpp"
#include "v3d_service_class.hpp"

namespace ravyn::display::rock3a::accel {
namespace {
constexpr uint32_t service_bytes = 0x400u;
constexpr char name[] = "MalumRock3aAccelerator";
v3d_svc::ServiceClass<service_bytes> accelerator{};
bool attempted = false;

const OSMetaClass *meta(const void *) noexcept {
    return accelerator.type.as_meta();
}
OSObject *no_alloc(const OSMetaClass *) noexcept {
    return nullptr;
}
// The instance lives for the whole boot. A failed single attempt leaks at most this one object.
void keep(void *) noexcept {}

bool describe(IOService *s) noexcept {
    kpi_IORegistryEntry_setName(s, name, nullptr);
    // IOAccelRevision/IOAcceleratorTypes repeat the Pi service values Metal accepted on 26B131.
    // They are not a hardware capability claim; MalumRenderer is what the plug-in validates.
    return kpi_IORegistryEntry_setPropStr(s, "IOClass", name) &&
           kpi_IORegistryEntry_setPropStr(s, "IOMatchCategory", "IOAccelerator") &&
           kpi_IORegistryEntry_setPropStr(s, "MetalPluginName", "MalumRock3aMetal") &&
           kpi_IORegistryEntry_setPropStr(s, "MetalPluginClassName", "MalumRock3aMTLDevice") &&
           kpi_IORegistryEntry_setPropStr(s, "model", "ROCK 3A software renderer (CPU)") &&
           kpi_IORegistryEntry_setPropStr(s, "MalumRenderer", kRenderer) &&
           kpi_IORegistryEntry_setPropU64(s, "IOAccelRevision", 2, 32) &&
           kpi_IORegistryEntry_setPropU64(s, "IOAcceleratorTypes", 1, 32);
}

const char *publish_once() noexcept {
    auto *resources = kpi_IOService_getResourceService();
    if (!resources) return "IOResources missing";
    // IOAccelerator lives in IOGraphicsFamily; its metaclass exists only once that kext runs.
    if (kpi_OSKextLoadKextWithIdentifier("com.apple.iokit.IOGraphicsFamily") ||
        !*reinterpret_cast<const volatile uint64_t *>(&kpi_gMetaClass_IOAccelerator))
        return "IOAccelerator class unavailable";
    const auto base_size = kpi_OSMetaClass_getClassSize(&kpi_gMetaClass_IOAccelerator);
    if (!base_size || base_size > service_bytes) return "IOAccelerator larger than reserved instance";
    auto *handle = kpi_OSMetaClass_preModLoad("com.apple.driver.FairPlayIOKit");
    if (!handle) return "metaclass registration unavailable";
    const bool defined = accelerator.type.init(name, &kpi_gMetaClass_IOAccelerator, service_bytes, no_alloc);
    if (kpi_OSMetaClass_postModLoad(handle) || !defined) return "metaclass registration failed";
    if (!accelerator.prepare(kpi_vtable_IOAccelerator, kpi::kVtableSlotsIOAccelerator, [](uint64_t *m) {
            set_vslot(m, kpi::kSlotDtorD1, keep);
            set_vslot(m, kpi::kSlotDtorD0, keep);
            set_vslot(m, kpi::kSlotGetMetaClass, meta);
        }))
        return "method table allocation failed";
    auto *service = accelerator.create(kpi_IOAccelerator_ctor);
    if (!service) return "instance allocation failed";
    if (!kpi_IOService_init(service, nullptr) || !describe(service)) return "init/properties failed";
    if (!kpi_IOService_attach(service, resources)) return "attach failed";
    if (!kpi_IOService_start(service, resources)) {
        kpi_IOService_detach(service, resources);
        return "start failed";
    }
    kpi_IOService_registerService(service, 0);
    return nullptr;
}
} // namespace

bool publish() noexcept {
    if (__atomic_exchange_n(&attempted, true, __ATOMIC_ACQ_REL)) return false;
    if (const char *reason = publish_once()) {
        klog("[ROCK3A-GUI] MalumRock3aAccelerator not published: %s\n", reason);
        return false;
    }
    klog("[ROCK3A-GUI] MalumRock3aAccelerator registered (software renderer, no GPU)\n");
    return true;
}

} // namespace ravyn::display::rock3a::accel
