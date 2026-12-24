// Host model of the RK3568 CRU, PMU and Mali-G52 registers for rock3a/gpu_mali_rk3568.hpp.
#include "rock3a/gpu_mali_rk3568.hpp"

#include <cstdio>
#include <cstring>
#include <initializer_list>

using namespace ravyn::rk3568_mali;
using ravyn::rk3568_vo::PdResult;

namespace {
enum class Fault { None, Pvtpll, StuckGate, PowerStuck, NotG52, SoftReset, Reset, Shader, NpllNoLock };

struct Hiword {
    mutable uint32_t v[0x1000 / 4]{};
    uint32_t rd32(uint32_t off) const { return v[off / 4]; }
    void wr32(uint32_t off, uint32_t val) const {
        const uint32_t mask = val >> 16;
        v[off / 4] = (v[off / 4] & ~mask) | (val & mask);
    }
};

struct Cru : Hiword {
    Fault fault = Fault::None;
    void wr32(uint32_t off, uint32_t val) const {
        if (fault == Fault::StuckGate && off == kCruClkgateCon2) return;
        Hiword::wr32(off, val);
        // NPLL locks once powered up (CON1 bit 13 clear), unless the fault says it does not
        if (off == kCruNpllCon + 4u) {
            const bool up = !(v[off / 4] & kPllPowerDown) && fault != Fault::NpllNoLock;
            v[off / 4] = up ? v[off / 4] | (1u << 10) : v[off / 4] & ~(1u << 10);
        }
    }
};

/* PWR_GATE_SFTCON drives PWR_DMN_ST, BUS_IDLE_SFTCON0 drives ACK and IDLE_ST. */
struct Pmu : Hiword {
    Fault fault = Fault::None;
    void wr32(uint32_t off, uint32_t val) const {
        Hiword::wr32(off, val);
        if (off == 0xa0 && fault != Fault::PowerStuck) v[0x98 / 4] = v[0xa0 / 4];
        if (off == 0x50) v[0x60 / 4] = v[0x68 / 4] = v[0x50 / 4];
    }
};

struct Gpu {
    Fault fault = Fault::None;
    mutable uint32_t v[0x4000 / 4]{};
    mutable unsigned accesses = 0;
    uint32_t rd32(uint32_t off) const {
        ++accesses;
        return v[off / 4];
    }
    void wr32(uint32_t off, uint32_t val) const {
        ++accesses;
        if (off == kIntClear) {
            v[kIntRawstat / 4] &= ~val;
        } else if (off == kGpuCmd) {
            const bool works = fault != Fault::Reset && (val == kCmdHardReset || fault != Fault::SoftReset);
            if (works) v[kIntRawstat / 4] |= kIrqResetCompleted;
        } else if (off == kL2Pwron || off == kTilerPwron || (off == kShaderPwron && fault != Fault::Shader)) {
            v[(off - 0x40) / 4] = val; // *_READY is 0x40 below *_PWRON
        } else {
            v[off / 4] = val;
        }
    }
};

struct Clock {
    uint64_t t = 0;
    uint64_t now_us() const { return t; }
    void delay_us(uint32_t us) { t += us; }
};

struct Board {
    Cru cru;
    Pmu pmu;
    Gpu gpu;
    Clock clock;
    explicit Board(Fault f) {
        cru.fault = pmu.fault = gpu.fault = f;
        cru.v[kCruClkgateCon2 / 4] = kGpuGates; // reset state: gated, held in reset, domain off
        cru.v[kCruSoftrstCon2 / 4] = kGpuResets;
        cru.v[kCruClkselCon6 / 4] = f == Fault::Pvtpll ? kGpuPreMuxPvtpll : 0x0000'0040u;
        pmu.v[0xa0 / 4] = pmu.v[0x98 / 4] = kPdGpuPwr;
        pmu.v[0x50 / 4] = pmu.v[0x60 / 4] = pmu.v[0x68 / 4] = kPdGpuIdle;
        gpu.v[kGpuId / 4] = f == Fault::NotG52 ? 0x7211'0000u : 0x7402'0000u;
        gpu.v[kShaderPresent / 4] = gpu.v[kTilerPresent / 4] = gpu.v[kL2Present / 4] = 1u;
        gpu.v[kJmConfig / 4] = 0x3u;
    }
    Probe run() { return bring_up(cru, pmu, gpu, clock); }
};

bool ready() {
    Board b(Fault::None);
    const Probe p = b.run();
    return p.stage == Stage::kOk && p.pd == PdResult::kPoweredOn && !p.hard_reset && p.gpu_id == 0x7402'0000u &&
           !(b.cru.v[kCruClkgateCon2 / 4] & kGpuGates) && !(b.cru.v[kCruSoftrstCon2 / 4] & kGpuResets) &&
           b.gpu.v[kJmConfig / 4] == (0x3u | kJmIdvsGroupSize) && b.gpu.v[kL2Ready / 4] == 1u &&
           b.gpu.v[kShaderReady / 4] == 1u && b.gpu.v[kTilerReady / 4] == 1u && b.gpu.v[kIntMask / 4] == 0u &&
           !(b.gpu.v[kIntRawstat / 4] & kIrqResetCompleted) && Board(Fault::None).run().stage == Stage::kOk;
}

// No GPU register may be touched before its clock, reset and power domain are confirmed.
bool refused_before_gpu() {
    for (Fault f : {Fault::Pvtpll, Fault::StuckGate, Fault::PowerStuck}) {
        Board b(f);
        const Probe p = b.run();
        const Stage want = f == Fault::Pvtpll      ? Stage::kPvtpllClock
                           : f == Fault::StuckGate ? Stage::kClockGated
                                                   : Stage::kDomainOff;
        if (p.stage != want || b.gpu.accesses != 0) return false;
    }
    Board b(Fault::Pvtpll);
    b.run();
    return (b.cru.v[kCruClkgateCon2 / 4] & kGpuGates) == kGpuGates; // PVTPLL: CRU left untouched
}

bool not_g52() {
    Board b(Fault::NotG52);
    const Probe p = b.run();
    return p.stage == Stage::kNoGpu && b.gpu.accesses == 1 && b.gpu.v[kGpuCmd / 4] == 0;
}

bool resets() {
    Board soft(Fault::SoftReset);
    const Probe p = soft.run();
    Board none(Fault::Reset);
    const Probe q = none.run();
    return p.stage == Stage::kOk && p.hard_reset && q.stage == Stage::kResetTimeout && q.hard_reset &&
           none.gpu.v[kL2Ready / 4] == 0u && none.clock.t <= 2u * kResetTimeoutUs + 200u;
}

bool power_timeout() {
    Board b(Fault::Shader);
    const Probe p = b.run();
    return p.stage == Stage::kShaderTimeout && b.gpu.v[kL2Ready / 4] == 1u && b.gpu.v[kTilerReady / 4] == 0u &&
           b.clock.t >= kPowerTimeoutUs;
}

bool already_on() {
    Board b(Fault::None);
    b.pmu.v[0xa0 / 4] = b.pmu.v[0x98 / 4] = 0;
    b.pmu.v[0x50 / 4] = b.pmu.v[0x60 / 4] = b.pmu.v[0x68 / 4] = 0;
    const Probe p = b.run();
    return p.stage == Stage::kOk && p.pd == PdResult::kAlreadyOn;
}

constexpr uint32_t kGpll1188Con0 = (1u << 12) | 99u; // 24 MHz * 99 / 2 / 1 / 1 = 1188 MHz
constexpr uint32_t kGpll1188Con1 = (1u << 12) | (1u << 10) | (1u << 6) | 2u;

Board firmware_clock() { // as found on the board: CPLL / 2, clocks running
    Board b(Fault::None);
    b.cru.v[kCruClkselCon6 / 4] = 0x4191u;
    b.cru.v[kCruModeCon0 / 4] = 1u << 6;
    b.cru.v[kCruGpllCon / 4] = kGpll1188Con0;
    b.cru.v[kCruGpllCon / 4 + 1] = kGpll1188Con1;
    b.cru.v[kCruClkgateCon2 / 4] = 0u;
    return b;
}

bool raises_clock() {
    Board b = firmware_clock();
    if (gpll_half_hz(b.cru) != 594'000'000u || raise_clock(b.cru, 900'000u) != ClockRaise::kRaised) return false;
    // Only mux and divider change; the clock stays gated until bring_up.
    if (b.cru.v[kCruClkselCon6 / 4] != 0x4151u || (b.cru.v[kCruClkgateCon2 / 4] & kGpuGates) != kGpuGates) return false;
    return b.run().stage == Stage::kOk && !(b.cru.v[kCruClkgateCon2 / 4] & kGpuGates) &&
           raise_clock(b.cru, 900'000u) == ClockRaise::kAlready;
}

// Every refusal leaves mux, divider and gates as the firmware set them.
bool keeps_clock() {
    auto refused = [](Board &b, uint32_t uv, ClockRaise want) {
        const uint32_t sel = b.cru.v[kCruClkselCon6 / 4];
        return raise_clock(b.cru, uv) == want && b.cru.v[kCruClkselCon6 / 4] == sel &&
               b.cru.v[kCruClkgateCon2 / 4] == 0u;
    };
    Board low = firmware_clock(), unknown = firmware_clock(), unlocked = firmware_clock(), slow = firmware_clock(),
          down = firmware_clock(), fractional = firmware_clock(), fast = firmware_clock(), pvtpll = firmware_clock();
    unlocked.cru.v[kCruGpllCon / 4 + 1] &= ~(1u << 10);
    slow.cru.v[kCruModeCon0 / 4] = 0u;
    down.cru.v[kCruGpllCon / 4 + 1] |= kPllPowerDown;
    fractional.cru.v[kCruGpllCon / 4 + 1] &= ~(1u << 12);
    fast.cru.v[kCruGpllCon / 4] = (1u << 12) | 101u; // 1212 MHz
    pvtpll.cru.v[kCruClkselCon6 / 4] |= kGpuPreMuxPvtpll;
    return refused(low, 887'500u, ClockRaise::kLowVoltage) && refused(unknown, 0u, ClockRaise::kLowVoltage) &&
           refused(unlocked, 900'000u, ClockRaise::kGpllUnusable) &&
           refused(slow, 900'000u, ClockRaise::kGpllUnusable) && refused(down, 900'000u, ClockRaise::kGpllUnusable) &&
           refused(fractional, 900'000u, ClockRaise::kGpllUnusable) &&
           refused(fast, 900'000u, ClockRaise::kTooFast) && refused(pvtpll, 900'000u, ClockRaise::kPvtpll);
}

// 800 MHz: NPLL (slow mode, as firmware leaves it) to 1600 MHz in normal mode, clk_gpu_src = NPLL / 2, clock gated.
Board firmware_npll() {
    Board b = firmware_clock();
    b.cru.v[kCruNpllCon / 4] = (1u << 12) | 50u; // 1200 MHz, locked, slow mode (MODE_CON0[11:10] = 0)
    b.cru.v[kCruNpllCon / 4 + 1] = (1u << 12) | (1u << 10) | (1u << 6) | 1u;
    return b;
}
bool raises_clock_fast() {
    Board b = firmware_npll();
    if (raise_clock_fast(b.cru, b.clock, 1'000'000u) != ClockRaise::kFast) return false;
    const ravyn::rk3568_vo::PllParams p = ravyn::rk3568_vo::pll_decode(b.cru.v[kCruNpllCon / 4], b.cru.v[kCruNpllCon / 4 + 1]);
    if (ravyn::rk3568_vo::pll_out_hz(p) != 1'600'000'000u || ((b.cru.v[kCruModeCon0 / 4] >> kNpllModeShift) & 3u) != 1u ||
        ((b.cru.v[kCruModeCon0 / 4] >> 6) & 3u) != 1u) // GPLL's mode untouched
        return false;
    if ((b.cru.v[kCruClkselCon6 / 4] & kGpuSrcMask) != kGpuSrcNpllHalf ||
        (b.cru.v[kCruClkgateCon2 / 4] & kGpuGates) != kGpuGates)
        return false;
    return b.run().stage == Stage::kOk && raise_clock_fast(b.cru, b.clock, 1'000'000u) == ClockRaise::kFastAlready;
}
// A GPU running from NPLL / 2 is switched to GPLL / 2 and left running (fall_back_to_gpll).
bool falls_back_to_gpll() {
    Board b = firmware_npll();
    if (raise_clock_fast(b.cru, b.clock, 1'000'000u) != ClockRaise::kFast || b.run().stage != Stage::kOk) return false;
    return fall_back_to_gpll(b.cru) && (b.cru.v[kCruClkselCon6 / 4] & kGpuSrcMask) == kGpuSrcGpllHalf &&
           !(b.cru.v[kCruClkgateCon2 / 4] & kGpuGates) && kGpuFastMinHz < kGpuFastHz && kGpuFastMinHz > 2 * 300'000'000u;
}

// Refusals: NPLL in use, too little voltage, PVTPLL, and an NPLL that does not lock (left in slow mode).
bool keeps_clock_fast() {
    Board used = firmware_npll(), low = firmware_npll(), pvt = firmware_npll(), nolock = firmware_npll();
    used.cru.v[kCruModeCon0 / 4] |= 1u << kNpllModeShift;
    pvt.cru.v[kCruClkselCon6 / 4] |= kGpuPreMuxPvtpll;
    nolock.cru.fault = Fault::NpllNoLock;
    const uint32_t sel = 0x4191u;
    const bool ok = raise_clock_fast(used.cru, used.clock, 1'000'000u) == ClockRaise::kNpllInUse &&
                    raise_clock_fast(low.cru, low.clock, 900'000u) == ClockRaise::kLowVoltage &&
                    raise_clock_fast(pvt.cru, pvt.clock, 1'000'000u) == ClockRaise::kPvtpll &&
                    raise_clock_fast(nolock.cru, nolock.clock, 1'000'000u) == ClockRaise::kNpllNoLock;
    return ok && used.cru.v[kCruClkselCon6 / 4] == sel && low.cru.v[kCruClkselCon6 / 4] == sel &&
           nolock.cru.v[kCruClkselCon6 / 4] == sel && ((nolock.cru.v[kCruModeCon0 / 4] >> kNpllModeShift) & 3u) == 0u &&
           low.cru.v[kCruNpllCon / 4] == ((1u << 12) | 50u); // not reprogrammed
}

struct CountingGpu { // counts at 594 MHz while started; the low word wraps during the measurement
    const Clock &clock;
    mutable bool running = false;
    void wr32(uint32_t off, uint32_t val) const {
        if (off == kGpuCmd) running = val == kCmdCycleCountStart;
    }
    uint32_t rd32(uint32_t off) const {
        return off == kCycleCountLo && running ? static_cast<uint32_t>(0xffff'0000u + clock.t * 594u) : 0u;
    }
};

bool measures_clock() {
    Clock clock;
    CountingGpu gpu{clock};
    Board stopped(Fault::None);
    return measure_hz(gpu, clock) == 594'000'000u && !gpu.running && measure_hz(stopped.gpu, stopped.clock) == 0u;
}
} // namespace

int main(int argc, char **argv) {
    if (argc == 1) return std::puts("ready refused_before_gpu not_g52 resets power_timeout already_on raises_clock "
                                    "keeps_clock measures_clock raises_clock_fast keeps_clock_fast falls_back_to_gpll") < 0;
    if (!std::strcmp(argv[1], "ready")) return !ready();
    if (!std::strcmp(argv[1], "refused_before_gpu")) return !refused_before_gpu();
    if (!std::strcmp(argv[1], "not_g52")) return !not_g52();
    if (!std::strcmp(argv[1], "resets")) return !resets();
    if (!std::strcmp(argv[1], "power_timeout")) return !power_timeout();
    if (!std::strcmp(argv[1], "already_on")) return !already_on();
    if (!std::strcmp(argv[1], "raises_clock")) return !raises_clock();
    if (!std::strcmp(argv[1], "keeps_clock")) return !keeps_clock();
    if (!std::strcmp(argv[1], "raises_clock_fast")) return !raises_clock_fast();
    if (!std::strcmp(argv[1], "keeps_clock_fast")) return !keeps_clock_fast();
    if (!std::strcmp(argv[1], "falls_back_to_gpll")) return !falls_back_to_gpll();
    if (!std::strcmp(argv[1], "measures_clock")) return !measures_clock();
    return 2;
}
