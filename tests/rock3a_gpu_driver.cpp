// Host model of the RK3568 CRU, PMU and Mali-G52 registers for rock3a/gpu_mali_rk3568.hpp.
#include "rock3a/gpu_mali_rk3568.hpp"

#include <cstdio>
#include <cstring>
#include <initializer_list>

using namespace ravyn::rk3568_mali;
using ravyn::rk3568_vo::PdResult;

namespace {
enum class Fault { None, Pvtpll, StuckGate, PowerStuck, NotG52, SoftReset, Reset, Shader };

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
} // namespace

int main(int argc, char **argv) {
    if (argc == 1) return std::puts("ready refused_before_gpu not_g52 resets power_timeout already_on") < 0;
    if (!std::strcmp(argv[1], "ready")) return !ready();
    if (!std::strcmp(argv[1], "refused_before_gpu")) return !refused_before_gpu();
    if (!std::strcmp(argv[1], "not_g52")) return !not_g52();
    if (!std::strcmp(argv[1], "resets")) return !resets();
    if (!std::strcmp(argv[1], "power_timeout")) return !power_timeout();
    if (!std::strcmp(argv[1], "already_on")) return !already_on();
    return 2;
}
