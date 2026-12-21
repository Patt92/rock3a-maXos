#pragma once
/* Mali-G52 (Bifrost, GPU_ID 0x7402xxxx) bring-up on the RK3568, behind the boot-arg rock3a_mali=1.
 *
 * Sources: Linux 6.x drivers/gpu/drm/panfrost (panfrost_regs.h, panfrost_gpu.c soft reset, quirks and
 * power-on order, panfrost_features.h hw_features_g52, panfrost_issues.h hw_issues_g52 = 0),
 * drivers/pmdomain/rockchip/pm-domains.c DOMAIN_RK3568("gpu", BIT(0), BIT(1)), clk-rk3568.c PD_GPU
 * clocks and rk3568-cru.h SRST_GPU/SRST_A_GPU_NIU/SRST_P_GPU_NIU (resets 32..34).
 *
 * Clock policy: rk356x.dtsi gives the GPU "gpu" = SCMI clock 1 (owned by BL31) and "bus" = CRU CLK_GPU.
 * Bring-up never changes a rate, mux or the vdd_gpu rail; only the root-only client can lower the
 * clk_gpu_src divider on request (see gpu_mali_steps_rk3568.hpp). It only ungates CLK_GPU_SRC/CLK_GPU and
 * releases the GPU resets, and refuses to touch GPU registers when the clock source is the PVTPLL
 * (whose oscillator nothing here checks) or the power domain does not report on. Accessing the GPU's
 * MMIO with its domain or bus clock off stalls the interconnect, so every check comes before the
 * first GPU register read.
 */
#include "rk3568_vo_soc.hpp"

