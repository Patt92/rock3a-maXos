#include "firmware_fdt.hpp"
#include "rock3a/rk3568_pipe.hpp"
#include "nvme_startup.hpp"
#include "../malum-xlate/rock3a_cpu.h"
#include "rock3a/tsadc_rk3568.hpp"
#include <cstdio>
#include <cstring>
#include <vector>

using namespace ravyn;
struct Regs {
    uint32_t v[0x480 / 4]{};
    uint32_t rd32(uint32_t off) const { return v[off / 4]; }
};

bool identity() {
    constexpr uint8_t bytes[] = "radxa,rock3a\0rockchip,rk3568";
    const firmware::FdtValue list{bytes, sizeof(bytes)};
    return firmware::has_compatible(list, "radxa,rock3a") &&
           firmware::has_compatible(list, "rockchip,rk3568") &&
           !firmware::has_compatible(list, "radxa,rock3") && !firmware::has_compatible({}, "radxa,rock3a") &&
           !firmware::has_compatible({bytes, sizeof(bytes) - 1}, "radxa,rock3a");
}

bool sensors() {
    Regs regs;
    if (!tsadc::clocked(regs)) return false;
    regs.v[0x368 / 4] = 0x10;
    if (tsadc::clocked(regs)) return false;
    regs.v[0x20 / 4] = 2024;
    regs.v[0x24 / 4] = 2484;
    int32_t temp = 0;
    if (tsadc::sample(regs, 0, temp)) return false;
    regs.v[1] = 0x13;
    if (!tsadc::sample(regs, 0, temp) || temp != 25000 || tsadc::sample(regs, 1, temp)) return false;
    regs.v[1] = 0x33;
    if (!tsadc::sample(regs, 1, temp) || temp != 92500 || tsadc::sample(regs, 2, temp)) return false;
    return !tsadc::convert(1583, temp) && tsadc::convert(1584, temp) && temp == -40000 &&
           tsadc::convert(2704, temp) && temp == 125000 && !tsadc::convert(2705, temp);
}

// TSADC setup against a write log: ordering, the TRM waits, masked CRU/GRF writes and no TSHUT routing.
struct Write {
    char block;
    uint32_t off, val;
};
std::vector<Write> writes;
struct LoggedRegs {
    char block;
    mutable uint32_t v[0x480 / 4]{};
    uint32_t rd32(uint32_t off) const { return v[off / 4]; }
    void wr32(uint32_t off, uint32_t val) const {
        writes.push_back({block, off, val});
        v[off / 4] = val;
    }
};

bool tsadc_setup() {
    LoggedRegs cru{'c'}, grf{'g'}, adc{'a'};
    unsigned waited = 0;
    auto delay = [&](uint32_t us) {
        writes.push_back({'d', 0, us});
        waited += us;
    };
    // gpll_100m off in any of four ways: no write at all.
    const uint32_t good_mode = 1u << 6, good_con1 = 1u << 10;
    const uint32_t bad[][3] = {{0, good_con1, 0}, {good_mode, 0, 0}, {good_mode, good_con1 | (1u << 13), 0},
                               {good_mode, good_con1, 1u << 4}};
    for (const auto &b : bad) {
        cru.v[tsadc::kCruModeCon0 / 4] = b[0];
        cru.v[tsadc::kGpllCon1 / 4] = b[1];
        cru.v[tsadc::kGateCon35 / 4] = b[2];
        if (tsadc::bring_up(cru, grf, adc, delay) || !writes.empty()) return false;
    }
    cru.v[tsadc::kCruModeCon0 / 4] = good_mode | 0x13u; // other PLL fields must not matter
    cru.v[tsadc::kGpllCon1 / 4] = good_con1;
    cru.v[tsadc::kGateCon35 / 4] = ~(1u << 4);
    if (!tsadc::bring_up(cru, grf, adc, delay)) return false;
    const std::vector<Write> want = {
        {'c', 0x1cc, 0x7f371715}, {'c', 0x368, 0x00700000}, {'c', 0x460, 0x00060006}, {'c', 0x474, 0x00800080},
        {'d', 0, 15}, {'c', 0x460, 0x00060000}, {'c', 0x474, 0x00800000}, {'a', 0x00, 0xfc0}, {'a', 0x68, 1622},
        {'a', 0x60, 4}, {'a', 0x6c, 1622}, {'a', 0x64, 4}, {'a', 0x04, 0}, {'g', 0x600, 0x01000100}, {'d', 0, 15},
        {'g', 0x600, 0x00010001}, {'g', 0x600, 0x00020002}, {'g', 0x600, 0x00040004}, {'d', 0, 200},
        {'a', 0x08, 0}, {'a', 0x40, 2500}, {'a', 0x44, 2500}, {'a', 0x04, 0x30},
        {'d', 0, 5000}, // without it auto mode ran on the board with DATA at 0 (tsadc_rk3568.hpp kSourceSettleUs)
        {'a', 0x04, 0x33}};
    if (writes.size() != want.size() || waited != 5230) return false;
    for (size_t i = 0; i < want.size(); ++i)
        if (writes[i].block != want[i].block || writes[i].off != want[i].off || writes[i].val != want[i].val)
            return false;
    // Every CRU/GRF write is hi-word masked to TSADC fields only; INT_EN never routes TSHUT or alarms.
    for (const auto &w : writes) {
        if (w.block == 'c' && w.off == 0x1cc && (w.val >> 16) != 0x7f37u) return false;
        if (w.block == 'c' && w.off == 0x368 && (w.val >> 16) != 0x70u) return false;
        if (w.block == 'a' && w.off == tsadc::kIntEn && w.val) return false;
    }
    // After setup a conversion is read as before; clocked() sees the gates and resets released.
    adc.v[tsadc::kData0 / 4] = 2024;
    adc.v[tsadc::kData0 / 4 + 1] = 2196;
    int32_t cpu = 0, gpu = 0;
    if (!tsadc::sample(adc, 0, cpu) || !tsadc::sample(adc, 1, gpu) || cpu != 25000 || gpu != 50000) return false;
    cru.v[0x368 / 4] = cru.v[0x460 / 4] = cru.v[0x474 / 4] = 0;
    return tsadc::clocked(cru) && tsadc::code_for(95000) == 2500 && tsadc::code_for(-40000) == 1584 &&
           tsadc::code_for(125000) == 2704 && !tsadc::code_for(97000) && !tsadc::code_for(130000) &&
           !tsadc::code_for(-45000) && tsadc::plausible_at_boot(25000) && !tsadc::plausible_at_boot(105000) &&
           !tsadc::plausible_at_boot(-20000) && tsadc::plausible_at_boot(104999);
}

