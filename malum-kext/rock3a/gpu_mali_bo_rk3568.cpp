// Mali-G52 M4/M10: IOSurfaces and plain memory of the calling task as GPU buffers in address space 1, and
// synchronous job chains over them. Each import retains the surface (or creates a descriptor for the
// task's address range), wires its memory (prepare) and maps every page into the 1 GiB window of
// gpu_mali_vm_rk3568.hpp; a kernel mapping is kept for cache maintenance. The GPU is not coherent with the
// CPU caches: a full chain cleans+invalidates every buffer of the owner before and after it; a light chain
// only the 64-byte header of its first job, and the caller maintains everything else from user space.
// Wired pages stay with the descriptor even if the task unmaps the range. Buffers belong to the client
// object that imported them and are released with it.
// Every client has its own page tables: a chain runs with AS1 pointing at its client's tables (enable_as
// before every submit drops the TLB), so a job reaches only memory its own client imported. That is what
// lets any process use the GPU. Limits: kMaxClients address spaces, kMaxClientBos buffers per client,
// kMaxBos and kMaxWiredBytes for all clients together; an import beyond them is refused.
// A range imported read-only is wired for reading only (kIODirectionOut) and mapped read-only for the GPU,
// so memory the task itself cannot write (a no-copy Metal buffer over a read-only mapping) can be bound;
// asking for a writable import of such memory still fails in prepare.
// AS1 is enabled only for the duration of a chain, so a new mapping needs no separate TLB flush.
#include "gpu_mali_core_rk3568.hpp"
#include "gpu_mali_steps_rk3568.hpp"
#include "gpu_mali_vm_rk3568.hpp"
#include "malum_platform.hpp"

