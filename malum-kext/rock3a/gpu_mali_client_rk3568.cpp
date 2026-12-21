// MalumRock3aMali: client for the on-demand Mali stages (gpu_mali_steps_rk3568.hpp) and the M10 buffers and
// chains of the Metal plug-in.
// Selectors (scalar only, no structures, no memory mapping):
//   0 status  -> powered, GPU_ID, CLKSEL_CON6, next stage
//   1 step    -> stage, ok, pages PA, outcome, value, exception, JS_STATUS, JOB_RAWSTAT, MMU_RAWSTAT,
//                AS0 fault status, AS0 fault address (the last eight only describe stage 3)
//   2 slow    -> CLKSEL_CON6 after dividing clk_gpu_src by 16
//   3 dump    -> L0..L3 entries and job flags from the CPU cache, the same from DRAM, AS0 TRANSTAB
//   4 upload  (page; 4096-byte structure in)   -> M3: data page contents, pool idle only
//   5 chain   (64-byte aligned offset)        -> M3: run the chain there, same 11 values as step
//   6 read    (page; 4096-byte structure out) -> M3: data page contents, pool idle only
//   7 import  (surface ID, writable)          -> M4: handle, GPU VA, bytes of the caller's IOSurface in AS1
//   8 release (handle)                        -> M4: unmaps and releases one of this client's buffers
//   9 run     (GPU VA)                        -> M4: run the chain there on AS1, same 11 values as step
//  10 import  (address, bytes, writable)      -> M10: handle, GPU VA, bytes of the caller's memory in AS1
//  11 run     (GPU VA)                        -> M10: like 9, the caller maintains the CPU caches itself
// Imported buffers belong to the client object and are released when it closes or is destroyed.
// Root may call everything; WindowServer (uid 88) may open the client and call 0, 7..11, which only reach
// AS1 and the caller's own memory. The stages share global GPU state, serialized in gpu_mali_rk3568.cpp.
#include "gpu_mali_steps_rk3568.hpp"
#include "v3d_service_class.hpp"

