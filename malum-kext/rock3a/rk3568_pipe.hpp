#pragma once
#include <stdint.h>

namespace ravyn::rk3568 {
// Linux pm-domains.c: rk3568_pmu and DOMAIN_RK3568("pipe", BIT(8), BIT(11), ...).
// Never reset this shared PCIe/USB/SATA domain: the startup disk may already be active.
inline constexpr uint64_t kPmu = 0xfdd90000ULL;
template <class Regs> bool pipe_active(const Regs &pmu) noexcept {
    constexpr uint32_t idle = 1u << 11;
    return !(pmu.rd32(0x98u) & (1u << 8)) && !(pmu.rd32(0x50u) & idle) && !(pmu.rd32(0x60u) & idle) &&
           !(pmu.rd32(0x68u) & idle);
}
} // namespace ravyn::rk3568
