#pragma once
/* Mali-G52 jobs on address space 0, polled: the page pool, M2's WRITE_VALUE job and any job chain
 * (M3 compute) uploaded into the pool.
 *
 * Page tables: Linux io-pgtable-arm.c ARM_MALI_LPAE (what panfrost uses on the RK3568, no
 * GPU_QUIRK_FORCE_AARCH64_PGTABLE): 4 KiB granule, always 4 levels from level 0, table entries type 3,
 * leaves type 1 at every level, stage-2-style HAP read/write bits, SH_OS, attribute index 0, no AF bit.
 * TRANSTAB = table | READ_INNER | ADRMODE_TABLE, MEMATTR as arm_mali_lpae_alloc_pgtable, TRANSCFG legacy.
 * AS commands follow panfrost_mmu.c (lock region, FLUSH_MEM, UPDATE, AS_ACTIVE polls).
 * Job: Mesa src/panfrost/genxml/v7.xml "Write Value Job" (32-byte Job Header, payload at 32) and the
 * panfrost_job.c JS_*_NEXT submit sequence without flush reduction.
 *
 * Memory contract: `Memory` is physically contiguous and owned by the caller; tables use pages 0..3,
 * data pages 4..4+kDataPages-1 appear at kGpuVa onward. The CPU writes before the AS update, then `sync`
 * cleans and invalidates its cache lines (map_pool()/write_value_job() do it); after the job slot reports
 * done or error, `sync` drops stale lines before the CPU reads results (callers of submit() do it). The GPU's own caches are cleaned and
 * invalidated by the job slot (JS_CONFIG start/end flush). */
#include <stdint.h>

#include "rk3568_vo_soc.hpp"

