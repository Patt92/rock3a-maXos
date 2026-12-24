/* ROCK 3A: switch on the RK809 HDMI analog rails before the HDMI probe (see pmic_rk809.hpp).
 *
 * I2C0 belongs to the PMIC alone on this board. U-Boot configured its pins for its own PMIC
 * access; this keeps them and the clk_i2c0 divider, ungates the two I2C0 clocks and runs the
 * controller polled at standard mode, like the RTC bus. A failed chip-ID read stops before any
 * PMIC write.
 */

#include "pmic_rk809.hpp"
#include "vma2_kpi.hpp"

namespace ravyn::rk809 {
using namespace rk3x_i2c;

namespace {
/* Mapped once and kept: ml_io_map has no unmap here, and the CPU clock's thermal levels set vdd_cpu from the
 * temperature monitor thread at runtime (cpufreq_rk3568.cpp). After boot that thread is I2C0's only user. */
MmioRegion g_pmucru, g_i2c;

/* Map (once) and clock I2C0 and check the chip ID; `i2c` is ready for a RegisterBus on success. */
bool open_pmic(MmioRegion &pmucru, MmioRegion &i2c) noexcept {
    if ((!pmucru.valid() && !pmucru.map(kPmuCruPa, kMmioSize)) || (!i2c.valid() && !i2c.map(kI2c0Pa, kMmioSize))) {
        klog("[ROCK3A-PMIC] PMUCRU/I2C0 mapping failed\n");
        return false;
    }
    const uint32_t sel2 = pmucru.rd32(kPmuClksel2), sel3 = pmucru.rd32(kPmuClksel3);
    const uint32_t mode0 = pmucru.rd32(rk3568_vo::kPmuModeCon0);
    const uint32_t ppll0 = pmucru.rd32(kPpllCon), ppll1 = pmucru.rd32(kPpllCon + rk3568_vo::kPllCon1);
    const uint32_t hz = i2c0_hz(sel2, sel3, mode0, ppll0, ppll1);
    const uint32_t div = standard_mode_clkdiv(hz);
    klog("[ROCK3A-PMIC] PMU_CLKSEL2=0x%08x CLKSEL3=0x%08x MODE0=0x%08x PPLL=0x%08x/0x%08x GATE1=0x%08x "
         "clk_i2c0=%u Hz I2C0 CON=0x%08x CLKDIV=0x%08x\n",
         sel2, sel3, mode0, ppll0, ppll1, pmucru.rd32(kPmuGate1), hz, i2c.rd32(kRegCon), i2c.rd32(kRegClkDiv));
    if (!div) {
        klog("[ROCK3A-PMIC] clk_i2c0 not derived from PPLL, no PMIC access\n");
        return false;
    }
    pmucru.wr32(kPmuGate1, kUngateI2c0);
    if (pmucru.rd32(kPmuGate1) & 3u) {
        klog("[ROCK3A-PMIC] I2C0 clocks stay gated\n");
        return false;
    }
    if (i2c.rd32(kRegCon) & kConEn) {
        klog("[ROCK3A-PMIC] I2C0 transfer in progress, no PMIC access\n");
        return false;
    }
    i2c.wr32(kRegClkDiv, div);
    const RegisterBus<MmioRegion, decltype(&kpi_IODelay)> bus{i2c, &kpi_IODelay, kI2cAddr};
    uint8_t id[2] = {};
    if (!bus.read_regs(kRegIdMsb, id, 2u) || !is_rk809(id[0], id[1])) {
        klog("[ROCK3A-PMIC] no RK809 at I2C0 0x20 (SCL=%u Hz, ID 0x%02x%02x)\n", scl_hz(hz, div), id[0], id[1]);
        return false;
    }
    return true;
}
} // namespace

uint32_t vdd_gpu_uv() noexcept {
    MmioRegion &pmucru = g_pmucru, &i2c = g_i2c;
    if (!open_pmic(pmucru, i2c)) return 0u;
    const RegisterBus<MmioRegion, decltype(&kpi_IODelay)> bus{i2c, &kpi_IODelay, kI2cAddr};
    return read_vdd_gpu(bus);
}

uint32_t set_vdd_gpu_uv(uint32_t uv) noexcept {
    MmioRegion &pmucru = g_pmucru, &i2c = g_i2c;
    if (!open_pmic(pmucru, i2c)) return 0u;
    const RegisterBus<MmioRegion, decltype(&kpi_IODelay)> bus{i2c, &kpi_IODelay, kI2cAddr};
    const uint32_t before = read_vdd_gpu(bus);
    const VddSet r = set_vdd_gpu(bus, &kpi_IODelay, uv);
    const uint32_t after = read_vdd_gpu(bus);
    klog("[ROCK3A-PMIC] vdd_gpu %u -> %u uV (asked %u): %s\n", before, after, uv,
         kVddSetText[static_cast<unsigned>(r)]);
    return after;
}

uint32_t vdd_cpu_uv() noexcept {
    MmioRegion &pmucru = g_pmucru, &i2c = g_i2c;
    if (!open_pmic(pmucru, i2c)) return 0u;
    const RegisterBus<MmioRegion, decltype(&kpi_IODelay)> cpu{i2c, &kpi_IODelay, kCpuRegAddr};
    return read_vdd_cpu(cpu);
}

uint32_t set_vdd_cpu_uv(uint32_t uv) noexcept {
    MmioRegion &pmucru = g_pmucru, &i2c = g_i2c;
    if (!open_pmic(pmucru, i2c)) return 0u;
    const RegisterBus<MmioRegion, decltype(&kpi_IODelay)> cpu{i2c, &kpi_IODelay, kCpuRegAddr};
    const uint32_t before = read_vdd_cpu(cpu);
    const VddSet r = set_vdd_cpu(cpu, &kpi_IODelay, uv);
    const uint32_t after = read_vdd_cpu(cpu);
    klog("[ROCK3A-PMIC] vdd_cpu %u -> %u uV (asked %u): %s\n", before, after, uv,
         kVddSetText[static_cast<unsigned>(r)]);
    return after;
}

bool enable_hdmi_rails() noexcept {
    MmioRegion &pmucru = g_pmucru, &i2c = g_i2c;
    if (!open_pmic(pmucru, i2c)) return false;
    const RegisterBus<MmioRegion, decltype(&kpi_IODelay)> bus{i2c, &kpi_IODelay, kI2cAddr};
    bool all_on = true;
    for (const Ldo &ldo : kHdmiRails) {
        uint8_t en = 0u, vsel = 0u;
        const Rail r = bring_up_rail(bus, &kpi_IODelay, ldo, en, vsel);
        klog("[ROCK3A-PMIC] RK809 %s: EN[0x%02x]=0x%02x VSEL[0x%02x]=0x%02x (%u uV) -> %s\n", ldo.name, ldo.en_reg, en,
             ldo.vsel_reg, vsel, ldo_uv(vsel), kRailText[static_cast<unsigned>(r)]);
        all_on = all_on && (r == Rail::kWasOn || r == Rail::kSwitchedOn);
    }
    return all_on;
}

} // namespace ravyn::rk809
