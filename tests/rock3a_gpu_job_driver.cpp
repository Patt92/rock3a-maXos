// Host model of the Mali-G52 MMU (ARM_MALI_LPAE walk) and job slot 1 for rock3a/gpu_mali_job_rk3568.hpp.
// The model reads the page tables the code builds the way the hardware walks them; it does not reuse the
// code's own encoders, so a wrong level index, entry type or permission makes the job fault.
#include "rock3a/gpu_mali_job_rk3568.hpp"

#include <cstdio>
#include <cstring>

using namespace ravyn::rk3568_mali::job;

namespace {
enum class Fault { None, AsStuck, NoRun, Busy, ReadOnly, WrongType };

struct Clock {
    uint64_t t = 0;
    uint64_t now_us() const { return t; }
    uint64_t spun = 0;
    void delay_us(uint32_t us) { t += us, spun += us; }
    void sleep_ms(uint32_t ms) { t += ms * 1000u; }
};

alignas(4096) uint8_t ram[kPages * kPage];
constexpr uint64_t kRamPa = 0x3b40'0000ULL;

// Records cache-maintenance calls on the model RAM: [first, last) byte offsets, in call order.
struct SyncLog {
    unsigned calls = 0;
    uint32_t off[4]{}, len[4]{};
} sync_log;
void record_sync(uintptr_t cpu, uint32_t len) {
    if (sync_log.calls < 4) {
        sync_log.off[sync_log.calls] = static_cast<uint32_t>(cpu - reinterpret_cast<uintptr_t>(ram));
        sync_log.len[sync_log.calls] = len;
    }
    ++sync_log.calls;
}

struct Gpu {
    Fault fault = Fault::None;
    mutable uint32_t v[0x4000 / 4]{};
    mutable uint64_t transtab = 0;
    mutable uint32_t transcfg = 0, memattr = 0, updates = 0, locks = 0, flushes = 0;
    mutable bool configured_before_start = false;
    mutable bool stalled = false; // MMU fault: the job waits until its address space is disabled

    uint32_t rd32(uint32_t off) const { return v[off / 4]; }