namespace ravyn::rk3568_mali {
using rk3568_vo::hiword;
using rk3568_vo::PdResult;
using rk3568_vo::poll;

inline constexpr uint64_t kGpuPa = 0xfde60000ULL, kGpuSize = 0x4000u;
inline constexpr uint64_t kPmuPa = 0xfdd90000ULL, kCruPa = 0xfdd20000ULL;
inline constexpr uint32_t kBlockSize = 0x1000u;

inline constexpr uint32_t kPdGpuPwr = 1u << 0, kPdGpuIdle = 1u << 1;

inline constexpr uint32_t kCruClkselCon6 = 0x100u + 6u * 4u;   /* clk_gpu_src mux [7:6] div [3:0], pre mux [11] */
inline constexpr uint32_t kCruClkgateCon2 = 0x300u + 2u * 4u;  /* clk_gpu_src bit 0, clk_gpu bit 3 */
inline constexpr uint32_t kCruSoftrstCon2 = 0x400u + 2u * 4u;  /* SRST_GPU 0, A_GPU_NIU 1, P_GPU_NIU 2 */
inline constexpr uint32_t kGpuGates = (1u << 0) | (1u << 3);
inline constexpr uint32_t kGpuResets = 7u;
inline constexpr uint32_t kGpuPreMuxPvtpll = 1u << 11;
inline constexpr uint32_t kGpuSrcDivMask = 0xfu;

/* clk_gpu_src parent index ([7:6]: mpll, gpll, cpll, npll) and divider ([3:0] + 1). */
constexpr uint32_t gpu_src_parent(uint32_t clksel6) noexcept {
    return (clksel6 >> 6) & 3u;
}
constexpr uint32_t gpu_src_divider(uint32_t clksel6) noexcept {
    return (clksel6 & kGpuSrcDivMask) + 1u;
}
/* The diagnostic slow-down: divide clk_gpu_src by 16 and leave the parent and the pre mux alone. */
inline constexpr uint32_t kGpuSlowestDividerWrite = hiword(kGpuSrcDivMask, kGpuSrcDivMask);

/* panfrost_regs.h */
inline constexpr uint32_t kGpuId = 0x00, kL2Features = 0x04, kCoreFeatures = 0x08, kTilerFeatures = 0x0c,
                          kMemFeatures = 0x10, kMmuFeatures = 0x14, kAsPresent = 0x18, kJsPresent = 0x1c;
inline constexpr uint32_t kIntRawstat = 0x20, kIntClear = 0x24, kIntMask = 0x28, kGpuCmd = 0x30;
inline constexpr uint32_t kShaderPresent = 0x100, kTilerPresent = 0x110, kL2Present = 0x120;
inline constexpr uint32_t kShaderReady = 0x140, kTilerReady = 0x150, kL2Ready = 0x160;
inline constexpr uint32_t kShaderPwron = 0x180, kTilerPwron = 0x190, kL2Pwron = 0x1a0;
inline constexpr uint32_t kCoherencyFeatures = 0x300, kJmConfig = 0xf00;
inline constexpr uint32_t kCmdSoftReset = 1u, kCmdHardReset = 2u;
inline constexpr uint32_t kIrqResetCompleted = 1u << 8;
inline constexpr uint32_t kIrqAll = (1u << 0) | (1u << 7) | (1u << 8) | (1u << 9) | (1u << 10) | (1u << 16) |
                                    (1u << 17);
/* hw_features_g52 has IDVS_GROUP_SIZE and no TLS_HASHING; hw_issues_g52 is empty. */
inline constexpr uint32_t kJmIdvsGroupSize = 0xfu << 16;

inline constexpr uint32_t kResetTimeoutUs = 10000u, kPowerTimeoutUs = 20000u;

constexpr bool is_g52(uint32_t gpu_id) noexcept {
    return ((gpu_id >> 16) & 0xf00fu) == 0x7002u;
}

enum class Stage : uint8_t {
    kOk,
    kPvtpllClock,    // clk_gpu_pre_mux selects the PVTPLL; its oscillator is not verified here
    kClockGated,     // the ungate or reset release did not read back
    kDomainOff,      // PD_GPU did not power up (see pd)
    kNoGpu,          // GPU_ID is not a G52
    kResetTimeout,   // neither soft nor hard reset completed
    kNoCores,        // a present mask reads zero
    kL2Timeout,
    kShaderTimeout,
    kTilerTimeout,
};

constexpr const char *describe(Stage s) noexcept {
    switch (s) {
    case Stage::kOk: return "ready";
    case Stage::kPvtpllClock: return "GPU clock comes from the PVTPLL, not supported";
    case Stage::kClockGated: return "GPU clock gate or reset did not release";
    case Stage::kDomainOff: return "PD_GPU did not power up";
    case Stage::kNoGpu: return "GPU_ID is not a Mali-G52";
    case Stage::kResetTimeout: return "GPU reset did not complete";
    case Stage::kNoCores: return "GPU reports no L2, shader or tiler";
    case Stage::kL2Timeout: return "L2 did not power up";
    case Stage::kShaderTimeout: return "shader core did not power up";
    case Stage::kTilerTimeout: return "tiler did not power up";
    }
    return "unknown";
}

struct Probe {
    Stage stage = Stage::kNoGpu;
    PdResult pd = PdResult::kPowerTimeout;
    bool hard_reset = false;
    uint32_t clksel6 = 0, gpu_id = 0, l2_features = 0, core_features = 0, tiler_features = 0, mem_features = 0,
             mmu_features = 0, as_present = 0, js_present = 0, coherency = 0;
    uint32_t shader_present = 0, tiler_present = 0, l2_present = 0;
};

/* Clocks and resets, then the power domain, then the GPU: panfrost_gpu_soft_reset, the G52 JM quirk from
 * panfrost_gpu_init_quirks, and panfrost_gpu_power_on (L2, shader, tiler). Interrupts stay masked; the
 * ROCK has no GIC SPI path yet, so completion is polled from GPU_INT_RAWSTAT. The GPU is left powered. */
template <typename Cru, typename Pmu, typename Gpu, typename Clock>
Probe bring_up(const Cru &cru, const Pmu &pmu, const Gpu &gpu, Clock &clock) noexcept {
    Probe p;
    p.clksel6 = cru.rd32(kCruClkselCon6);
    if (p.clksel6 & kGpuPreMuxPvtpll) {
        p.stage = Stage::kPvtpllClock;
        return p;
    }
    cru.wr32(kCruClkgateCon2, hiword(kGpuGates, 0u));
    cru.wr32(kCruSoftrstCon2, hiword(kGpuResets, 0u));
    if ((cru.rd32(kCruClkgateCon2) & kGpuGates) || (cru.rd32(kCruSoftrstCon2) & kGpuResets)) {
        p.stage = Stage::kClockGated;
        return p;
    }
    p.pd = rk3568_vo::power_on_domain(pmu, clock, kPdGpuPwr, kPdGpuIdle);
    if (p.pd != PdResult::kAlreadyOn && p.pd != PdResult::kPoweredOn) {
        p.stage = Stage::kDomainOff;
        return p;
    }

    p.gpu_id = gpu.rd32(kGpuId);
    if (!is_g52(p.gpu_id)) {
        p.stage = Stage::kNoGpu;
        return p;
    }
    gpu.wr32(kIntMask, 0u);
    gpu.wr32(kIntClear, kIrqResetCompleted);
    auto reset_done = [&] { return (gpu.rd32(kIntRawstat) & kIrqResetCompleted) != 0; };
    gpu.wr32(kGpuCmd, kCmdSoftReset);
    if (!poll(clock, kResetTimeoutUs, 10, reset_done)) {
        p.hard_reset = true;
        gpu.wr32(kGpuCmd, kCmdHardReset);
        if (!poll(clock, kResetTimeoutUs, 100, reset_done)) {
            p.stage = Stage::kResetTimeout;
            return p;
        }
    }
    gpu.wr32(kIntClear, kIrqAll);

    p.l2_features = gpu.rd32(kL2Features);
    p.core_features = gpu.rd32(kCoreFeatures);
    p.tiler_features = gpu.rd32(kTilerFeatures);
    p.mem_features = gpu.rd32(kMemFeatures);
    p.mmu_features = gpu.rd32(kMmuFeatures);
    p.as_present = gpu.rd32(kAsPresent);
    p.js_present = gpu.rd32(kJsPresent);
    p.coherency = gpu.rd32(kCoherencyFeatures);
    p.shader_present = gpu.rd32(kShaderPresent);
    p.tiler_present = gpu.rd32(kTilerPresent);
    p.l2_present = gpu.rd32(kL2Present);
    if (!p.shader_present || !p.tiler_present || !p.l2_present) {
        p.stage = Stage::kNoCores;
        return p;
    }

    gpu.wr32(kJmConfig, gpu.rd32(kJmConfig) | kJmIdvsGroupSize);
    auto power = [&](uint32_t pwron, uint32_t ready, uint32_t mask) {
        gpu.wr32(pwron, mask);
        return poll(clock, kPowerTimeoutUs, 10, [&] { return gpu.rd32(ready) == mask; });
    };
    if (!power(kL2Pwron, kL2Ready, p.l2_present)) p.stage = Stage::kL2Timeout;
    else if (!power(kShaderPwron, kShaderReady, p.shader_present)) p.stage = Stage::kShaderTimeout;
    else if (!power(kTilerPwron, kTilerReady, p.tiler_present)) p.stage = Stage::kTilerTimeout;
    else p.stage = Stage::kOk;
    return p;
}

/* Boot: M1 bring-up and, when it passed, the on-demand client (gpu_mali_client_rk3568.cpp). */
bool start() noexcept;
} // namespace ravyn::rk3568_mali
