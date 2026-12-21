#pragma once
/* Mali-G52 GPU virtual address space for imported buffers (M4): ARM_MALI_LPAE tables as in
 * gpu_mali_job_rk3568.hpp, for one 1 GiB window [kVmBase, kVmBase + kVmSize). Levels 0..2 are fixed
 * (one entry each); the 512 level-3 tables (2 MiB of GPU VA each) are taken from a page source on first
 * use and kept until the space is destroyed. VA ranges come from a first-fit list of free page runs.
 *
 * All-zero memory is a valid unused Space (the kext allocates it zeroed); init() binds the page source.
 * `Tables` supplies zeroed, physically addressed table pages: `bool page(uint64_t &pa, uintptr_t &cpu)`
 * and `sync(cpu, len)` (CPU cache clean+invalidate, the GPU reads tables from memory). The caller
 * serializes all calls and flushes the GPU MMU (AS lock/FLUSH_MEM/UPDATE) after map/unmap before the
 * GPU may use the range. */
#include <stdint.h>

#include "gpu_mali_job_rk3568.hpp"

namespace ravyn::rk3568_mali::vm {

inline constexpr uint64_t kVmBase = 0x4000'0000ULL, kVmSize = 0x4000'0000ULL;
inline constexpr uint32_t kVmPages = static_cast<uint32_t>(kVmSize / job::kPage);
inline constexpr uint32_t kL3Tables = 512u, kRuns = 256u;

template <typename Tables> class Space {
  public:
    /* Root tables; false when no page was available. Must succeed before any other call. */
    bool init(Tables &tables) noexcept {
        t_ = &tables;
        for (unsigned level = 0; level < 3; ++level)
            if (!t_->page(pa_[level], cpu_[level])) return false;
        for (unsigned level = 0; level < 2; ++level)
            write(cpu_[level], job::level_index(kVmBase, level), job::table_entry(pa_[level + 1]));
        runs_[0] = {0u, kVmPages};
        nruns_ = 1;
        return true;
    }
    uint64_t transtab() const noexcept { return (pa_[0] & job::kPteAddr) | job::kTranstabFlags; }

    /* Reserve `pages` contiguous GPU pages; returns the VA or 0. */
    uint64_t reserve(uint32_t pages) noexcept {
        if (!pages) return 0;
        for (uint32_t i = 0; i < nruns_; ++i) {
            if (runs_[i].count < pages) continue;
            const uint32_t first = runs_[i].first;
            runs_[i].first += pages;
            runs_[i].count -= pages;
            if (!runs_[i].count) erase(i);
            return kVmBase + uint64_t{first} * job::kPage;
        }
        return 0;
    }
    /* Return a reserved range (must not be mapped any more). False if the free list is full. */
    bool unreserve(uint64_t va, uint32_t pages) noexcept {
        const uint32_t first = static_cast<uint32_t>((va - kVmBase) / job::kPage);
        uint32_t i = 0;
        while (i < nruns_ && runs_[i].first < first) ++i;
        const bool join_prev = i > 0 && runs_[i - 1].first + runs_[i - 1].count == first;
        const bool join_next = i < nruns_ && first + pages == runs_[i].first;
        if (join_prev && join_next) {
            runs_[i - 1].count += pages + runs_[i].count;
            erase(i);
        } else if (join_prev) {
            runs_[i - 1].count += pages;
        } else if (join_next) {
            runs_[i].first = first;
            runs_[i].count += pages;
        } else {
            if (nruns_ == kRuns) return false;
            for (uint32_t j = nruns_; j > i; --j) runs_[j] = runs_[j - 1];
            runs_[i] = {first, pages};
            ++nruns_;
        }
        return true;
    }

    /* Map one 4 KiB page; `write` adds GPU write permission. False when no L3 table could be created. */
    bool map(uint64_t va, uint64_t pa, bool writable) noexcept {
        uintptr_t l3 = 0;
        if (!l3_table(va, true, l3)) return false;
        uint64_t pte = (pa & job::kPteAddr) | job::kPteRead | job::kPteShOuter | job::kPteLeaf;
        if (writable) pte |= job::kPteWrite;
        write(l3, job::level_index(va, 3), pte);
        return true;
    }
    void unmap(uint64_t va) noexcept {
        uintptr_t l3 = 0;
        if (l3_table(va, false, l3)) write(l3, job::level_index(va, 3), 0u);
    }
    /* What the GPU would see at `va` (0 = unmapped); for checks and tests. */
    uint64_t entry(uint64_t va) const noexcept {
        const uint32_t i = l3_index(va);
        return l3_cpu_[i] ? *reinterpret_cast<const volatile uint64_t *>(l3_cpu_[i] + job::level_index(va, 3) * 8u)
                          : 0u;
    }
    static constexpr bool contains(uint64_t va, uint64_t bytes) noexcept {
        return va >= kVmBase && bytes <= kVmSize && va - kVmBase <= kVmSize - bytes;
    }

  private:
    struct Run {
        uint32_t first, count;
    };
    static uint32_t l3_index(uint64_t va) noexcept { return static_cast<uint32_t>((va - kVmBase) >> 21); }
    void write(uintptr_t table, uint32_t index, uint64_t value) noexcept {
        *reinterpret_cast<volatile uint64_t *>(table + index * 8u) = value;
        t_->sync(table + index * 8u, 8u);
    }
    bool l3_table(uint64_t va, bool create, uintptr_t &cpu) noexcept {
        if (!contains(va, job::kPage)) return false;
        const uint32_t i = l3_index(va);
        if (!l3_cpu_[i]) {
            uint64_t pa = 0;
            if (!create || !t_->page(pa, l3_cpu_[i])) return false;
            write(cpu_[2], job::level_index(va, 2), job::table_entry(pa));
        }
        cpu = l3_cpu_[i];
        return true;
    }
    void erase(uint32_t i) noexcept {
        for (; i + 1 < nruns_; ++i) runs_[i] = runs_[i + 1];
        --nruns_;
    }

    Tables *t_ = nullptr;
    uint64_t pa_[3]{};
    uintptr_t cpu_[3]{};
    uintptr_t l3_cpu_[kL3Tables]{};
    Run runs_[kRuns]{};
    uint32_t nruns_ = 0;
};

} // namespace ravyn::rk3568_mali::vm