bool cpu_state() {
    if (rock3a_secondary_target(0) || rock3a_secondary_target(1) || rock3a_secondary_target(0x101) ||
        rock3a_secondary_target(0x400) || rock3a_secondary_target(0x10100))
        return false;
    for (unsigned i = 1; i <= 3; ++i)
        if (!rock3a_secondary_target(i << 8)) return false;
    for (unsigned mode = 0; mode < 4; ++mode)
        if (rock3a_icc_ctlr(0x1480u | mode) != 0x1480u) return false;
    return rock3a_handoff_range(0x02f04000, 512) && rock3a_handoff_range(0xef7ff000, 4096) &&
           !rock3a_handoff_range(0xef7ff008, 4096) && !rock3a_handoff_range(0x02f04001, 512) &&
           !rock3a_handoff_range(0x02f03ff8, 8) && rock3a_handoff_range(0x42f04000, 512) &&
           !rock3a_handoff_range(0xfe660000, 512) && !rock3a_handoff_range(0x02080000, 512) &&
           !rock3a_handoff_range(~7ULL, 512);
}

bool storage_state() {
    using namespace ravyn::nvme::startup;
    if (outcome(true, false) != Outcome::Enabled || outcome(false, false) != Outcome::Rejected ||
        outcome(false, true) != Outcome::Unknown || outcome(true, true) != Outcome::Unknown)
        return false;
    unsigned n = 0;
    bool online = true;
    if (!read_gpt(online, [&] { return ++n == 2; }) || n != 2) return false;
    n = 0;
    if (read_gpt(online,
                 [&] {
                     ++n;
                     online = false;
                     return false;
                 }) ||
        n != 1)
        return false;
    return !read_gpt(online, [&] {
        ++n;
        return true;
    }) && n == 1;
}

bool pipe_state() {
    Regs regs;
    if (!rk3568::pipe_active(regs)) return false;
    const unsigned offsets[] = {0x98, 0x50, 0x60, 0x68};
    for (unsigned off : offsets) {
        regs.v[off / 4] = 1u << (off == 0x98 ? 8 : 11);
        if (rk3568::pipe_active(regs)) return false;
        regs.v[off / 4] = 0;
    }
    return true;
}

int main(int argc, char **argv) {
    if (argc == 1) return std::puts("identity tsadc tsadc_setup pipe cpu storage") < 0;
    if (!std::strcmp(argv[1], "identity")) return !identity();
    if (!std::strcmp(argv[1], "tsadc")) return !sensors();
    if (!std::strcmp(argv[1], "tsadc_setup")) return !tsadc_setup();
    if (!std::strcmp(argv[1], "storage")) return !storage_state();
    if (!std::strcmp(argv[1], "cpu")) return !cpu_state();
    if (!std::strcmp(argv[1], "pipe")) return !pipe_state();
    return 2;
}
