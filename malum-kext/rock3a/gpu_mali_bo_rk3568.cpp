// Mali-G52 M4/M10: IOSurfaces and plain memory of the calling task as GPU buffers in address space 1, and
// synchronous job chains over them. Each import retains the surface (or creates a descriptor for the
// task's address range), wires its memory (prepare) and maps every page into the 1 GiB window of
// gpu_mali_vm_rk3568.hpp; a kernel mapping is kept for cache maintenance. The GPU is not coherent with the
// CPU caches: a full chain cleans+invalidates every buffer of the owner before and after it; a light chain
// only the 64-byte header of its first job, and the caller maintains everything else from user space.
// Wired pages stay with the descriptor even if the task unmaps the range. Buffers belong to the client
// object that imported them and are released with it.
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
constexpr uint32_t kMaxBos = 256u;
constexpr uint64_t kMaxBoBytes = 64ULL << 20;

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

// About 45 KiB, more than the kext's static data segment allows: allocated zeroed on the first import and
// kept for the kernel lifetime (page tables and buffers outlive any client).
struct State {
    TablePages tables;
    vm::Space<TablePages> space;
    Bo bos[kMaxBos];
    bool space_ready;
};
State *st = nullptr;
IOSurfaceRoot *root = nullptr;
// A chain whose slot could not be stopped, and whose GPU reset failed too, may still access any mapped
// page: from then on nothing is unmapped, freed or newly submitted (buffers are kept, not reused).
bool wedged = false;

struct BootClock {
    uint64_t now_us() const noexcept { return now_usec(); }
    void delay_us(uint32_t us) const noexcept { kpi_IODelay(us); }
};

void drop(Bo &b) noexcept {
    if (wedged) {
        b.owner = &wedged; // orphaned, never matched by a client again
        return;
    }
    if (b.va) {
        for (uint32_t i = 0; i < b.pages; ++i) st->space.unmap(b.va + uint64_t{i} * job::kPage);
        if (!st->space.unreserve(b.va, b.pages)) klog("[ROCK3A-MALI] M4: free list full, 0x%llx lost\n", b.va);
    }
    if (b.map) kpi_OSObject_release(reinterpret_cast<const OSObject *>(b.map));
    if (b.prepared) kpi_IOGeneralMemoryDescriptor_complete(b.md, b.direction);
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
    if (!st->space_ready) st->space_ready = (core::probe().as_present & (1u << kAs)) && st->space.init(st->tables);
    if (!root) {
        if (auto *matching = kpi_IOService_serviceMatching("IOSurfaceRoot", nullptr)) {
            root = reinterpret_cast<IOSurfaceRoot *>(kpi_IOService_copyMatchingService(matching));
            kpi_OSObject_release(reinterpret_cast<const OSObject *>(matching));
        }
    }
    return st->space_ready && root;
}

// IOKit's kIOMapReadOnly (IOTypes.h): a descriptor wired for reading only cannot be mapped writable.
constexpr IOOptionBits kMapReadOnly = 0x00001000u;
// The step at which the import in progress was refused (lock held; import() copies it out).
const char *refusal = "";

/* Lock held. Wires (for `direction`), maps and enters `b.md`; on failure `b` is left for drop(). */
bool attach(Bo &b, bool writable, IODirection direction) noexcept {
    const auto refuse = [](const char *step) noexcept {
        refusal = step;
        return false;
    };
    if (!b.md) return refuse("descriptor");
    b.bytes = kpi_IOMemoryDescriptor_getLength(b.md);
    if (!b.bytes || b.bytes > kMaxBoBytes || (b.bytes & (job::kPage - 1u))) return refuse("size");
    if (kpi_IOGeneralMemoryDescriptor_prepare(b.md, direction) != kIOReturnSuccess) return refuse("prepare");
    b.direction = direction;
    b.prepared = true;
    b.map = kpi_IOMemoryDescriptor_map(b.md, direction == kIODirectionOut ? kMapReadOnly : 0u);
    b.cpu = b.map ? kpi_IOMemoryMap_getVirtualAddress(b.map) : 0u;
    if (!b.cpu || kpi_IOMemoryMap_getLength(b.map) < b.bytes) return refuse("kernel mapping");
    b.pages = static_cast<uint32_t>(b.bytes / job::kPage);
    const uint64_t va = st->space.reserve(b.pages);
    if (!va) return refuse("GPU address space");
    b.va = va;
    for (uint64_t off = 0; off < b.bytes;) {
        uint64_t len = 0;
        const uint64_t pa = kpi_IOGeneralMemoryDescriptor_getPhysicalSegment(b.md, off, &len, 0u);
        if (!pa || (pa & (job::kPage - 1u)) || len < job::kPage) return refuse("physical segment");
        for (uint64_t in = 0; in + job::kPage <= len && off < b.bytes; in += job::kPage, off += job::kPage)
            if (!st->space.map(va + off, pa + in, writable)) return refuse("page table");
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

/* Lock held. A free slot owned by `owner`, or nullptr. */
Bo *claim(const void *owner) noexcept {
    if (wedged || !ready()) return nullptr;
    for (auto &b : st->bos)
        if (!b.owner) {
            b.owner = owner;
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
    refusal = "no free buffer";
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
    kpi_IOLockUnlock(core::lock());
}

StepReport submit_chain(const void *owner, uint64_t head_va, bool full_sync) noexcept {
    StepReport rep;
    if (!owner || !core::powered() || (head_va & 63u)) return rep;
    kpi_IOLockLock(core::lock());
    const Bo *head = nullptr;
    if (st)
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
        if (!job::enable_as(gpu, clock, kAs, st->space.transtab(), job::kTranscfgLegacy)) {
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