namespace ravyn::rk3568_mali {
namespace {
using Dtor = void (*)(void *);
constexpr uint32_t client_bytes = 0x300u;
constexpr char name[] = "MalumRock3aMali";
// WindowServer's sandbox (com.apple.WindowServer.sb) opens only user clients whose class has an allowed
// prefix, IOAccel among them; it denied "MalumRock3aMaliClient" (iokit-open-user-client).
constexpr char client_name[] = "IOAccelMalumRock3aMaliClient";
v3d_svc::ServiceClass<client_bytes> clients{};
Dtor base_dtor = nullptr;
IOService *service = nullptr;

void destroy(void *self) noexcept {
    release_all(self);
    base_dtor(self);
    kpi_IOFreeData(self, client_bytes);
}
IOReturn close_client(void *self) noexcept {
    release_all(self);
    return kpi_IOService_terminate(static_cast<IOService *>(self), 0) ? kIOReturnSuccess : kIOReturnError;
}

void report(const StepReport &rep, uint64_t *out) noexcept {
    const job::Result &r = rep.result;
    const uint64_t values[] = {rep.step,      rep.ok,        rep.pages,         static_cast<uint64_t>(r.outcome),
                               r.value,       r.exception,   r.js_status,       r.job_rawstat,
                               r.mmu_rawstat, r.fault_status, r.fault_address};
    for (unsigned i = 0; i < 11; ++i) out[i] = values[i];
}

IOReturn dispatch(void *self, uint32_t selector, IOExternalMethodArguments &a) noexcept {
    struct Shape {
        uint32_t scalars_in, scalars_out, struct_in, struct_out;
    };
    constexpr Shape kShapes[] = {{0, 4, 0, 0},  {0, 11, 0, 0},         {0, 1, 0, 0},
                                 {0, 11, 0, 0}, {1, 0, job::kPage, 0}, {1, 11, 0, 0},
                                 {1, 0, 0, job::kPage}, {2, 3, 0, 0},  {1, 0, 0, 0},
                                 {1, 11, 0, 0}, {3, 3, 0, 0},          {1, 15, 0, 0}};
    if (selector >= sizeof(kShapes) / sizeof(kShapes[0])) return kIOReturnUnsupported;
    const Shape &shape = kShapes[selector];
    // Inline structures only (4096 bytes is the inline maximum); no descriptors, no async calls.
    if (a.asyncWakePort || a.asyncReferenceCount || a.structureInputDescriptor || a.structureOutputDescriptor ||
        a.scalarInputCount != shape.scalars_in || (shape.scalars_in && !a.scalarInput) ||
        a.structureInputSize != shape.struct_in || (shape.struct_in && !a.structureInput) ||
        a.structureOutputSize != shape.struct_out || (shape.struct_out && !a.structureOutput) ||
        (shape.scalars_out && (!a.scalarOutput || a.scalarOutputCount < shape.scalars_out)))
        return kIOReturnBadArgument;
    uint64_t *out = a.scalarOutput;
    a.scalarOutputCount = shape.scalars_out;
    const uint64_t arg = shape.scalars_in ? a.scalarInput[0] : 0u;
    if (shape.scalars_in && arg > 0xffffffffu && selector != 9 && selector != 10 && selector != 11)
        return kIOReturnBadArgument;
    switch (selector) {
    case 0: {
        const Status s = status();
        out[0] = s.powered;
        out[1] = s.gpu_id;
        out[2] = s.clksel6;
        out[3] = s.next_step;
        return kIOReturnSuccess;
    }
    case 1: {
        const StepReport rep = step();
        if (!rep.step) return kIOReturnNotReady;
        report(rep, out);
        return kIOReturnSuccess;
    }
    case 2:
        out[0] = slow_clock();
        return out[0] ? kIOReturnSuccess : kIOReturnNotReady;
    case 3: {
        const Dump d = dump();
        for (unsigned i = 0; i < 5; ++i) {
            out[i] = d.cached[i];
            out[5 + i] = d.dram[i];
        }
        out[10] = d.transtab;
        return kIOReturnSuccess;
    }
    case 4:
        return upload(static_cast<uint32_t>(arg), a.structureInput, a.structureInputSize) ? kIOReturnSuccess
                                                                                           : kIOReturnNotReady;
    case 5: {
        const StepReport rep = run_chain(static_cast<uint32_t>(arg));
        if (!rep.step) return kIOReturnNotReady;
        report(rep, out);
        return kIOReturnSuccess;
    }
    case 7: {
        if (a.scalarInput[1] > 1u) return kIOReturnBadArgument;
        Import imp;
        if (!import_surface(self, static_cast<uint32_t>(arg), a.scalarInput[1] != 0u, imp)) return kIOReturnNoResources;
        out[0] = imp.handle;
        out[1] = imp.va;
        out[2] = imp.bytes;
        return kIOReturnSuccess;
    }
    case 8:
        return release_bo(self, static_cast<uint32_t>(arg)) ? kIOReturnSuccess : kIOReturnNotFound;
    case 10: {
        if (a.scalarInput[2] > 1u) return kIOReturnBadArgument;
        Import imp;
        if (!import_range(self, arg, a.scalarInput[1], a.scalarInput[2] != 0u, imp)) return kIOReturnNoResources;
        out[0] = imp.handle;
        out[1] = imp.va;
        out[2] = imp.bytes;
        return kIOReturnSuccess;
    }
    case 9:
    case 11: {
        const StepReport rep = submit_chain(self, arg, selector == 9);
        if (!rep.step) return kIOReturnNotReady;
        report(rep, out);
        if (selector == 11) { // light chains also report the non-MMU fault registers (job::Result)
            out[11] = rep.result.gpu_irq_rawstat;
            out[12] = rep.result.gpu_fault_status;
            out[13] = rep.result.gpu_fault_address;
            out[14] = rep.result.as_fault_raw;
        }
        return kIOReturnSuccess;
    }
    case 6:
        return readback(static_cast<uint32_t>(arg), a.structureOutput, a.structureOutputSize) ? kIOReturnSuccess
                                                                                              : kIOReturnNotReady;
    default:
        return kIOReturnUnsupported;
    }
}

bool window_server() noexcept {
    if (kpi_kauth_getuid() != 88) return false;
    char process[32]{};
    kpi_proc_selfname(process, sizeof(process));
    constexpr char ws[] = "WindowServer";
    for (unsigned i = 0; i < sizeof(ws); ++i)
        if (process[i] != ws[i]) return false;
    return true;
}
bool buffer_selector(uint32_t selector) noexcept {
    return selector == 0 || (selector >= 7 && selector <= 11);
}

IOReturn external(void *self, uint32_t selector, IOExternalMethodArguments *args, IOExternalMethodDispatch *, OSObject *,
                  void *) noexcept {
    if (!args) return kIOReturnBadArgument;
    if (kpi_kauth_getuid() != 0 && !(buffer_selector(selector) && window_server())) return kIOReturnNotPrivileged;
    return dispatch(self, selector, *args);
}
IOReturn open5(void *self, task_t task, void *security, uint32_t type, OSDictionary *props,
               IOUserClient **reply) noexcept {
    if (!reply) return kIOReturnBadArgument;
    *reply = nullptr;
    if (self != service || type != 0) return kIOReturnUnsupported;
    if (!task || task != kpi_current_task() || (kpi_kauth_getuid() != 0 && !window_server()))
        return kIOReturnNotPrivileged;
    return clients.open(service, reply, [&](IOService *object) {
        return kpi_IOUserClient_initWithTask4(object, task, security, type, props);
    });
}
IOReturn open4(void *self, task_t task, void *security, uint32_t type, IOUserClient **reply) noexcept {
    return open5(self, task, security, type, nullptr, reply);
}
const OSMetaClass *meta(const void *) noexcept {
    return clients.type.as_meta();
}
OSObject *no_alloc(const OSMetaClass *) noexcept {
    return nullptr;
}
} // namespace

bool publish_client() noexcept {
    auto *provider = kpi_IOService_getPlatform();
    const auto size = kpi_OSMetaClass_getClassSize(&kpi_gMetaClass_IOUserClient);
    if (!provider || !size || size > client_bytes) return false;
    auto *handle = kpi_OSMetaClass_preModLoad("com.apple.driver.FairPlayIOKit");
    if (!handle) return false;
    const bool defined = clients.type.init(client_name, &kpi_gMetaClass_IOUserClient, client_bytes, no_alloc);
    if (kpi_OSMetaClass_postModLoad(handle) || !defined) return false;
    if (!clients.prepare(kpi_vtable_IOUserClient, kpi::kVtableSlotsIOUserClient,
                         [](uint64_t *table) {
                             base_dtor = reinterpret_cast<Dtor>(table[kpi::kSlotDtorD1]);
                             set_vslot(table, kpi::kSlotDtorD0, destroy);
                             set_vslot(table, kpi::kSlotGetMetaClass, meta);
                             set_vslot(table, kpi::kSlotUCClientClose, close_client);
                             set_vslot(table, kpi::kSlotUCExternalMethod, external);
                         }) ||
        !base_dtor)
        return false;

    auto *node = kpi_IOService_alloc(&kpi_gMetaClass_IOService);
    if (!node) return false;
    auto *table = clone_vtable(kpi_vtable_IOService, kpi::kVtableSlotsIOService);
    if (table && kpi_IOService_init(node, nullptr) &&
        kpi_IORegistryEntry_setPropStr(node, "IOUserClientClass", client_name)) {
        kpi_IORegistryEntry_setName(node, name, nullptr);
        set_vslot(table, kpi::kSlotNewUserClient5, open5);
        set_vslot(table, kpi::kSlotNewUserClient4, open4);
        install_vptr(node, table);
        if (kpi_IOService_attach(node, provider)) {
            if (kpi_IOService_start(node, provider)) {
                service = node;
                kpi_IOService_registerService(node, 0);
                return true;
            }
            kpi_IOService_detach(node, provider);
        }
        install_vptr(node, kpi_vtable_IOService + 2);
    }
    if (table) kpi_IOFreeData(table - 2, (kpi::kVtableSlotsIOService + 2) * sizeof(uint64_t));
    kpi_OSObject_release(reinterpret_cast<const OSObject *>(node));
    return false;
}
} // namespace ravyn::rk3568_mali