namespace ravyn::rk3568_mali::job {
using rk3568_vo::poll;

inline constexpr uint32_t kPage = 4096u, kDataPage = 4u, kDataPages = 16u, kPages = kDataPage + kDataPages;
inline constexpr uint64_t kGpuVa = 0x0100'0000ULL;  // panfrost leaves the first 32 MiB unused; 16 MiB is page-aligned
inline constexpr uint32_t kResultOffset = 0x100u;
inline constexpr uint32_t kValue = 0x4d41'4c49u;     // "MALI"

inline constexpr uint64_t kPteTable = 3u, kPteLeaf = 1u, kPteRead = 1u << 6, kPteWrite = 2u << 6,
                          kPteShOuter = 2u << 8, kPteAddr = 0x0000'ffff'ffff'f000ULL;
inline constexpr uint64_t kTranstabFlags = (1u << 2) | 3u;               // READ_INNER | ADRMODE_TABLE
inline constexpr uint32_t kMemattr = 0x88u | (0x8du << 8) | (0x88u << 16); // NC, cache, device indices

/* panfrost_regs.h */
inline constexpr uint32_t kMmuIntRawstat = 0x2000, kMmuIntClear = 0x2004, kMmuIntMask = 0x2008;
inline constexpr uint32_t kAs0 = 0x2400, kAsStride = 0x40;
constexpr uint32_t as_reg(uint32_t as, uint32_t reg) noexcept {
    return kAs0 + as * kAsStride + reg;
}
inline constexpr uint32_t kAsTranstab = 0x00, kAsMemattr = 0x08, kAsLockaddr = 0x10, kAsCommand = 0x18,
                          kAsFaultStatus = 0x1c, kAsFaultAddress = 0x20, kAsStatus = 0x28, kAsTranscfg = 0x30;
inline constexpr uint32_t kAsCmdUpdate = 1, kAsCmdLock = 2, kAsCmdFlushMem = 5, kAsActive = 1u;
inline constexpr uint32_t kTranscfgLegacy = 0, kTranscfgUnmapped = 1;
inline constexpr uint32_t kJobIntRawstat = 0x1000, kJobIntClear = 0x1004, kJobIntMask = 0x1008;
/* Job slot registers: slot 0 runs fragment jobs, slot 1 vertex, compute, tiler and write-value jobs. */
inline constexpr uint32_t kGpuIrqRawstat = 0x20, kGpuIrqClear = 0x24, kGpuFaultStatus = 0x3c, kGpuFaultAddress = 0x40;
inline constexpr uint32_t kJsCommandOff = 0x20, kJsStatusOff = 0x24, kJsHeadNextOff = 0x40, kJsAffinityNextOff = 0x50,
                          kJsConfigNextOff = 0x58, kJsCommandNextOff = 0x60;
constexpr uint32_t js_reg(uint32_t slot, uint32_t off) noexcept {
    return 0x1800 + slot * 0x80 + off;
}
inline constexpr uint32_t kSlot = 1u;
inline constexpr uint32_t kJsCommand = js_reg(kSlot, kJsCommandOff), kJsStatus = js_reg(kSlot, kJsStatusOff),
                          kJsHeadNext = js_reg(kSlot, kJsHeadNextOff), kJsAffinityNext = js_reg(kSlot, kJsAffinityNextOff),
                          kJsConfigNext = js_reg(kSlot, kJsConfigNextOff), kJsCommandNext = js_reg(kSlot, kJsCommandNextOff);
inline constexpr uint32_t kJobTypeFragment = 9u; // Job Header word 4 bits [7:1]
constexpr uint32_t slot_for_job(uint32_t header_word4) noexcept {
    return ((header_word4 >> 1) & 0x7fu) == kJobTypeFragment ? 0u : 1u;
}
constexpr uint32_t slot_mask(uint32_t slot) noexcept {
    return 0x10001u << slot;
}
inline constexpr uint32_t kJsStart = 1u, kJsHardStop = 3u;
inline constexpr uint32_t kJsConfig = (8u << 16) | (3u << 8) | (3u << 12); // AS in [3:0], priority 8, flush on start/end
inline constexpr uint32_t kSlotMask = slot_mask(kSlot);
inline constexpr uint32_t kExceptionDone = 0x01u;

// A job over the limit is hard-stopped (exception 0x04, TERMINATED) and the CPU draws the pass again. The login
// window's first pass (1920x1080, 7 full-screen layers of QuartzCore's largest fragment program) takes 2.9 s at
// 500 MHz, far over the former 100 ms and panfrost's 500 ms; the CPU needs 67 s for it. The waiting thread
// sleeps, so a generous limit costs nothing but the wait for a GPU that hangs.
inline constexpr uint32_t kAsTimeoutUs = 100000u, kJobTimeoutUs = 10000000u, kStopTimeoutUs = 10000u;
// Most chains finish within this time and are polled without giving up the core; after it the waiting
// thread sleeps between polls, so a long pass does not keep an A55 busy.
inline constexpr uint32_t kJobSpinUs = 1000u, kJobSleepMs = 1u;

struct Memory {
    uint64_t phys = 0;
    uintptr_t cpu = 0;
    void (*sync)(uintptr_t cpu, uint32_t len) = nullptr; // CPU cache clean+invalidate; null: CPU-uncached memory
    void sync_range(uint32_t off, uint32_t len) const noexcept {
        if (sync) sync(cpu + off, len);
    }
    uint64_t rd64(uint32_t off) const noexcept { return *reinterpret_cast<const volatile uint64_t *>(cpu + off); }
    uint32_t rd32(uint32_t off) const noexcept { return *reinterpret_cast<const volatile uint32_t *>(cpu + off); }
    void wr64(uint32_t off, uint64_t v) const noexcept { *reinterpret_cast<volatile uint64_t *>(cpu + off) = v; }
};

constexpr uint64_t table_entry(uint64_t pa) noexcept {
    return (pa & kPteAddr) | kPteTable;
}
constexpr uint64_t page_entry(uint64_t pa) noexcept {
    return (pa & kPteAddr) | kPteRead | kPteWrite | kPteShOuter | kPteLeaf;
}
constexpr uint32_t level_index(uint64_t va, unsigned level) noexcept {
    return static_cast<uint32_t>((va >> (39u - 9u * level)) & 511u);
}

/* Map kGpuVa + i * kPage to data page i for every data page. Pages must be zero. */
inline void map_pool(const Memory &m) noexcept {
    for (unsigned level = 0; level < 3; ++level)
        m.wr64(level * kPage + level_index(kGpuVa, level) * 8u, table_entry(m.phys + (level + 1u) * kPage));
    for (uint32_t i = 0; i < kDataPages; ++i)
        m.wr64(3u * kPage + level_index(kGpuVa + uint64_t{i} * kPage, 3) * 8u,
               page_entry(m.phys + (kDataPage + i) * kPage));
    __atomic_thread_fence(__ATOMIC_SEQ_CST);
    m.sync_range(0u, kDataPage * kPage);
}

/* M2: a WRITE_VALUE job at the start of data page 0 that stores kValue at kGpuVa + kResultOffset. */
inline void write_value_job(const Memory &m) noexcept {
    const uint32_t job = kDataPage * kPage;
    m.wr64(job + 0x10, 1u | (2u << 1) | (1u << 16)); // 64-bit, type "Write value", index 1; no deps, next 0
    m.wr64(job + 0x20, kGpuVa + kResultOffset);
    m.wr64(job + 0x28, 6u);                          // "Immediate 32"
    m.wr64(job + 0x30, kValue);
    __atomic_thread_fence(__ATOMIC_SEQ_CST);
    m.sync_range(job, kPage);
}

inline void build(const Memory &m) noexcept {
    map_pool(m);
    write_value_job(m);
}

enum class Outcome : uint8_t { kOk, kSlotBusy, kAsStuck, kTimeout, kJobError, kWrongValue, kMmuFault };

constexpr const char *describe(Outcome o) noexcept {
    switch (o) {
    case Outcome::kOk: return "job completed";
    case Outcome::kSlotBusy: return "job slot 1 already has a queued job";
    case Outcome::kAsStuck: return "address space 0 stayed active";
    case Outcome::kTimeout: return "job did not complete";
    case Outcome::kJobError: return "job slot reported an error";
    case Outcome::kWrongValue: return "job completed but the result is wrong";
    case Outcome::kMmuFault: return "the job faulted in the GPU MMU";
    }
    return "unknown";
}

struct Result {
    Outcome outcome = Outcome::kTimeout;
    bool stopped = true; // false: the slot may still run, so the memory must stay allocated
    uint32_t js_status = 0, job_rawstat = 0, exception = 0, value = 0, mmu_rawstat = 0, fault_status = 0;
    uint64_t fault_address = 0;
    // Read after every job for faults that are not GPU MMU page faults (IMPRECISE_FAULT and the like):
    // GPU_IRQ_RAWSTAT, GPU_FAULTSTATUS and GPU_FAULTADDRESS (panfrost_gpu_irq_handler), and the address
    // space's fault status even without an MMU interrupt (it may then be stale).
    uint32_t gpu_irq_rawstat = 0, gpu_fault_status = 0, as_fault_raw = 0;
    uint64_t gpu_fault_address = 0;
};

template <typename Gpu, typename Clock> bool as_idle(const Gpu &gpu, Clock &clock, uint32_t as) noexcept {
    return poll(clock, kAsTimeoutUs, 10, [&] { return !(gpu.rd32(as_reg(as, kAsStatus)) & kAsActive); });
}
template <typename Gpu, typename Clock>
bool as_command(const Gpu &gpu, Clock &clock, uint32_t as, uint32_t cmd) noexcept {
    if (!as_idle(gpu, clock, as)) return false;
    gpu.wr32(as_reg(as, kAsCommand), cmd);
    return as_idle(gpu, clock, as);
}

/* panfrost_mmu_enable: lock the whole space (width 63), FLUSH_MEM, program, UPDATE. Re-enabling before
 * every submit also drops all TLB entries of the address space, so table edits need no separate flush. */
template <typename Gpu, typename Clock>
bool enable_as(const Gpu &gpu, Clock &clock, uint32_t as, uint64_t transtab, uint32_t transcfg) noexcept {
    gpu.wr32(as_reg(as, kAsLockaddr), 63u);
    gpu.wr32(as_reg(as, kAsLockaddr) + 4, 0u);
    if (!as_command(gpu, clock, as, kAsCmdLock) || !as_command(gpu, clock, as, kAsCmdFlushMem)) return false;
    gpu.wr32(as_reg(as, kAsTranstab), static_cast<uint32_t>(transtab));
    gpu.wr32(as_reg(as, kAsTranstab) + 4, static_cast<uint32_t>(transtab >> 32));
    gpu.wr32(as_reg(as, kAsMemattr), transcfg == kTranscfgLegacy ? kMemattr : 0u);
    gpu.wr32(as_reg(as, kAsMemattr) + 4, 0u);
    gpu.wr32(as_reg(as, kAsTranscfg), transcfg);
    gpu.wr32(as_reg(as, kAsTranscfg) + 4, 0u);
    return as_command(gpu, clock, as, kAsCmdUpdate);
}
/* panfrost_mmu_disable: afterwards the GPU cannot reach memory through `as`. */
template <typename Gpu, typename Clock> bool disable_as(const Gpu &gpu, Clock &clock, uint32_t as) noexcept {
    return enable_as(gpu, clock, as, 0u, kTranscfgUnmapped);
}

/* Wait for a job: poll() for kJobSpinUs, then one look per kJobSleepMs. Bounded in time and in iterations,
 * like poll(). The caller may hold an IOLock (a mutex) but no spinlock. */
template <typename Clock, typename Predicate> bool wait_job(Clock &clock, Predicate ready) noexcept {
    const uint64_t start = clock.now_us();
    if (poll(clock, kJobSpinUs, 10, ready)) return true;
    for (uint32_t n = 0; n < kJobTimeoutUs / (kJobSleepMs * 1000u); ++n) {
        if (clock.now_us() - start >= kJobTimeoutUs) break;
        clock.sleep_ms(kJobSleepMs);
        if (ready()) return true;
    }
    return ready();
}

/* The job is run in three stages so the on-demand client can stop between them. */
template <typename Gpu> bool slot_idle(const Gpu &gpu, uint32_t slot = kSlot) noexcept {
    return gpu.rd32(js_reg(slot, kJsCommandNextOff)) == 0u;
}

/* Interrupts stay masked (completion is polled); stale raw status is cleared. */
template <typename Gpu> void quiet_interrupts(const Gpu &gpu) noexcept {
    gpu.wr32(kMmuIntMask, 0u);
    gpu.wr32(kJobIntMask, 0u);
    gpu.wr32(kMmuIntClear, ~0u);
    gpu.wr32(kJobIntClear, ~0u);
}

/* The diagnostic pool (M2/M3) uses address space 0. */
template <typename Gpu, typename Clock> bool map_as0(const Gpu &gpu, Clock &clock, const Memory &m) noexcept {
    return enable_as(gpu, clock, 0u, (m.phys & kPteAddr) | kTranstabFlags, kTranscfgLegacy);
}

/* Start the job chain at `head` (a GPU VA of address space `as`) on slot 1, poll for completion,
 * hard-stop on timeout, read and clear the status. Does not read memory: the caller syncs and checks. */
template <typename Gpu, typename Clock>
Result submit(const Gpu &gpu, Clock &clock, uint64_t head, uint32_t shader_present, uint32_t as = 0u,
              uint32_t slot = kSlot) noexcept {
    Result r;
    const uint32_t mask = slot_mask(slot);
    gpu.wr32(js_reg(slot, kJsHeadNextOff), static_cast<uint32_t>(head));
    gpu.wr32(js_reg(slot, kJsHeadNextOff) + 4, static_cast<uint32_t>(head >> 32));
    gpu.wr32(js_reg(slot, kJsAffinityNextOff), shader_present);
    gpu.wr32(js_reg(slot, kJsAffinityNextOff) + 4, 0u);
    gpu.wr32(js_reg(slot, kJsConfigNextOff), kJsConfig | as);
    gpu.wr32(js_reg(slot, kJsCommandNextOff), kJsStart);
    // A page or bus fault in `as` (MMU_INT bits as and as + 16) stalls the job until the space is handled.
    const uint32_t fault_bits = (1u << as) | (1u << (as + 16u));
    auto job_done = [&] { return (gpu.rd32(kJobIntRawstat) & mask) != 0; };
    bool finished = wait_job(clock, [&] { return job_done() || (gpu.rd32(kMmuIntRawstat) & fault_bits); });
    r.mmu_rawstat = gpu.rd32(kMmuIntRawstat);
    const bool faulted = (r.mmu_rawstat & fault_bits) != 0;
    if (faulted) {
        // The fault registers keep their last values; they describe this job only when it faulted.
        r.fault_status = gpu.rd32(as_reg(as, kAsFaultStatus));
        r.fault_address = gpu.rd32(as_reg(as, kAsFaultAddress)) |
                          uint64_t{gpu.rd32(as_reg(as, kAsFaultAddress) + 4)} << 32;
        // panfrost_mmu_irq_handler_thread for an unhandled fault: clear it, then disable the address space so
        // the stalled accesses fail and the job ends with a fault status.
        gpu.wr32(kMmuIntClear, fault_bits);
        disable_as(gpu, clock, as);
        finished = poll(clock, kStopTimeoutUs, 10, job_done);
    }
    if (!finished) {
        gpu.wr32(js_reg(slot, kJsCommandOff), kJsHardStop);
        r.stopped = poll(clock, kStopTimeoutUs, 10, job_done);
    }
    r.job_rawstat = gpu.rd32(kJobIntRawstat);
    r.js_status = gpu.rd32(js_reg(slot, kJsStatusOff));
    r.gpu_irq_rawstat = gpu.rd32(kGpuIrqRawstat);
    r.gpu_fault_status = gpu.rd32(kGpuFaultStatus);
    r.gpu_fault_address = gpu.rd32(kGpuFaultAddress) | uint64_t{gpu.rd32(kGpuFaultAddress + 4)} << 32;
    r.as_fault_raw = gpu.rd32(as_reg(as, kAsFaultStatus));
    if (r.gpu_irq_rawstat & 1u) gpu.wr32(kGpuIrqClear, 1u); // GPU_FAULT
    gpu.wr32(kJobIntClear, mask);
    gpu.wr32(kMmuIntClear, ~0u);
    if (faulted) r.outcome = Outcome::kMmuFault;
    else if (!finished) r.outcome = Outcome::kTimeout;
    else if (r.job_rawstat & (mask & 0xffff0000u)) r.outcome = Outcome::kJobError;
    else r.outcome = Outcome::kOk;
    return r;
}

/* M2 check after submit(): the GPU wrote kValue and DONE into the job header. */
inline void check_write_value(const Memory &m, Result &r) noexcept {
    const uint32_t data = kDataPage * kPage;
    m.sync_range(data, kPage);
    r.exception = m.rd32(data);
    r.value = m.rd32(data + kResultOffset);
    if (r.outcome == Outcome::kOk && (r.value != kValue || (r.exception & 0xffu) != kExceptionDone))
        r.outcome = Outcome::kWrongValue;
}

/* All three stages at once (host model). */
template <typename Gpu, typename Clock>
Result run(const Gpu &gpu, Clock &clock, const Memory &m, uint32_t shader_present) noexcept {
    Result r;
    if (!slot_idle(gpu)) {
        r.outcome = Outcome::kSlotBusy;
        return r;
    }
    quiet_interrupts(gpu);
    if (!map_as0(gpu, clock, m)) {
        r.outcome = Outcome::kAsStuck;
        return r;
    }
    r = submit(gpu, clock, kGpuVa, shader_present);
    check_write_value(m, r);
    return r;
}

template <typename Gpu, typename Clock> bool disable_as0(const Gpu &gpu, Clock &clock) noexcept {
    return disable_as(gpu, clock, 0u);
}
} // namespace ravyn::rk3568_mali::job