    uint64_t *entry(uint64_t pa) const {
        if (pa < kRamPa || pa + 8 > kRamPa + sizeof(ram)) return nullptr;
        return reinterpret_cast<uint64_t *>(ram + (pa - kRamPa));
    }
    /* Returns the physical address or ~0 on a translation or permission fault. */
    uint64_t translate(uint64_t va, bool write) const {
        if ((transtab & 0xfff) != kTranstabFlags || transcfg != kTranscfgLegacy) return ~0ULL;
        uint64_t table = transtab & kPteAddr;
        for (unsigned level = 0; level < 4; ++level) {
            const uint64_t *e = entry(table + ((va >> (39 - 9 * level)) & 511) * 8);
            if (!e) return ~0ULL;
            const uint64_t pte = *e;
            if (level < 3) {
                if ((pte & 3) != 3) return ~0ULL;
                table = pte & kPteAddr;
                continue;
            }
            if ((pte & 3) != 1 || !(pte & (1u << 6)) || (write && !(pte & (2u << 6)))) return ~0ULL;
            return (pte & kPteAddr) | (va & 0xfff);
        }
        return ~0ULL;
    }
    void fault_at(uint64_t va) const {
        v[(kAs0 + kAsFaultStatus) / 4] = 0x3c3u; // translation fault, write
        v[(kAs0 + kAsFaultAddress) / 4] = static_cast<uint32_t>(va);
        v[kMmuIntRawstat / 4] |= 1u;
        stalled = true;
    }
    void job_error(uint32_t status) const {
        v[kJobIntRawstat / 4] |= kSlotMask & 0xffff0000u;
        v[kJsStatus / 4] = status;
    }
    void execute() const {
        const uint64_t head = v[kJsHeadNext / 4] | uint64_t{v[kJsHeadNext / 4 + 1]} << 32;
        const uint64_t hpa = translate(head, true);
        if (hpa == ~0ULL || !entry(hpa + 0x38)) return fault_at(head);
        const uint64_t flags = *entry(hpa + 0x10);
        if ((flags & 1) == 0 || ((flags >> 1) & 0x7f) != 2 || *entry(hpa + 0x18) != 0) return fault_at(head);
        const uint64_t dst = *entry(hpa + 0x20);
        const uint32_t type = static_cast<uint32_t>(*entry(hpa + 0x28));
        const uint64_t dpa = translate(dst, true);
        if (type != 6) return job_error(0x58); // job config fault
        if (dpa == ~0ULL) return fault_at(dst);
        *reinterpret_cast<uint32_t *>(ram + (dpa - kRamPa)) = static_cast<uint32_t>(*entry(hpa + 0x30));
        *reinterpret_cast<uint32_t *>(ram + (hpa - kRamPa)) = kExceptionDone;
        v[kJsStatus / 4] = kExceptionDone;
        v[kJobIntRawstat / 4] |= kSlotMask & 0xffffu;
    }
    void wr32(uint32_t off, uint32_t val) const {
        if (off == kJobIntClear || off == kMmuIntClear) {
            v[(off == kJobIntClear ? kJobIntRawstat : kMmuIntRawstat) / 4] &= ~val;
        } else if (off == kAs0 + kAsCommand) {
            if (fault == Fault::AsStuck) v[(kAs0 + kAsStatus) / 4] = kAsActive;
            if (val == kAsCmdLock) ++locks;
            if (val == kAsCmdFlushMem) ++flushes;
            if (val == kAsCmdUpdate) {
                ++updates;
                transtab = v[(kAs0 + kAsTranstab) / 4] | uint64_t{v[(kAs0 + kAsTranstab) / 4 + 1]} << 32;
                transcfg = v[(kAs0 + kAsTranscfg) / 4];
                memattr = v[(kAs0 + kAsMemattr) / 4];
                if (stalled && transcfg == kTranscfgUnmapped) {
                    stalled = false;
                    job_error(0x40); // the stalled job ends with a fault once the space is gone
                }
            }
        } else if (off == kJsCommandNext && val == kJsStart) {
            configured_before_start = v[kJsConfigNext / 4] == kJsConfig && v[kJsAffinityNext / 4] == 1u;
            if (fault != Fault::NoRun) execute();
        } else if (off == kJsCommand && val == kJsHardStop) {
            if (!stalled) v[kJobIntRawstat / 4] |= kSlotMask & 0xffff0000u;
        } else {
            v[off / 4] = val;
        }
    }
};

struct Bench {
    Gpu gpu;
    Clock clock;
    Memory m{kRamPa, reinterpret_cast<uintptr_t>(ram), record_sync};
    explicit Bench(Fault f) {
        std::memset(ram, 0, sizeof(ram));
        sync_log = {};
        gpu.fault = f;
        if (f == Fault::Busy) gpu.v[kJsCommandNext / 4] = kJsStart;
        build(m);
        if (f == Fault::ReadOnly) ram[3 * kPage] &= ~0x80u; // drop the write permission of the data page
        if (f == Fault::WrongType) ram[4 * kPage + 0x28] = 7u; // Immediate 64 is not what the code asked for
    }
    Result run() { return ravyn::rk3568_mali::job::run(gpu, clock, m, 1u); }
};

bool writes_value() {
    Bench b(Fault::None);
    const Result r = b.run();
    uint32_t value = 0;
    std::memcpy(&value, ram + kDataPage * kPage + kResultOffset, 4);
    return r.outcome == Outcome::kOk && r.stopped && r.value == kValue && value == kValue &&
           r.exception == kExceptionDone && b.gpu.configured_before_start && b.gpu.updates == 1 &&
           b.gpu.locks == 1 && b.gpu.flushes == 1 && b.gpu.memattr == kMemattr &&
           !(b.gpu.v[kJobIntRawstat / 4] & kSlotMask);
}

/* build() writes back the table pages, then the job page, before the AS update; the M2 check drops the
 * result page's lines before reading what the GPU wrote. */
bool syncs() {
    Bench b(Fault::None);
    const bool built = sync_log.calls == 2 && sync_log.off[0] == 0 && sync_log.len[0] == kDataPage * kPage &&
                       sync_log.off[1] == kDataPage * kPage && sync_log.len[1] == kPage;
    const Result r = b.run();
    return built && r.outcome == Outcome::kOk && sync_log.calls == 3 && sync_log.off[2] == kDataPage * kPage &&
           sync_log.len[2] == kPage;
}

/* Every data page appears at kGpuVa + i * kPage, writable; the page after the pool does not. */
bool pool() {
    Bench b(Fault::None);
    b.gpu.transtab = (kRamPa & kPteAddr) | kTranstabFlags;
    for (uint32_t i = 0; i < kDataPages; ++i)
        if (b.gpu.translate(kGpuVa + uint64_t{i} * kPage + 8, true) != kRamPa + (kDataPage + i) * kPage + 8) return false;
    return b.gpu.translate(kGpuVa + uint64_t{kDataPages} * kPage, false) == ~0ULL;
}

bool layout() {
    return level_index(kGpuVa, 0) == 0 && level_index(kGpuVa, 1) == 0 && level_index(kGpuVa, 2) == 8 &&
           level_index(kGpuVa, 3) == 0 && page_entry(0x3b40'4000ULL) == 0x3b40'42c1ULL &&
           table_entry(0x3b40'1000ULL) == 0x3b40'1003ULL && kMemattr == 0x888d88u &&
           kJsConfig == 0x0008'3300u && kSlotMask == 0x20002u && slot_for_job(1u | (9u << 1)) == 0u &&
           slot_for_job(1u | (4u << 1)) == 1u && slot_for_job(1u | (2u << 1)) == 1u && js_reg(0, kJsHeadNextOff) == 0x1840u &&
           kJsCommandNext == 0x18e0u;
}

bool faults() {
    Bench ro(Fault::ReadOnly);
    const Result a = ro.run();
    Bench type(Fault::WrongType);
    const Result b = type.run();
    // The MMU fault is reported as such and ends with the space disabled; a bad job type is a job error.
    return a.outcome == Outcome::kMmuFault && a.stopped && a.value == 0 && (a.mmu_rawstat & 1u) &&
           a.fault_address == kGpuVa /* the header shares the read-only page */ && ro.gpu.transcfg == kTranscfgUnmapped &&
           b.outcome == Outcome::kJobError && b.value == 0 && !(b.mmu_rawstat & 1u);
}

bool timeout_stops_slot() {
    Bench b(Fault::NoRun);
    const Result r = b.run();
    return r.outcome == Outcome::kTimeout && r.stopped && r.value == 0 && b.clock.t >= kJobTimeoutUs;
}

// A pass longer than the former 100 ms limit is not stopped, and the wait sleeps instead of spinning.
bool long_job_completes() {
    Clock clock;
    const bool done = wait_job(clock, [&] { return clock.t >= 300000u; });
    Clock quick;
    const bool soon = wait_job(quick, [&] { return quick.t >= 200u; });
    Clock never;
    const bool ended = wait_job(never, [] { return false; });
    return done && clock.t < 302000u && clock.spun <= kJobSpinUs + 10u && soon && quick.t == 200u && !ended &&
           never.t >= kJobTimeoutUs && never.t <= kJobTimeoutUs + 2000u;
}

bool refuses() {
    Bench busy(Fault::Busy);
    const Result a = busy.run();
    Bench stuck(Fault::AsStuck);
    const Result b = stuck.run();
    return a.outcome == Outcome::kSlotBusy && busy.gpu.updates == 0 && b.outcome == Outcome::kAsStuck &&
           stuck.gpu.v[kJsCommandNext / 4] == 0 && stuck.clock.t <= 3 * kAsTimeoutUs + 100;
}

bool disables() {
    Bench b(Fault::None);
    b.run();
    return disable_as0(b.gpu, b.clock) && b.gpu.transcfg == kTranscfgUnmapped && b.gpu.transtab == 0 &&
           b.gpu.memattr == 0 && b.gpu.translate(kGpuVa, false) == ~0ULL;
}
} // namespace

int main(int argc, char **argv) {
    if (argc == 1) return std::puts("writes_value syncs pool layout faults timeout_stops_slot long_job_completes refuses disables") < 0;
    if (!std::strcmp(argv[1], "writes_value")) return !writes_value();
    if (!std::strcmp(argv[1], "syncs")) return !syncs();
    if (!std::strcmp(argv[1], "pool")) return !pool();
    if (!std::strcmp(argv[1], "layout")) return !layout();
    if (!std::strcmp(argv[1], "faults")) return !faults();
    if (!std::strcmp(argv[1], "timeout_stops_slot")) return !timeout_stops_slot();
    if (!std::strcmp(argv[1], "long_job_completes")) return !long_job_completes();
    if (!std::strcmp(argv[1], "refuses")) return !refuses();
    if (!std::strcmp(argv[1], "disables")) return !disables();
    return 2;
}
