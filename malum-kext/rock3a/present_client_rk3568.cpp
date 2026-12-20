// Diagnostic IOService, NOT an IOMobileFramebufferLegacy subclass. The latter is
// abstract on 26B131. Expose the synchronous swap subset without advertising Metal,
// an unimplemented mobile display, a memory mapping or a second boot console.
#include "present_service_rk3568.hpp"
#include "v3d_service_class.hpp"

namespace ravyn::display::rock3a::present {
namespace {
using Dtor = void (*)(void *);
constexpr uint32_t client_bytes = 0x300u;
constexpr char name[] = "MalumRock3aPresent";
constexpr char client_name[] = "MalumRock3aPresentClient";
v3d_svc::ServiceClass<client_bytes> clients{};
Dtor base_dtor = nullptr;
IOService *service = nullptr;
void *owner = nullptr;

struct Session {
    task_t task;
    SwapReceipts swaps;
    uint32_t desktop, pointer;
    bool closed, busy;
};
constexpr auto offset = (client_bytes - sizeof(Session)) & ~size_t{7};
Session &session(void *self) noexcept {
    return *reinterpret_cast<Session *>(static_cast<uint8_t *>(self) + offset);
}
bool allowed(task_t task) noexcept {
    if (!task || task != kpi_current_task()) return false;
    const auto uid = kpi_kauth_getuid();
    if (uid == 0) return true;
    if (uid != 88) return false;
    char process[32]{};
    kpi_proc_selfname(process, sizeof(process));
    constexpr char ws[] = "WindowServer";
    for (unsigned i = 0; i < sizeof(ws); ++i)
        if (process[i] != ws[i]) return false;
    return true;
}

// IOKit holds a reference throughout each call. Close forbids new work; the
// last in-flight operation (or close itself) gives the display back. No held
// IOLock over surface lookup, release, termination or vblank waits.
void retire(void *self) noexcept {
    auto &s = session(self);
    if (__atomic_load_n(&s.busy, __ATOMIC_SEQ_CST)) return;
    void *expected = self;
    // Keep opens excluded during the console flip. 'service' cannot be a client.
    if (!__atomic_compare_exchange_n(&owner, &expected, static_cast<void *>(service), false, __ATOMIC_ACQ_REL,
                                     __ATOMIC_ACQUIRE))
        return;
    if (!restore_console()) {
        klog("[ROCK3A-GUI] console restore failed; presentation disabled\n");
        return;
    }
    __atomic_store_n(&owner, static_cast<void *>(nullptr), __ATOMIC_RELEASE);
}
void destroy(void *self) noexcept {
    auto &s = session(self);
    retire(self);
    if (s.task) kpi_task_deallocate(s.task);
    base_dtor(self);
    kpi_IOFreeData(self, client_bytes);
}
IOReturn close_client(void *self) noexcept {
    if (__atomic_exchange_n(&session(self).closed, true, __ATOMIC_SEQ_CST)) return kIOReturnNotOpen;
    retire(self);
    return kpi_IOService_terminate(static_cast<IOService *>(self), 0) ? kIOReturnSuccess : kIOReturnError;
}

IOReturn dispatch(Session &s, uint32_t selector, IOExternalMethodArguments &a) noexcept {
    if (a.asyncWakePort || a.asyncReferenceCount || a.structureInputDescriptor ||
        a.structureOutputDescriptor || a.structureOutputSize || (selector != 5 && a.structureInputSize))
        return kIOReturnBadArgument;
    const unsigned inputs = selector == 6 ? 2 : (selector == 52 || selector == 83 ? 1 : 0);
    if (a.scalarInputCount != inputs || (inputs && !a.scalarInput)) return kIOReturnBadArgument;
    if (selector == 5 || selector == 6 || selector == 52 || selector == 81) {
        if (a.scalarOutputCount) return kIOReturnBadArgument;
    }
    auto scalar = [&](uint64_t value) {
        if (!a.scalarOutput || !a.scalarOutputCount) return kIOReturnBadArgument;
        a.scalarOutput[0] = value;
        a.scalarOutputCount = 1;
        return kIOReturnSuccess;
    };
    switch (selector) {
    case 4: // SwapBegin
        if (!a.scalarOutput || !a.scalarOutputCount) return kIOReturnBadArgument;
        if (s.swaps.open) return kIOReturnBusy;
        return scalar(s.swaps.begin());
    case 5: { // SwapSubmit
        Request r{};
        if (!decode(a.structureInput, a.structureInputSize, r)) return kIOReturnBadArgument;
        if (!s.swaps.claim(r.ticket)) return kIOReturnNotReady;
        const auto status = submit(s.task, r);
        if (status) return status;
        if (r.desktop) s.desktop = r.desktop;
        if (r.cursor_changed) s.pointer = r.pointer.surface;
        s.swaps.complete();
        return kIOReturnSuccess;
    }
    case 6:
        return s.swaps.ready(a.scalarInput[0], a.scalarInput[1]) ? kIOReturnSuccess : kIOReturnNotReady;
    case 8:
        if (!a.scalarOutput || a.scalarOutputCount < 2) return kIOReturnBadArgument;
        a.scalarOutput[0] = kWidth;
        a.scalarOutput[1] = kHeight;
        a.scalarOutputCount = 2;
        return kIOReturnSuccess;
    case 25:
        return scalar(linked());
    case 52:
        return s.swaps.claim(a.scalarInput[0]) ? kIOReturnSuccess : kIOReturnNotReady;
    case 81:
        s.swaps.cancel_all();
        return kIOReturnSuccess;
    case 83:
        if (a.scalarInput[0] > 1) return kIOReturnBadArgument;
        return scalar(a.scalarInput[0] ? s.pointer : s.desktop);
    case 91:
        return scalar(s.swaps.accepted);
    default:
        return kIOReturnUnsupported;
    }
}
IOReturn external(void *self, uint32_t selector, IOExternalMethodArguments *args, IOExternalMethodDispatch *,
                  OSObject *, void *) noexcept {
    if (!args) return kIOReturnBadArgument;
    auto &s = session(self);
    if (!allowed(s.task)) return kIOReturnNotPrivileged;
    if (__atomic_exchange_n(&s.busy, true, __ATOMIC_SEQ_CST)) return kIOReturnBusy;
    IOReturn rc = kIOReturnNotOpen;
    if (!__atomic_load_n(&s.closed, __ATOMIC_SEQ_CST) && __atomic_load_n(&owner, __ATOMIC_ACQUIRE) == self)
        rc = dispatch(s, selector, *args);
    __atomic_store_n(&s.busy, false, __ATOMIC_SEQ_CST);
    if (__atomic_load_n(&s.closed, __ATOMIC_SEQ_CST)) retire(self);
    return rc;
}
IOReturn open5(void *self, task_t task, void *security, uint32_t type, OSDictionary *props,
               IOUserClient **reply) noexcept {
    if (!reply) return kIOReturnBadArgument;
    *reply = nullptr;
    if (self != service || type != 0) return kIOReturnUnsupported;
    if (!allowed(task)) return kIOReturnNotPrivileged;
    if (__atomic_load_n(&owner, __ATOMIC_ACQUIRE)) return kIOReturnExclusiveAccess;
    return clients.open(service, reply, [&](IOService *object) {
        if (!kpi_IOUserClient_initWithTask4(object, task, security, type, props)) return false;
        void *empty = nullptr;
        if (!__atomic_compare_exchange_n(&owner, &empty, static_cast<void *>(object), false, __ATOMIC_ACQ_REL,
                                         __ATOMIC_ACQUIRE))
            return false;
        kpi_task_reference(task);
        session(object).task = task;
        return true;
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

bool publish_client(IOService *provider) noexcept {
    const auto size = kpi_OSMetaClass_getClassSize(&kpi_gMetaClass_IOUserClient);
    if (!provider || !size || size > offset) return false;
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
        kpi_IORegistryEntry_setPropU64(node, "DisplayWidth", kWidth, 32) &&
        kpi_IORegistryEntry_setPropU64(node, "DisplayHeight", kHeight, 32) &&
        kpi_IORegistryEntry_setPropStr(node, "IOUserClientClass", client_name)) {
        kpi_IORegistryEntry_setName(node, name, nullptr);
        set_vslot(table, kpi::kSlotNewUserClient5, open5);
        set_vslot(table, kpi::kSlotNewUserClient4, open4);
        install_vptr(node, table);
        if (kpi_IOService_attach(node, provider)) {
            if (kpi_IOService_start(node, provider)) {
                service = node;
                kpi_IOService_registerService(node, 0);
                klog("[ROCK3A-GUI] MalumRock3aPresent registered (CPU BGRA, not Metal)\n");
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
} // namespace ravyn::display::rock3a::present
