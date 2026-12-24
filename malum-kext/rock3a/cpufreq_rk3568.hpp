/* ROCK 3A CPU clock. Firmware leaves ARMCLK at 816 MHz (814 MHz measured with a dependent-add loop, 2026-12-24)
 * and macOS has no cpufreq driver for this SoC, so every core runs at the boot rate. raise() moves to one
 * operating point of the board DTB's cpu0_opp_table: vdd_cpu first (rk809::set_vdd_cpu, TCS4525), then ARMCLK
 * through the firmware's SCMI clock protocol, which EL2 calls for the kext (malum-xlate/rock3a_scmi.h); TF-A
 * switches the PLL and the core dividers, as for Linux's cpufreq. On failure the rate goes back to the boot point
 * first and the voltage only after that rate is confirmed: a high voltage at a low clock is safe, the reverse is
 * not. */
#pragma once

#include <stdint.h>

namespace ravyn::rk3568_cpu {

struct Opp {
    uint64_t hz;
    uint32_t uv;
};
inline constexpr Opp kBoot = {816000000ULL, 850000u}; // opp-816000000: 850 mV
inline constexpr uint64_t kHvcCpuRate = 0x7777000AULL;  // ROCK3A_HVC_CPU_RATE
/* The board DTB's cpu0_opp_table from 816 MHz up. A rate between two points gets the higher point's voltage. */
inline constexpr Opp kOpps[] = {{816000000ULL, 850000u},   {1104000000ULL, 900000u},  {1416000000ULL, 1025000u},
                                {1608000000ULL, 1100000u}, {1800000000ULL, 1150000u}, {1992000000ULL, 1150000u}};
/* rock3a_cpu_mhz: whole MHz from 816 (nothing changes) to 1992; 0 when out of range. */
constexpr Opp target_for(uint32_t mhz) noexcept {
    const uint64_t hz = uint64_t{mhz} * 1000000ULL;
    for (const Opp &o : kOpps)
        if (hz <= o.hz) return hz >= kBoot.hz ? Opp{hz, o.uv} : Opp{0u, 0u};
    return {0u, 0u};
}
/* The highest DT point a voltage covers: the most the firmware may answer for a target set at that voltage. */
constexpr uint64_t max_hz_at(uint32_t uv) noexcept {
    uint64_t hz = 0;
    for (const Opp &o : kOpps)
        if (o.uv <= uv) hz = o.hz;
    return hz;
}
static_assert(max_hz_at(1025000u) == 1416000000ULL && max_hz_at(1150000u) == 1992000000ULL &&
              max_hz_at(800000u) == 0u);
static_assert(target_for(1333u).uv == 1025000u && target_for(1416u).uv == 1025000u &&
              target_for(1417u).uv == 1100000u && target_for(816u).uv == 850000u && target_for(2000u).hz == 0u &&
              target_for(600u).hz == 0u);

/* Thermal levels (the user's choice, 2026-12-24), fastest first, each at its DT voltage. The monitor thread
 * (tsadc_rk3568.cpp, every 2 s) moves at most one level per reading: to the next slower one at `slower_at` and
 * up to this one from the next slower when the CPU sensor reads `faster_at` or less. The DT's passive trips are
 * 70/75 C and critical 95 C; without a heatsink this board idles near 80 C, so the top levels need cooling.
 * Boot starts at kStartLevel; rock3a_cpu_mhz caps the levels (default: all). */
struct Level {
    Opp opp;
    int32_t slower_at; // mC: step down from this level
    int32_t faster_at; // mC: step up to this level from the next slower one
};
inline constexpr Level kLevels[] = {{{1992000000ULL, 1150000u}, 75000, 65000},
                                    {{1608000000ULL, 1100000u}, 83000, 75000},
                                    {{1416000000ULL, 1025000u}, 89000, 83000},
                                    {{1104000000ULL, 900000u}, 0x7fffffff, 0x7fffffff}};
inline constexpr unsigned kLevelCount = sizeof(kLevels) / sizeof(kLevels[0]);
inline constexpr unsigned kStartLevel = 2u; // 1416 MHz: 1608 and up only once the board reads 75 C or less
inline constexpr uint32_t kDefaultCapMhz = 1992u;
static_assert(kLevels[kStartLevel].opp.hz == 1416000000ULL);

/* The level after one reading; `top` is the fastest level the cap allows. */
constexpr unsigned next_level(unsigned level, int32_t cpu_mc, unsigned top) noexcept {
    if (level + 1u < kLevelCount && cpu_mc >= kLevels[level].slower_at) return level + 1u;
    if (level > top && cpu_mc <= kLevels[level - 1u].faster_at) return level - 1u;
    return level;
}
/* The fastest level at or below `cap_mhz`, kLevelCount when none is above the boot rate. */
constexpr unsigned top_level(uint32_t cap_mhz) noexcept {
    for (unsigned i = 0; i < kLevelCount; ++i)
        if (kLevels[i].opp.hz <= uint64_t{cap_mhz} * 1000000ULL) return i;
    return kLevelCount;
}
static_assert(top_level(1992u) == 0u && top_level(1500u) == 2u && top_level(1000u) == kLevelCount);

enum class Raise : uint8_t { kRaised, kAlready, kNoScmi, kVddUnknown, kVddFailed, kScmiFailed, kWrongRate };
constexpr const char *describe(Raise r) noexcept {
    switch (r) {
    case Raise::kRaised: return "raised";
    case Raise::kAlready: return "already at the target";
    case Raise::kNoScmi: return "unchanged, EL2 or the firmware gave no ARMCLK rate";
    case Raise::kVddUnknown: return "unchanged, vdd_cpu not readable";
    case Raise::kVddFailed: return "unchanged, vdd_cpu did not reach the target";
    case Raise::kScmiFailed: return "back to the boot point, the firmware refused the rate";
    case Raise::kWrongRate: return "back to the boot point, the firmware set a rate the voltage does not cover";
    }
    return "unknown";
}

struct RateReply {
    int64_t status; // SCMI status of the call, 0 = success
    uint64_t hz;    // ARMCLK read back after it
};

/* Ops: uint32_t vdd(); uint32_t set_vdd(uint32_t uv) (the voltage read back); RateReply rate(uint64_t hz)
 * (0: read only). hz/uv: the state afterwards. */
template <class Ops> Raise raise(Ops &ops, const Opp &target, uint64_t &hz, uint32_t &uv) noexcept {
    const RateReply now = ops.rate(0);
    uv = ops.vdd();
    hz = now.hz;
    if (now.status != 0 || !now.hz) return Raise::kNoScmi;
    if (now.hz == target.hz) return Raise::kAlready;
    if (!uv) return Raise::kVddUnknown;
    const uint32_t before = uv;
    if (uv < target.uv) uv = ops.set_vdd(target.uv);
    if (uv < target.uv) {
        if (uv != before) uv = ops.set_vdd(before);
        return Raise::kVddFailed;
    }
    const RateReply set = ops.rate(target.hz);
    hz = set.hz;
    // the firmware may make another rate (it answers with it): faster than before and covered by the voltage is fine
    if (set.status == 0 && set.hz > now.hz && set.hz <= max_hz_at(uv)) return Raise::kRaised;
    const RateReply back = ops.rate(kBoot.hz);
    hz = back.hz;
    // the read-back rate decides: the firmware answered the 816 MHz set with an error while its rate query
    // confirmed 816 MHz (board, 2026-12-24)
    if (back.hz && back.hz <= now.hz) uv = ops.set_vdd(before);
    return set.status != 0 ? Raise::kScmiFailed : Raise::kWrongRate;
}

/* Boot thread, before WindowServer and before the temperature monitor: raise to kStartLevel (or the cap from
 * rock3a_cpu_mhz when it is lower); true when ARMCLK is there. */
bool raise() noexcept;
/* Moves from level `from` to `to` (next_level): faster = voltage first, then the clock; slower = the clock first,
 * then the voltage, lowered only to what the read-back rate needs. A firmware that refuses a slower rate gets the
 * boot rate. Returns the level reached (`from` when the step did not happen); hz/uv the state afterwards. */
template <class Ops>
unsigned change_level(Ops &ops, unsigned from, unsigned to, uint64_t &hz, uint32_t &uv) noexcept {
    const Opp &want = kLevels[to].opp;
    if (to < from) {
        const uint32_t got = ops.set_vdd(want.uv);
        if (got < want.uv) {
            uv = got;
            return from;
        }
        uv = got;
        const RateReply r = ops.rate(want.hz);
        hz = r.hz;
        if (r.hz && r.hz > kLevels[from].opp.hz && r.hz <= max_hz_at(got)) return to;
        return from; // the voltage stays up: safe for whatever rate the firmware kept
    }
    RateReply r = ops.rate(want.hz);
    if (!r.hz || r.hz > want.hz) r = ops.rate(kBoot.hz);
    hz = r.hz;
    if (!r.hz || r.hz > want.hz) return from;
    uv = ops.set_vdd(want.uv); // covers the rate read back (it is at most want.hz)
    return to;
}

/* Monitor thread: one next_level step for the CPU sensor's reading; nothing unless raise() succeeded. */
void thermal(int32_t cpu_mc) noexcept;

} // namespace ravyn::rk3568_cpu
