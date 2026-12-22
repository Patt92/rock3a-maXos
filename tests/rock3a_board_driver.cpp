#include "firmware_fdt.hpp"
#include "rock3a/rk3568_pipe.hpp"
#include "nvme_startup.hpp"
#include "../malum-xlate/rock3a_cpu.h"
#include "rock3a/tsadc_rk3568.hpp"
#include <cstdio>
#include <cstring>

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
    if (argc == 1) return std::puts("identity tsadc pipe cpu storage") < 0;
    if (!std::strcmp(argv[1], "identity")) return !identity();
    if (!std::strcmp(argv[1], "tsadc")) return !sensors();
    if (!std::strcmp(argv[1], "storage")) return !storage_state();
    if (!std::strcmp(argv[1], "cpu")) return !cpu_state();
    if (!std::strcmp(argv[1], "pipe")) return !pipe_state();
    return 2;
}
