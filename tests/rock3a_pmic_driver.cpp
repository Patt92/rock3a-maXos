// Host exercise of the RK809 HDMI-rail policy against a simulated PMIC register file.
#include "rock3a/pmic_rk809.hpp"

#include <cstdio>
#include <cstdlib>

using namespace ravyn::rk809;

#define CHECK(expr)                                                                                          \
    do {                                                                                                     \
        if (!(expr)) {                                                                                       \
            std::fprintf(stderr, "%d: %s\n", __LINE__, #expr);                                               \
            std::abort();                                                                                    \
        }                                                                                                    \
    } while (0)

namespace {
// POWER_EN registers: bits 0..3 state, bits 4..7 write enables (a write changes only masked bits).
struct Pmic {
    uint8_t reg[256] = {};
    bool fail = false, ignore_enable = false;
    unsigned writes = 0;
    bool read_regs(uint8_t r, uint8_t *out, uint32_t n) const noexcept {
        if (fail) return false;
        for (uint32_t i = 0; i < n; ++i) out[i] = reg[(r + i) & 0xff];
        return true;
    }
    bool write_regs(uint8_t r, const uint8_t *data, uint32_t n) noexcept {
        if (fail || n != 1) return false;
        ++writes;
        if (r >= 0xb1 && r <= 0xb4) {
            const uint8_t mask = data[0] >> 4;
            if (!ignore_enable) reg[r] = static_cast<uint8_t>((reg[r] & ~mask) | (data[0] & mask & 0x0f));
        } else {
            reg[r] = data[0];
        }
        return true;
    }
};
struct BusRef {
    Pmic &p;
    bool read_regs(uint8_t r, uint8_t *o, uint32_t n) const noexcept { return p.read_regs(r, o, n); }
    bool write_regs(uint8_t r, const uint8_t *d, uint32_t n) const noexcept { return p.write_regs(r, d, n); }
};
unsigned g_delay = 0;
void delay(uint32_t us) noexcept { g_delay += us; }

void constants() {
    static_assert(ldo_sel(900000u) == 12 && ldo_sel(1800000u) == 48);
    static_assert(ldo_uv(12) == 900000u && ldo_uv(48 | 0x80) == 1800000u);
    static_assert(kHdmiRails[0].vsel_reg == 0xcc && kHdmiRails[0].en_reg == 0xb2);  // LDO1
    static_assert(kHdmiRails[1].vsel_reg == 0xdc && kHdmiRails[1].en_reg == 0xb4);  // LDO9
    static_assert(is_rk809(0x80, 0x92) && !is_rk809(0x81, 0x70));
    static_assert(enable_write(0x0e) == 0x1f && enable_write(0x00) == 0x11);
    // PPLL 200 MHz {refdiv 3, fbdiv 100, postdiv1 4, postdiv2 1}: fbdiv | postdiv1 << 12, refdiv | postdiv2 << 6 | DSMPD.
    constexpr uint32_t ppll0 = 100u | (4u << 12), ppll1 = 3u | (1u << 6) | (1u << 12);
    static_assert(i2c0_hz(0, 1, 1, ppll0, ppll1) == 100000000u);
    static_assert(i2c0_hz(1u << 15, 1, 1, ppll0, ppll1) == 0u);  // gpll parent: not decoded
    static_assert(i2c0_hz(0, 1, 0, ppll0, ppll1) == 0u);         // PPLL in slow mode
    static_assert(i2c0_hz(0, 1, 1, ppll0, ppll1 & ~(1u << 12)) == 0u);  // fractional
}

void rails() {
    const Ldo &ldo1 = kHdmiRails[0];
    Pmic p;
    BusRef b{p};
    uint8_t en = 0, vsel = 0;
    // Off with the DT voltage: switched on, other enables in the register untouched.
    p.reg[0xb2] = 0x0e;
    p.reg[0xcc] = 12;
    CHECK(bring_up_rail(b, &delay, ldo1, en, vsel) == Rail::kSwitchedOn);
    CHECK(p.reg[0xb2] == 0x0f && en == 0x0f && g_delay == kEnableUs && p.writes == 1);
    // Already on: no write.
    CHECK(bring_up_rail(b, &delay, ldo1, en, vsel) == Rail::kWasOn && p.writes == 1);
    // Off with another voltage: never written.
    p.reg[0xb2] = 0x00;
    p.reg[0xcc] = 0x30;
    CHECK(bring_up_rail(b, &delay, ldo1, en, vsel) == Rail::kWrongVoltage && p.writes == 1 && vsel == 0x30);
    // Enable not latching and I2C failure are reported.
    p.reg[0xcc] = 12;
    p.ignore_enable = true;
    CHECK(bring_up_rail(b, &delay, ldo1, en, vsel) == Rail::kNoEffect);
    p.fail = true;
    CHECK(bring_up_rail(b, &delay, ldo1, en, vsel) == Rail::kIoError);
    // LDO9 uses its own registers.
    Pmic q;
    BusRef c{q};
    q.reg[0xdc] = 48;
    CHECK(bring_up_rail(c, &delay, kHdmiRails[1], en, vsel) == Rail::kSwitchedOn && q.reg[0xb4] == 0x01);
    CHECK(q.reg[0xb2] == 0 && q.reg[0xcc] == 0);
}

void gpu_rail() {
    static_assert(buck_uv(32) == 900000u && buck_uv(80 | 0x80) == 1500000u && buck_uv(81) == 0u);
    Pmic p;
    BusRef b{p};
    p.reg[0xbe] = 32;
    CHECK(read_vdd_gpu(b) == 0u); // DCDC2 off
    p.reg[0xb1] = 0x0d;
    CHECK(read_vdd_gpu(b) == 0u); // the other three converters on
    p.reg[0xb1] = 0x02;
    CHECK(read_vdd_gpu(b) == 900000u && p.writes == 0);
    p.fail = true;
    CHECK(read_vdd_gpu(b) == 0u);
}

// Raising vdd_gpu for 800 MHz: exact selectors up to 1.000 V only, the high bit kept, read back after the ramp.
void gpu_rail_set() {
    static_assert(buck_sel(1000000u) == 40 && buck_sel(900000u) == 32 && buck_sel(1012500u) == -1 &&
                  buck_sel(950001u) == -1 && buck_sel(400000u) == -1);
    Pmic p;
    BusRef b{p};
    p.reg[0xb1] = 0x02;
    p.reg[0xbe] = 0x80 | 32;
    g_delay = 0;
    CHECK(set_vdd_gpu(b, delay, 1000000u) == VddSet::kSet && p.reg[0xbe] == (0x80 | 40) && g_delay == kVddRampUs);
    CHECK(read_vdd_gpu(b) == 1000000u);
    CHECK(set_vdd_gpu(b, delay, 1000000u) == VddSet::kAlready && p.writes == 1);
    CHECK(set_vdd_gpu(b, delay, 1050000u) == VddSet::kRefused && p.reg[0xbe] == (0x80 | 40) && p.writes == 1);
    CHECK(set_vdd_gpu(b, delay, 900000u) == VddSet::kSet && p.reg[0xbe] == (0x80 | 32));
    Pmic off;
    BusRef ob{off};
    off.reg[0xbe] = 32;
    CHECK(set_vdd_gpu(ob, delay, 1000000u) == VddSet::kRailOff && off.writes == 0);
    off.fail = true;
    CHECK(set_vdd_gpu(ob, delay, 1000000u) == VddSet::kIoError);
}
// vdd_cpu (TCS4525 VSEL0): 6.25 mV steps between 800 mV and the DT's 1.150 V, bit 7 kept, read back.
void cpu_rail_set() {
    static_assert(tcs_sel(1025000u) == 68 && tcs_sel(850000u) == 40 && tcs_sel(1150000u) == 88 &&
                  tcs_sel(1156250u) == -1 && tcs_sel(1020000u) == -1 && tcs_uv(68 | 0x80) == 1025000u);
    Pmic p;
    BusRef b{p};
    p.reg[0x11] = 0x80 | 40;
    CHECK(read_vdd_cpu(b) == 850000u);
    g_delay = 0;
    CHECK(set_vdd_cpu(b, delay, 1025000u) == VddSet::kSet && p.reg[0x11] == (0x80 | 68) && g_delay == kVddCpuRampUs);
    CHECK(set_vdd_cpu(b, delay, 1025000u) == VddSet::kAlready && p.writes == 1);
    CHECK(set_vdd_cpu(b, delay, 1200000u) == VddSet::kRefused && p.writes == 1);
    CHECK(set_vdd_cpu(b, delay, 850000u) == VddSet::kSet && p.reg[0x11] == (0x80 | 40));
    Pmic odd;
    BusRef ob{odd};
    odd.reg[0x11] = 0x7f; // 1.394 V: not a state this regulator is in
    CHECK(read_vdd_cpu(ob) == 0u && set_vdd_cpu(ob, delay, 1025000u) == VddSet::kRefused && odd.writes == 0);
}
} // namespace

int main() {
    constants();
    rails();
    gpu_rail();
    gpu_rail_set();
    cpu_rail_set();
    std::puts("ok");
}
