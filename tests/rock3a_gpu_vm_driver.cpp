// Host model for rock3a/gpu_mali_vm_rk3568.hpp: table pages from a RAM array, translation by an
// independent ARM_MALI_LPAE walk (as in rock3a_gpu_job_driver.cpp), free-list behaviour.
#include "rock3a/gpu_mali_vm_rk3568.hpp"

#include <cstdio>
#include <cstring>

using namespace ravyn::rk3568_mali;

namespace {
constexpr unsigned kRamPages = 64;
alignas(4096) uint8_t ram[kRamPages * 4096];
constexpr uint64_t kRamPa = 0x2000'0000ULL;

struct Tables {
    unsigned used = 0, limit = kRamPages, syncs = 0;
    bool page(uint64_t &pa, uintptr_t &cpu) {
        if (used == limit) return false;
        std::memset(ram + used * 4096, 0, 4096);
        pa = kRamPa + used * 4096ULL;
        cpu = reinterpret_cast<uintptr_t>(ram + used * 4096);
        ++used;
        return true;
    }
    void sync(uintptr_t, uint32_t) { ++syncs; }
};

uint64_t walk(uint64_t transtab, uint64_t va, bool write) {
    if ((transtab & 0xfff) != job::kTranstabFlags) return ~0ULL;
    uint64_t table = transtab & job::kPteAddr;
    for (unsigned level = 0; level < 4; ++level) {
        if (table < kRamPa || table >= kRamPa + sizeof(ram)) return ~0ULL;
        uint64_t pte;
        std::memcpy(&pte, ram + (table - kRamPa) + ((va >> (39 - 9 * level)) & 511) * 8, 8);
        if (level < 3) {
            if ((pte & 3) != 3) return ~0ULL;
            table = pte & job::kPteAddr;
            continue;
        }
        if ((pte & 3) != 1 || !(pte & (1u << 6)) || (write && !(pte & (2u << 6)))) return ~0ULL;
        return (pte & job::kPteAddr) | (va & 0xfff);
    }
    return ~0ULL;
}

bool maps() {
    Tables t;
    vm::Space<Tables> s;
    if (!s.init(t)) return false;
    const uint64_t a = s.reserve(3), b = s.reserve(600); // b crosses a 2 MiB L3 table boundary
    if (a != vm::kVmBase || b != vm::kVmBase + 3 * 4096) return false;
    for (uint32_t i = 0; i < 3; ++i) s.map(a + i * 4096ULL, 0x8000'0000ULL + i * 0x10000, i != 1);
    for (uint32_t i = 0; i < 600; ++i) s.map(b + i * 4096ULL, 0x9000'0000ULL + i * 4096ULL, true);
    const uint64_t tt = s.transtab();
    return walk(tt, a + 0x10, true) == 0x8000'0010ULL && walk(tt, a + 4096 + 4, false) == 0x8001'0004ULL &&
           walk(tt, a + 4096, true) == ~0ULL /* read-only page */ && walk(tt, b + 599 * 4096ULL + 8, true) ==
           0x9000'0000ULL + 599 * 4096ULL + 8 && walk(tt, b + 600 * 4096ULL, false) == ~0ULL && t.used == 5 &&
           t.syncs > 0;
}

bool unmaps() {
    Tables t;
    vm::Space<Tables> s;
    s.init(t);
    const uint64_t a = s.reserve(2);
    s.map(a, 0x8000'0000ULL, true);
    s.map(a + 4096, 0x8000'1000ULL, true);
    s.unmap(a);
    return walk(s.transtab(), a, false) == ~0ULL && walk(s.transtab(), a + 4096, false) == 0x8000'1000ULL &&
           s.entry(a) == 0;
}

bool free_list() {
    Tables t;
    vm::Space<Tables> s;
    s.init(t);
    const uint64_t a = s.reserve(4), b = s.reserve(4), c = s.reserve(4);
    if (!s.unreserve(b, 4) || s.reserve(5) != c + 4 * 4096ULL) return false; // the hole is too small
    if (s.reserve(4) != b) return false;                                    // first fit reuses the hole
    s.unreserve(a, 4);
    s.unreserve(b, 4); // merges with a
    if (s.reserve(8) != a) return false;
    return s.reserve(vm::kVmPages) == 0 && s.reserve(0) == 0;
}

bool bounds() {
    Tables t;
    t.limit = 3; // roots only, no L3 table available
    vm::Space<Tables> s;
    return s.init(t) && !s.map(vm::kVmBase, 0x8000'0000ULL, true) && !s.map(vm::kVmBase - 4096, 0, true) &&
           !s.map(vm::kVmBase + vm::kVmSize, 0, true) && vm::Space<Tables>::contains(vm::kVmBase, vm::kVmSize) &&
           !vm::Space<Tables>::contains(vm::kVmBase + 4096, vm::kVmSize);
}
} // namespace

int main(int argc, char **argv) {
    if (argc == 1) return std::puts("maps unmaps free_list bounds") < 0;
    if (!std::strcmp(argv[1], "maps")) return !maps();
    if (!std::strcmp(argv[1], "unmaps")) return !unmaps();
    if (!std::strcmp(argv[1], "free_list")) return !free_list();
    if (!std::strcmp(argv[1], "bounds")) return !bounds();
    return 2;
}
