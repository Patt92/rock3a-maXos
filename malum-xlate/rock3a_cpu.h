#pragma once
/* RK3568 uses Aff1 for the core index (rk3568-rock-3a.dtb /cpus/cpu@100 etc.).
 * The common stack layout supports exactly four cores. PSCI supplies a full affinity,
 * not a mask: never alias malformed targets to an existing CPU. */
#include "rock3a_layout.h"
#define ROCK3A_CORES 4
#define ROCK3A_AFF_SHIFT 8
#ifndef __ASSEMBLER__
#include <stdint.h>
static inline int rock3a_secondary_target(uint64_t mpidr) {
    return mpidr != 0 && mpidr < (ROCK3A_CORES << ROCK3A_AFF_SHIFT) &&
           !(mpidr & ((1u << ROCK3A_AFF_SHIFT) - 1u));
}

/* The pre-MMU kernel handoff is in XNU DRAM, not in MMIO, scanout, or the EL2 scratch area.
 * Bound the entire read/cache-maintenance interval before dereferencing its base. */
static inline int rock3a_handoff_range(uint64_t addr, uint64_t size) {
    return !(addr & 7u) && addr >= ROCK3A_PHYS_BASE && addr < ROCK3A_FB_PA && size &&
           size <= ROCK3A_FB_PA - addr;
}

/* ICC_CTLR_EL1[1] = EOImode, [0] = CBPR (Arm IHI 0069, Linux arm-gic-v3.h).
 * EOIR must deactivate as well as drop priority. Retain the existing separate BPRs. */
static inline uint64_t rock3a_icc_ctlr(uint64_t value) {
    return value & ~3ULL;
}
#endif
