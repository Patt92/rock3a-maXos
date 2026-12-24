// Host model for rock3a/cpufreq_rk3568.hpp (the raise sequence) and malum-xlate/rock3a_scmi.h (the messages EL2
// writes into the firmware's SCMI channel).
#include "rock3a/cpufreq_rk3568.hpp"
#include "../malum-xlate/rock3a_scmi.h"

#include <cstdio>
#include <cstring>

using namespace ravyn::rk3568_cpu;

namespace {
static_assert(kHvcCpuRate == ROCK3A_HVC_CPU_RATE);

// Records every call in order: 'v' set_vdd, 'r' rate set, 'q' rate query.
struct Ops {
    uint32_t vdd_uv = 850000u;
    uint64_t hz = 816000000u;
    int64_t query_status = 0, set_status = 0, back_status = 0;
    uint32_t vdd_cap = 2000000u; // the most the regulator reaches
    uint64_t sets_to = 0;        // a rate the firmware sets instead of the one asked
    bool back_moves = false;     // the 816 MHz set reports an error but the rate does change
    char log[32]{};
    unsigned n = 0;
    uint32_t vdd() const { return vdd_uv; }
    uint32_t set_vdd(uint32_t uv) {
        log[n++] = 'v';
        vdd_uv = uv < vdd_cap ? uv : vdd_cap;
        return vdd_uv;
    }
    RateReply rate(uint64_t want) {
        log[n++] = want ? 'r' : 'q';
        if (!want) return {query_status, query_status ? 0u : hz};
        const int64_t st = want == kBoot.hz ? back_status : set_status;
        if (st == 0 || (want == kBoot.hz && back_moves)) hz = sets_to && want != kBoot.hz ? sets_to : want;
        return {st, hz};
    }
};

constexpr Opp kTarget = target_for(1416u);

bool raises() {
    Ops o;
    uint64_t hz = 0;
    uint32_t uv = 0;
    Ops odd; // 1333 MHz asked, the firmware answers with a rate of its own that 1025 mV still covers
    odd.sets_to = 1400000000u;
    uint64_t hz2 = 0;
    uint32_t uv2 = 0;
    return raise(o, kTarget, hz, uv) == Raise::kRaised && hz == 1416000000u && uv == 1025000u &&
           !std::strcmp(o.log, "qvr") && // voltage before the clock
           raise(odd, target_for(1333u), hz2, uv2) == Raise::kRaised && hz2 == 1400000000u && uv2 == 1025000u;
}
bool already() {
    Ops o;
    o.hz = kTarget.hz;
    uint64_t hz = 0;
    uint32_t uv = 0;
    return raise(o, kTarget, hz, uv) == Raise::kAlready && !std::strcmp(o.log, "q");
}
bool no_scmi() { // an EL2 without ROCK3A_HVC_CPU_RATE answers -1: nothing is touched
    Ops o;
    o.query_status = -1;
    uint64_t hz = 0;
    uint32_t uv = 0;
    return raise(o, kTarget, hz, uv) == Raise::kNoScmi && !std::strcmp(o.log, "q") && o.vdd_uv == 850000u;
}
bool vdd_fails() {
    Ops o;
    o.vdd_cap = 900000u;
    Ops unknown;
    unknown.vdd_uv = 0;
    uint64_t hz = 0;
    uint32_t uv = 0, uv2 = 0;
    return raise(o, kTarget, hz, uv) == Raise::kVddFailed && !std::strcmp(o.log, "qvv") && uv == 850000u &&
           o.hz == 816000000u && raise(unknown, kTarget, hz, uv2) == Raise::kVddUnknown &&
           !std::strcmp(unknown.log, "q");
}
bool refused_goes_back() { // clock back first, then the voltage
    Ops o;
    o.set_status = -3;
    Ops other; // a rate 1025 mV does not cover
    other.sets_to = 1608000000u;
    uint64_t hz = 0, hz2 = 0;
    uint32_t uv = 0, uv2 = 0;
    return raise(o, kTarget, hz, uv) == Raise::kScmiFailed && !std::strcmp(o.log, "qvrrv") && hz == 816000000u &&
           uv == 850000u && raise(other, kTarget, hz2, uv2) == Raise::kWrongRate &&
           !std::strcmp(other.log, "qvrrv") && hz2 == 816000000u && uv2 == 850000u;
}
bool back_confirmed_by_rate() { // as on the board: 1333 refused, the 816 set answered with an error, rate 816
    Ops o;
    o.set_status = -2;
    o.back_status = -2;
    o.back_moves = true;
    uint64_t hz = 0;
    uint32_t uv = 0;
    return raise(o, target_for(1333u), hz, uv) == Raise::kScmiFailed && hz == 816000000u && uv == 850000u &&
           !std::strcmp(o.log, "qvrrv");
}
bool keeps_voltage_if_not_back() { // the clock may still be high: the voltage stays up
    Ops o;
    o.sets_to = 1608000000u;
    o.back_status = -1;
    uint64_t hz = 0;
    uint32_t uv = 0;
    return raise(o, kTarget, hz, uv) == Raise::kWrongRate && !std::strcmp(o.log, "qvrr") && uv == 1025000u &&
           o.vdd_uv == 1025000u;
}
bool levels() { // the user's ladder: 1992 / 1608 / 1416 / 1104 MHz, down at 75 / 83 / 89 C, up at 65 / 75 / 83 C
    const bool down = next_level(0, 74999, 0) == 0 && next_level(0, 75000, 0) == 1 && next_level(1, 83000, 0) == 2 &&
                      next_level(2, 88999, 0) == 2 && next_level(2, 89000, 0) == 3 && next_level(3, 99000, 0) == 3;
    const bool up = next_level(3, 83001, 0) == 3 && next_level(3, 83000, 0) == 2 && next_level(2, 75000, 0) == 1 &&
                    next_level(1, 65001, 0) == 1 && next_level(1, 65000, 0) == 0;
    const bool capped = next_level(2, 40000, 2) == 2 && next_level(3, 40000, 2) == 2 && top_level(1608u) == 1u;
    bool volts = true;
    for (unsigned i = 0; i < kLevelCount; ++i) // every level at its DT voltage, faster levels hotter-limited
        volts = volts && target_for(unsigned(kLevels[i].opp.hz / 1000000u)).uv == kLevels[i].opp.uv &&
                (i == 0 || kLevels[i - 1].slower_at < kLevels[i].slower_at) && kLevels[i].slower_at > 0;
    return down && up && capped && volts && kLevels[0].opp.hz == 1992000000u && kLevels[3].opp.hz == 1104000000u;
}
bool level_up() { // voltage first, then the clock; a refused rate keeps the voltage up
    Ops o;
    o.hz = 1416000000u;
    o.vdd_uv = 1025000u;
    uint64_t hz = 0;
    uint32_t uv = 0;
    Ops no;
    no.hz = 1416000000u;
    no.vdd_uv = 1025000u;
    no.set_status = -3;
    uint64_t hz2 = 0;
    uint32_t uv2 = 0;
    return change_level(o, 2, 1, hz, uv) == 1 && !std::strcmp(o.log, "vr") && hz == 1608000000u && uv == 1100000u &&
           change_level(no, 2, 1, hz2, uv2) == 2 && hz2 == 1416000000u && uv2 == 1100000u;
}
bool level_down() { // the clock first, then the voltage; a refused 1104 MHz falls to the boot rate
    Ops o;
    o.hz = 1416000000u;
    o.vdd_uv = 1025000u;
    uint64_t hz = 0;
    uint32_t uv = 0;
    Ops no;
    no.hz = 1416000000u;
    no.vdd_uv = 1025000u;
    no.set_status = -3;
    uint64_t hz2 = 0;
    uint32_t uv2 = 0;
    return change_level(o, 2, 3, hz, uv) == 3 && !std::strcmp(o.log, "rv") && hz == 1104000000u && uv == 900000u &&
           change_level(no, 2, 3, hz2, uv2) == 3 && !std::strcmp(no.log, "rrv") && hz2 == 816000000u &&
           uv2 == 900000u;
}

bool scmi_messages() {
    alignas(8) uint8_t shm[ROCK3A_SCMI_SHMEM_SIZE];
    std::memset(shm, 0xee, sizeof(shm));
    *reinterpret_cast<uint32_t *>(shm + SCMI_SHM_STATUS) = SCMI_SHM_FREE;
    uint32_t p[4];
    scmi_rate_set_payload(1416000000ULL, p);
    const uint32_t h = scmi_header(SCMI_PROTOCOL_CLOCK, SCMI_CLOCK_RATE_SET, 7u);
    if (h != (0x5u | (0x14u << 10) | (7u << 18)) || !scmi_free(shm)) return false;
    scmi_put(shm, h, p, 4u);
    auto w = [&](unsigned off) { return *reinterpret_cast<uint32_t *>(shm + off); };
    return !scmi_free(shm) && w(SCMI_SHM_FLAGS) == 0u && w(SCMI_SHM_LENGTH) == 20u && w(SCMI_SHM_HEADER) == h &&
           w(SCMI_SHM_PAYLOAD) == 0u && w(SCMI_SHM_PAYLOAD + 4) == SCMI_ARMCLK_ID &&
           w(SCMI_SHM_PAYLOAD + 8) == 1416000000u && w(SCMI_SHM_PAYLOAD + 12) == 0u &&
           w(SCMI_SHM_PAYLOAD + 16) == 0xeeeeeeeeu && rock3a_cpu_rate_allowed(kTarget.hz) &&
           rock3a_cpu_rate_allowed(kBoot.hz) && !rock3a_cpu_rate_allowed(2016000000ULL) &&
           rock3a_cpu_rate_allowed(1333000000ULL) && !rock3a_cpu_rate_allowed(1333500000ULL) &&
           !rock3a_cpu_rate_allowed(600000000ULL) && SCMI_SHM_PAYLOAD + 16u <= ROCK3A_SCMI_SHMEM_SIZE;
}
} // namespace

int main(int argc, char **argv) {
    if (argc == 1)
        return std::puts("raises already no_scmi vdd_fails refused_goes_back back_confirmed_by_rate keeps_voltage_if_not_back levels level_up level_down "
                         "scmi_messages") < 0;
    if (!std::strcmp(argv[1], "raises")) return !raises();
    if (!std::strcmp(argv[1], "already")) return !already();
    if (!std::strcmp(argv[1], "no_scmi")) return !no_scmi();
    if (!std::strcmp(argv[1], "vdd_fails")) return !vdd_fails();
    if (!std::strcmp(argv[1], "refused_goes_back")) return !refused_goes_back();
    if (!std::strcmp(argv[1], "back_confirmed_by_rate")) return !back_confirmed_by_rate();
    if (!std::strcmp(argv[1], "keeps_voltage_if_not_back")) return !keeps_voltage_if_not_back();
    if (!std::strcmp(argv[1], "levels")) return !levels();
    if (!std::strcmp(argv[1], "level_up")) return !level_up();
    if (!std::strcmp(argv[1], "level_down")) return !level_down();
    if (!std::strcmp(argv[1], "scmi_messages")) return !scmi_messages();
    return 2;
}