namespace ravyn::rk3568_mali {
namespace {
constexpr uint32_t kAs = 1u;
constexpr uint32_t kMaxBos = 1024u, kMaxClientBos = 256u, kMaxClients = 48u;
constexpr uint64_t kMaxBoBytes = 64ULL << 20;
constexpr uint64_t kMaxWiredBytes = 1ULL << 30; // of 3.7 GiB; each process' fixed regions take 20 MiB

struct TablePages {
    platform::CachedDmaRegion pages[3u + vm::kL3Tables];
    uint32_t used = 0;
    bool page(uint64_t &pa, uintptr_t &cpu) noexcept {
        if (used == sizeof(pages) / sizeof(pages[0])) return false;
        auto &p = pages[used];
        if (!p.alloc(job::kPage) || p.phys + p.size_bytes > (1ULL << 32)) {
            p.release();
            return false;
        }
        ++used;
        pa = p.phys;
        cpu = reinterpret_cast<uintptr_t>(p.cpu);
        return true;
    }
    void sync(uintptr_t cpu, uint32_t len) noexcept { cpu_cache_clean_inv(reinterpret_cast<void *>(cpu), len); }
    void release() noexcept {
        for (uint32_t i = 0; i < used; ++i) pages[i].release();
        used = 0;
    }
};

struct Bo {
    const void *owner;
    IOSurface *surface;
    IOMemoryDescriptor *md;
    IOMemoryMap *map;
    uintptr_t cpu;
    uint64_t va, bytes;
    uint32_t pages;
    IODirection direction; // of prepare, for the matching complete
    bool prepared, own_md;
};

// One client's GPU address space: allocated zeroed with its first import, freed when the client goes.
struct ClientVm {
    const void *owner;
    TablePages tables;
    vm::Space<TablePages> space;
    uint32_t bos;
};

// More than the kext's static data segment allows: allocated zeroed on the first import and kept for the
// kernel lifetime.
struct State {
    ClientVm *clients[kMaxClients];
    Bo bos[kMaxBos];
    uint64_t wired_bytes;
};
State *st = nullptr;
IOSurfaceRoot *root = nullptr;
// A chain whose slot could not be stopped, and whose GPU reset failed too, may still access any mapped
// page: from then on nothing is unmapped, freed or newly submitted (buffers are kept, not reused).
bool wedged = false;

struct BootClock {
    uint64_t now_us() const noexcept { return now_usec(); }
    void delay_us(uint32_t us) const noexcept { kpi_IODelay(us); }
    void sleep_ms(uint32_t ms) const noexcept { kpi_IOSleep(ms); }
};

/* Lock held. The owner's address space, or nullptr. */
ClientVm *vm_of(const void *owner) noexcept {
    if (st)
        for (auto *c : st->clients)
            if (c && c->owner == owner) return c;
    return nullptr;
}

void drop(Bo &b) noexcept {
    if (wedged) {
        b.owner = &wedged; // orphaned, never matched by a client again
        return;
    }
    ClientVm *c = vm_of(b.owner);
    if (b.va && c) {
        for (uint32_t i = 0; i < b.pages; ++i) c->space.unmap(b.va + uint64_t{i} * job::kPage);
        if (!c->space.unreserve(b.va, b.pages)) klog("[ROCK3A-MALI] M4: free list full, 0x%llx lost\n", b.va);
    }
    if (c && c->bos) --c->bos;
    if (b.map) kpi_OSObject_release(reinterpret_cast<const OSObject *>(b.map));
    if (b.prepared) {
        kpi_IOGeneralMemoryDescriptor_complete(b.md, b.direction);
        st->wired_bytes -= b.bytes;
    }
    if (b.own_md) kpi_OSObject_release(reinterpret_cast<const OSObject *>(b.md));
    if (b.surface) kpi_OSObject_release(reinterpret_cast<const OSObject *>(b.surface));
    b = Bo{};
}

/* Lock held. */
bool ready() noexcept {
    if (!st) {
        st = static_cast<State *>(kpi_IOMallocData(sizeof(State)));
        if (!st) return false;
        mem_zero(st, sizeof(State));
    }
    if (!(core::probe().as_present & (1u << kAs))) return false;
    if (!root) {
        if (auto *matching = kpi_IOService_serviceMatching("IOSurfaceRoot", nullptr)) {
            root = reinterpret_cast<IOSurfaceRoot *>(kpi_IOService_copyMatchingService(matching));
            kpi_OSObject_release(reinterpret_cast<const OSObject *>(matching));
        }
    }
    return root != nullptr;
}

// IOKit's kIOMapReadOnly (IOTypes.h): a descriptor wired for reading only cannot be mapped writable.
constexpr IOOptionBits kMapReadOnly = 0x00001000u;
// The step at which the import in progress was refused (lock held; import() copies it out).
const char *refusal = "";

/* Lock held. Wires (for `direction`), maps and enters `b.md` into its owner's space; on failure `b` is left
 * for drop(). */
bool attach(Bo &b, bool writable, IODirection direction) noexcept {
    const auto refuse = [](const char *step) noexcept {
        refusal = step;
        return false;
    };
    ClientVm *c = vm_of(b.owner);
    if (!b.md || !c) return refuse("descriptor");
    const uint64_t bytes = kpi_IOMemoryDescriptor_getLength(b.md);
    if (!bytes || bytes > kMaxBoBytes || (bytes & (job::kPage - 1u))) return refuse("size");
    if (bytes > kMaxWiredBytes - st->wired_bytes) return refuse("wired memory limit");
    if (kpi_IOGeneralMemoryDescriptor_prepare(b.md, direction) != kIOReturnSuccess) return refuse("prepare");
    b.bytes = bytes;
    st->wired_bytes += bytes;
    b.direction = direction;
    b.prepared = true;
    b.map = kpi_IOMemoryDescriptor_map(b.md, direction == kIODirectionOut ? kMapReadOnly : 0u);
    b.cpu = b.map ? kpi_IOMemoryMap_getVirtualAddress(b.map) : 0u;
    if (!b.cpu || kpi_IOMemoryMap_getLength(b.map) < b.bytes) return refuse("kernel mapping");
    b.pages = static_cast<uint32_t>(b.bytes / job::kPage);
    const uint64_t va = c->space.reserve(b.pages);
    if (!va) return refuse("GPU address space");
    b.va = va;
    for (uint64_t off = 0; off < b.bytes;) {
        uint64_t len = 0;
        const uint64_t pa = kpi_IOGeneralMemoryDescriptor_getPhysicalSegment(b.md, off, &len, 0u);
        if (!pa || (pa & (job::kPage - 1u)) || len < job::kPage) return refuse("physical segment");
        for (uint64_t in = 0; in + job::kPage <= len && off < b.bytes; in += job::kPage, off += job::kPage)
            if (!c->space.map(va + off, pa + in, writable)) return refuse("page table");
    }
    return true;
}

bool attach_surface(Bo &b, uint32_t surface_id, bool writable) noexcept {
    b.surface = kpi_IOSurfaceRoot_lookupSurface(root, surface_id, kpi_current_task());
    b.md = b.surface ? kpi_IOSurface_getMemoryDescriptor(b.surface) : nullptr;
    return attach(b, writable, kIODirectionInOut);
}

bool attach_range(Bo &b, uint64_t address, uint64_t bytes, bool writable) noexcept {
    if (!address || (address & (job::kPage - 1u)) || !bytes || bytes > kMaxBoBytes || (bytes & (job::kPage - 1u))) {
        refusal = "range";
        return false;
    }
    const IODirection direction = writable ? kIODirectionInOut : kIODirectionOut;
    b.md = kpi_IOMemoryDescriptor_withAddressRange(address, bytes, direction, kpi_current_task());
    b.own_md = b.md != nullptr;
    return attach(b, writable, direction);
}

/* Lock held. The owner's address space, made on its first import; nullptr + refusal when there is none. */
ClientVm *client_vm(const void *owner) noexcept {
    if (ClientVm *c = vm_of(owner)) return c;
    for (auto &entry : st->clients) {
        if (entry) continue;
        auto *c = static_cast<ClientVm *>(kpi_IOMallocData(sizeof(ClientVm)));
        if (!c) break;
        mem_zero(c, sizeof(ClientVm));
        c->owner = owner;
        if (!c->space.init(c->tables)) {
            c->tables.release();
            kpi_IOFreeData(c, sizeof(ClientVm));
            break;
        }
        entry = c;
        return c;
    }
    refusal = "no free address space";
    return nullptr;
}

/* Lock held. Frees the owner's address space once it has no buffers (not while wedged: the GPU may still
 * walk the tables). */
void retire_vm(const void *owner) noexcept {
    if (wedged || !st) return;
    for (auto &entry : st->clients)
        if (entry && entry->owner == owner && !entry->bos) {
            entry->tables.release();
            kpi_IOFreeData(entry, sizeof(ClientVm));
            entry = nullptr;
        }
}

/* Lock held. A free slot owned by `owner` in its address space, or nullptr + refusal. */
Bo *claim(const void *owner) noexcept {
    refusal = "GPU not ready";
    if (wedged || !ready()) return nullptr;
    ClientVm *c = client_vm(owner);
    if (!c) return nullptr;
    refusal = "no free buffer";
    if (c->bos >= kMaxClientBos) return nullptr;
    for (auto &b : st->bos)
        if (!b.owner) {
            b.owner = owner;
            ++c->bos;
            return &b;
        }
    return nullptr;
}

/* `why` names the step that refused (a string literal), for the caller's log line. */
template <typename Attach>
bool import(const void *owner, Import &out, const char *&why, Attach &&attach_fn) noexcept {
    why = "GPU off";
    if (!owner || !core::powered()) return false;
    kpi_IOLockLock(core::lock());
    Bo *slot = claim(owner);
    bool ok = slot && attach_fn(*slot);
    why = refusal;
    if (ok) out = Import{static_cast<uint32_t>(slot - st->bos) + 1u, slot->va, slot->bytes};
    else if (slot) drop(*slot);
    kpi_IOLockUnlock(core::lock());
    return ok;
}

void sync_owner(const void *owner) noexcept {
    for (auto &b : st->bos)
        if (b.owner == owner && b.cpu) cpu_cache_clean_inv(reinterpret_cast<void *>(b.cpu), b.bytes);
}
} // namespace

bool import_surface(const void *owner, uint32_t surface_id, bool writable, Import &out) noexcept {
    const char *why = "";
    const bool ok = import(owner, out, why, [&](Bo &b) { return attach_surface(b, surface_id, writable); });
    klog("[ROCK3A-MALI] M4 import surface %u: %s\n", surface_id, ok ? "mapped" : why);
    return ok;
}

bool import_range(const void *owner, uint64_t address, uint64_t bytes, bool writable, Import &out) noexcept {
    const char *why = "";
    const bool ok = import(owner, out, why, [&](Bo &b) { return attach_range(b, address, bytes, writable); });
    if (!ok)
        klog("[ROCK3A-MALI] M10 %s import of %llu bytes refused: %s\n", writable ? "writable" : "read-only",
             static_cast<unsigned long long>(bytes), why);
    return ok;
}

bool release_bo(const void *owner, uint32_t handle) noexcept {
    if (!owner || !handle || handle > kMaxBos || !core::powered()) return false;
    kpi_IOLockLock(core::lock());
    const bool ok = st && st->bos[handle - 1u].owner == owner;
    if (ok) drop(st->bos[handle - 1u]);
    kpi_IOLockUnlock(core::lock());
    return ok;
}

void release_all(const void *owner) noexcept {
    if (!owner || !core::powered()) return;
    kpi_IOLockLock(core::lock());
    if (st)
        for (auto &b : st->bos)
            if (b.owner == owner) drop(b);
    retire_vm(owner);
    kpi_IOLockUnlock(core::lock());
}

StepReport submit_chain(const void *owner, uint64_t head_va, bool full_sync) noexcept {
    StepReport rep;
    if (!owner || !core::powered() || (head_va & 63u)) return rep;
    kpi_IOLockLock(core::lock());
    const Bo *head = nullptr;
    const ClientVm *c = vm_of(owner);
    if (c)
        for (const auto &b : st->bos)
            if (b.owner == owner && head_va >= b.va && head_va - b.va + 32u <= b.bytes) head = &b;
    const MmioRegion &gpu = core::gpu();
    uint32_t slot = job::kSlot;
    const auto sync = [&] {
        if (full_sync) sync_owner(owner);
        else cpu_cache_clean_inv(reinterpret_cast<void *>(head->cpu + (head_va - head->va)), 64u);
    };
    if (head) {
        sync();
        slot = job::slot_for_job(*reinterpret_cast<const volatile uint32_t *>(head->cpu + (head_va - head->va) + 0x10));
    }
    if (head && !wedged && job::slot_idle(gpu, slot)) {
        BootClock clock;
        rep.step = 3u;
        job::quiet_interrupts(gpu);
        if (!job::enable_as(gpu, clock, kAs, c->space.transtab(), job::kTranscfgLegacy)) {
            rep.result.outcome = job::Outcome::kAsStuck;
        } else {
            rep.result = job::submit(gpu, clock, head_va, core::probe().shader_present, kAs, slot);
            // A slot that did not stop (or an AS1 that would not disable) needs a GPU reset before any
            // buffer may be unmapped; without one the driver stays wedged.
            if (rep.result.stopped && !job::disable_as(gpu, clock, kAs)) rep.result.stopped = false;
            wedged = !rep.result.stopped && !core::recover();
            sync();
            rep.result.exception = *reinterpret_cast<const volatile uint32_t *>(head->cpu + (head_va - head->va));
            rep.ok = rep.result.outcome == job::Outcome::kOk && (rep.result.exception & 0xffu) == job::kExceptionDone;
        }
    }
    kpi_IOLockUnlock(core::lock());
    if (full_sync || !rep.ok)
        klog("[ROCK3A-MALI] M4 chain at 0x%llx: %s exception=0x%08x JS_STATUS=0x%x MMU_RAWSTAT=0x%x AS1 fault=0x%x "
         "at 0x%llx\n",
         static_cast<unsigned long long>(head_va), rep.step ? job::describe(rep.result.outcome) : "refused",
         rep.result.exception, rep.result.js_status, rep.result.mmu_rawstat, rep.result.fault_status,
         static_cast<unsigned long long>(rep.result.fault_address));
    return rep;
}
} // namespace ravyn::rk3568_mali
