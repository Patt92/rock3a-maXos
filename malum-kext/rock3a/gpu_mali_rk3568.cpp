#include "gpu_mali_rk3568.hpp"
#include "gpu_mali_core_rk3568.hpp"
#include "gpu_mali_steps_rk3568.hpp"
#include "malum_platform.hpp"
#include "pmic_rk809.hpp"
#include "vma2_kpi.hpp"

namespace ravyn::rk3568_mali {
namespace {
// Mappings live for the kernel lifetime; the GPU stays powered for the stages that follow.
MmioRegion cru, pmu, gpu;
bool attempted = false;
Probe probe{};
bool powered = false; // M1 passed; set once at boot, before the client is published

// M2 state. `lock` serializes stages, status and the clock write across all clients. A stage holds it
// for its bounded hardware waits (AS commands 100 ms each, job 100 ms + hard stop 10 ms).
IOLock *lock = nullptr;
StepId next = StepId::kAllocate;
platform::CachedDmaRegion pages;

void sync_cpu(uintptr_t cpu, uint32_t len) noexcept {
    cpu_cache_clean_inv(reinterpret_cast<void *>(cpu), len);
}
job::Memory memory() noexcept {
    return job::Memory{pages.phys, reinterpret_cast<uintptr_t>(pages.cpu), sync_cpu};
}

struct BootClock {
    uint64_t now_us() const noexcept { return now_usec(); }
    void delay_us(uint32_t us) const noexcept { kpi_IODelay(us); }
    void sleep_ms(uint32_t ms) const noexcept { kpi_IOSleep(ms); }
};

void publish(const Probe &p) noexcept {
    auto *platform = kpi_IOService_getPlatform();
    if (!platform) return;
    kpi_IORegistryEntry_setPropU64(platform, "Rock3aMaliGpuId", p.gpu_id, 32u);
    kpi_IORegistryEntry_setPropU64(platform, "Rock3aMaliShaderPresent", p.shader_present, 32u);
    kpi_IORegistryEntry_setPropU64(platform, "Rock3aMaliMmuFeatures", p.mmu_features, 32u);
    kpi_IORegistryEntry_setPropU64(platform, "Rock3aMaliClkselCon6", p.clksel6, 32u);
    kpi_IORegistryEntry_setPropU64(platform, "Rock3aMaliTilerFeatures", p.tiler_features, 32u);
    kpi_IORegistryEntry_setPropU64(platform, "Rock3aMaliCoreFeatures", p.core_features, 32u);
    kpi_IORegistryEntry_setPropU64(platform, "Rock3aMaliL2Features", p.l2_features, 32u);
    kpi_IORegistryEntry_setPropBool(platform, "Rock3aMaliPowered", p.stage == Stage::kOk);
}

bool allocate() noexcept {
    const uint32_t pa_bits = (probe.mmu_features >> 8) & 0xffu;
    if (!(probe.js_present & (1u << job::kSlot)) || !(probe.as_present & 1u) || pa_bits < 32u) {
        klog("[ROCK3A-MALI] M2 refused: JS=0x%x AS=0x%x PA bits %u\n", probe.js_present, probe.as_present, pa_bits);
        return false;
    }
    if (!pages.alloc(job::kPages * job::kPage) || pages.phys + pages.size_bytes > (1ULL << 32)) {
        klog("[ROCK3A-MALI] M2: no contiguous DMA pages below 4 GiB\n");
        pages.release();
        return false;
    }
    job::build(memory());
    return true;
}

StepReport run_step() noexcept {
    StepReport rep;
    BootClock clock;
    const job::Memory m = memory();
    rep.step = static_cast<uint32_t>(next);
    switch (next) {
    case StepId::kAllocate:
        rep.ok = allocate();
        if (rep.ok) next = StepId::kMapAs0;
        break;
    case StepId::kMapAs0:
        rep.ok = job::slot_idle(gpu);
        if (rep.ok) {
            job::quiet_interrupts(gpu);
            rep.ok = job::map_as0(gpu, clock, m);
        }
        next = rep.ok ? StepId::kSubmit : StepId::kUnmapAs0;
        break;
    case StepId::kSubmit:
        rep.result = job::submit(gpu, clock, job::kGpuVa, probe.shader_present);
        job::check_write_value(m, rep.result);
        rep.ok = rep.result.outcome == job::Outcome::kOk;
        next = StepId::kUnmapAs0;
        // A slot that did not stop may still write the pages: reset the GPU before they can be freed.
        if (!rep.result.stopped && !core::recover()) next = StepId::kSubmit;
        break;
    case StepId::kUnmapAs0:
        rep.ok = job::disable_as0(gpu, clock);
        if (rep.ok) next = StepId::kFree;
        break;
    case StepId::kFree:
        pages.release();
        rep.ok = true;
        next = StepId::kAllocate;
        break;
    }
    rep.pages = pages.phys;
    return rep;
}
} // namespace

namespace core {
IOLock *lock() noexcept {
    return rk3568_mali::lock;
}
const MmioRegion &gpu() noexcept {
    return rk3568_mali::gpu;
}
const Probe &probe() noexcept {
    return rk3568_mali::probe;
}
bool powered() noexcept {
    return __atomic_load_n(&rk3568_mali::powered, __ATOMIC_ACQUIRE);
}
bool recover() noexcept {
    BootClock clock;
    const Probe p = bring_up(cru, pmu, rk3568_mali::gpu, clock);
    klog("[ROCK3A-MALI] GPU reset after a job that did not stop: %s%s\n", describe(p.stage),
         p.hard_reset ? " (hard reset)" : "");
    if (p.stage != Stage::kOk) return false;
    rk3568_mali::probe = p;
    // The pool's job and AS0 are gone with the reset; its pages may be freed now.
    if (rk3568_mali::next != StepId::kAllocate) rk3568_mali::next = pages.cpu ? StepId::kFree : StepId::kAllocate;
    return true;
}
} // namespace core

Status status() noexcept {
    Status s;
    s.powered = __atomic_load_n(&powered, __ATOMIC_ACQUIRE);
    if (!s.powered) return s;
    kpi_IOLockLock(lock);
    s.gpu_id = probe.gpu_id;
    s.clksel6 = cru.rd32(kCruClkselCon6);
    s.next_step = static_cast<uint32_t>(next);
    kpi_IOLockUnlock(lock);
    return s;
}

Dump dump() noexcept {
    Dump d;
    if (!__atomic_load_n(&powered, __ATOMIC_ACQUIRE)) return d;
    kpi_IOLockLock(lock);
    if (pages.cpu) {
        const uint32_t off[5] = {0u * job::kPage + job::level_index(job::kGpuVa, 0) * 8u,
                                 1u * job::kPage + job::level_index(job::kGpuVa, 1) * 8u,
                                 2u * job::kPage + job::level_index(job::kGpuVa, 2) * 8u,
                                 3u * job::kPage + job::level_index(job::kGpuVa, 3) * 8u,
                                 job::kDataPage * job::kPage + 0x10u};
        const job::Memory m = memory();
        for (unsigned i = 0; i < 5; ++i) {
            d.cached[i] = m.rd64(off[i]);
            m.sync_range(off[i], 8u);
            d.dram[i] = m.rd64(off[i]);
        }
    }
    d.transtab = gpu.rd32(job::kAs0 + job::kAsTranstab) | uint64_t{gpu.rd32(job::kAs0 + job::kAsTranstab + 4)} << 32;
    kpi_IOLockUnlock(lock);
    return d;
}

StepReport step() noexcept {
    if (!__atomic_load_n(&powered, __ATOMIC_ACQUIRE)) return {};
    kpi_IOLockLock(lock);
    klog("[ROCK3A-MALI] M2 stage %u starting\n", static_cast<unsigned>(next));
    const StepReport rep = run_step();
    const job::Result &r = rep.result;
    klog("[ROCK3A-MALI] M2 stage %u %s: %s value=0x%08x exception=0x%08x JS_STATUS=0x%x JOB_RAWSTAT=0x%x "
         "MMU_RAWSTAT=0x%x AS0 fault=0x%x at 0x%llx pages=0x%llx next=%u\n",
         rep.step, rep.ok ? "ok" : "FAILED", rep.step == 3u ? job::describe(r.outcome) : "-", r.value, r.exception,
         r.js_status, r.job_rawstat, r.mmu_rawstat, r.fault_status, static_cast<unsigned long long>(r.fault_address),
         static_cast<unsigned long long>(rep.pages), static_cast<unsigned>(next));
    kpi_IOLockUnlock(lock);
    return rep;
}

/* M3: the pool is idle between M2 stages 1 and 2 (allocated, tables built, AS0 off). Only then may the
 * CPU write or read data pages, and only then may a chain run (map, submit, unmap in one call). */
bool pool_idle() noexcept {
    return next == StepId::kMapAs0 && pages.cpu;
}

bool upload(uint32_t page, const void *data, uint32_t len) noexcept {
    if (!__atomic_load_n(&powered, __ATOMIC_ACQUIRE) || page >= job::kDataPages || len != job::kPage) return false;
    kpi_IOLockLock(lock);
    const bool ok = pool_idle();
    if (ok) {
        const uint32_t off = (job::kDataPage + page) * job::kPage;
        mem_copy(pages.cpu + off, data, len);
        pages.sync(off, len);
    }
    kpi_IOLockUnlock(lock);
    return ok;
}

bool readback(uint32_t page, void *data, uint32_t len) noexcept {
    if (!__atomic_load_n(&powered, __ATOMIC_ACQUIRE) || page >= job::kDataPages || len != job::kPage) return false;
    kpi_IOLockLock(lock);
    const bool ok = pool_idle();
    if (ok) {
        const uint32_t off = (job::kDataPage + page) * job::kPage;
        pages.sync(off, len);
        mem_copy(data, pages.cpu + off, len);
    }
    kpi_IOLockUnlock(lock);
    return ok;
}

StepReport run_chain(uint32_t head_offset) noexcept {
    StepReport rep;
    if (!__atomic_load_n(&powered, __ATOMIC_ACQUIRE) || head_offset >= job::kDataPages * job::kPage ||
        (head_offset & 63u))
        return rep;
    kpi_IOLockLock(lock);
    BootClock clock;
    const job::Memory m = memory();
    const uint32_t header = job::kDataPage * job::kPage + head_offset;
    const uint32_t slot = pool_idle() ? job::slot_for_job(m.rd32(header + 0x10)) : job::kSlot;
    if (pool_idle() && job::slot_idle(gpu, slot)) {
        rep.step = 3u;
        job::quiet_interrupts(gpu);
        if (!job::map_as0(gpu, clock, m)) {
            rep.result.outcome = job::Outcome::kAsStuck;
            next = StepId::kUnmapAs0;
        } else {
            rep.result = job::submit(gpu, clock, job::kGpuVa + head_offset, probe.shader_present, 0u, slot);
            m.sync_range(header & ~(job::kPage - 1u), job::kPage);
            rep.result.exception = m.rd32(header);
            rep.ok = rep.result.outcome == job::Outcome::kOk && (rep.result.exception & 0xffu) == job::kExceptionDone;
            // Unmap once the slot stopped; a slot that did not stop needs a GPU reset first.
            if (!rep.result.stopped) {
                next = core::recover() ? StepId::kMapAs0 : StepId::kSubmit;
            } else {
                next = job::disable_as0(gpu, clock) ? StepId::kMapAs0 : StepId::kUnmapAs0;
            }
        }
    }
    rep.pages = pages.phys;
    klog("[ROCK3A-MALI] M3 chain at +0x%x: %s exception=0x%08x JS_STATUS=0x%x JOB_RAWSTAT=0x%x MMU_RAWSTAT=0x%x "
         "AS0 fault=0x%x at 0x%llx next=%u\n",
         head_offset, rep.step ? job::describe(rep.result.outcome) : "refused", rep.result.exception,
         rep.result.js_status, rep.result.job_rawstat, rep.result.mmu_rawstat, rep.result.fault_status,
         static_cast<unsigned long long>(rep.result.fault_address), static_cast<unsigned>(next));
    kpi_IOLockUnlock(lock);
    return rep;
}

uint32_t slow_clock() noexcept {
    if (!__atomic_load_n(&powered, __ATOMIC_ACQUIRE)) return 0u;
    kpi_IOLockLock(lock);
    const uint32_t before = cru.rd32(kCruClkselCon6);
    cru.wr32(kCruClkselCon6, kGpuSlowestDividerWrite);
    const uint32_t after = cru.rd32(kCruClkselCon6);
    kpi_IOLockUnlock(lock);
    klog("[ROCK3A-MALI] clk_gpu_src divider: CLKSEL_CON6 0x%08x -> 0x%08x\n", before, after);
    return after;
}

bool start() noexcept {
    if (__atomic_exchange_n(&attempted, true, __ATOMIC_ACQ_REL)) return false;
    if (!cru.map(kCruPa, kBlockSize) || !pmu.map(kPmuPa, kBlockSize) || !gpu.map(kGpuPa, kGpuSize)) {
        klog("[ROCK3A-MALI] register mapping failed\n");
        return false;
    }
    BootClock clock;
    const uint32_t before = cru.rd32(kCruClkselCon6), vdd_before = rk809::vdd_gpu_uv();
    const uint64_t gpll_hz = gpll_half_hz(cru);
    // 800 MHz at 1.000 V when NPLL is free (raise_clock_fast); otherwise, or when any step fails, vdd_gpu goes back
    // and the GPU gets GPLL / 2 as before.
    uint32_t vdd_uv = vdd_before;
    ClockRaise raised = ClockRaise::kNpllInUse;
    if (vdd_before && !(before & kGpuPreMuxPvtpll) && npll_unused(cru.rd32(kCruModeCon0))) {
        vdd_uv = rk809::set_vdd_gpu_uv(kGpuFastUv);
        raised = raise_clock_fast(cru, clock, vdd_uv);
    }
    if (raised != ClockRaise::kFast && raised != ClockRaise::kFastAlready) {
        klog("[ROCK3A-MALI] 800 MHz: %s\n", describe(raised));
        if (vdd_uv != vdd_before) vdd_uv = rk809::set_vdd_gpu_uv(vdd_before);
        raised = raise_clock(cru, vdd_uv);
    }
    klog("[ROCK3A-MALI] clock %s: CLKSEL_CON6 0x%08x -> 0x%08x, GPLL / 2 = %llu Hz, vdd_gpu %u uV\n",
         describe(raised), before, cru.rd32(kCruClkselCon6), static_cast<unsigned long long>(gpll_hz), vdd_uv);
    const Probe p = bring_up(cru, pmu, gpu, clock);
    uint64_t hz = p.stage == Stage::kOk ? measure_hz(gpu, clock) : 0u;
    if (raised == ClockRaise::kFast && hz && hz < kGpuFastMinHz) {
        const bool back = fall_back_to_gpll(cru);
        klog("[ROCK3A-MALI] NPLL / 2 measured %llu Hz, back to GPLL / 2: %s\n", static_cast<unsigned long long>(hz),
             back ? "done" : "mux did not latch");
        vdd_uv = rk809::set_vdd_gpu_uv(vdd_before);
        raised = back ? ClockRaise::kRaised : ClockRaise::kNoEffect;
        hz = measure_hz(gpu, clock);
    }
    klog("[ROCK3A-MALI] measured GPU clock %llu Hz\n", static_cast<unsigned long long>(hz));
    if (auto *platform = kpi_IOService_getPlatform()) {
        kpi_IORegistryEntry_setPropU64(platform, "Rock3aMaliMeasuredHz", hz, 64u);
        kpi_IORegistryEntry_setPropU64(platform, "Rock3aMaliGpllHalfHz", gpll_hz, 64u);
        kpi_IORegistryEntry_setPropU64(platform, "Rock3aMaliVddUv", vdd_uv, 32u);
        kpi_IORegistryEntry_setPropU64(platform, "Rock3aMaliClockRaise", static_cast<uint64_t>(raised), 32u);
        // The other clk_gpu_src parents' PLLs as firmware left them (CON1 << 32 | CON0), read only: which of them
        // could give the GPU 800 MHz (docs/GPU.md, Clock).
        static constexpr struct {
            const char *key;
            uint32_t con;
        } kPlls[] = {{"Rock3aCruCpll", 0x60u}, {"Rock3aCruNpll", 0x80u}, {"Rock3aCruVpll", 0xa0u}};
        for (const auto &pll : kPlls)
            kpi_IORegistryEntry_setPropU64(
                platform, pll.key, uint64_t{cru.rd32(pll.con + rk3568_vo::kPllCon1)} << 32 | cru.rd32(pll.con), 64u);
        kpi_IORegistryEntry_setPropU64(platform, "Rock3aCruModeCon0", cru.rd32(kCruModeCon0), 32u);
    }
    klog("[ROCK3A-MALI] %s: CLKSEL_CON6=0x%08x pd=%u GPU_ID=0x%08x%s\n", describe(p.stage), p.clksel6,
         static_cast<unsigned>(p.pd), p.gpu_id, p.hard_reset ? " (hard reset)" : "");
    if (p.gpu_id && p.stage != Stage::kNoGpu)
        klog("[ROCK3A-MALI] L2=0x%x shader=0x%x tiler=0x%x AS=0x%x JS=0x%x mmu=0x%08x l2f=0x%08x core=0x%08x "
             "tiler_f=0x%08x mem=0x%08x coherency=0x%08x\n",
             p.l2_present, p.shader_present, p.tiler_present, p.as_present, p.js_present, p.mmu_features,
             p.l2_features, p.core_features, p.tiler_features, p.mem_features, p.coherency);
    publish(p);
    if (p.stage != Stage::kOk) return false;
    lock = kpi_IOLockAlloc();
    if (!lock) return false;
    probe = p;
    __atomic_store_n(&powered, true, __ATOMIC_RELEASE);
    const bool client = publish_client();
    klog("[ROCK3A-MALI] MalumRock3aMali %s\n", client ? "registered (M2 on demand)" : "not registered");
    return client;
}
} // namespace ravyn::rk3568_mali
