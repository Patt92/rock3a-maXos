// Host driver for malum-kext/rock3a/hym8563.hpp and i2c_rk3x.hpp (run by tests/test_rock3a.py).
#include "rock3a/hym8563.hpp"
#include "rock3a/i2c_rk3x.hpp"

#include <cstdio>
#include <cstring>

using namespace ravyn;

#define CHECK(cond)                                                                                          \
    do {                                                                                                     \
        if (!(cond)) {                                                                                       \
            std::printf("FAIL %s:%d %s\n", __FILE__, __LINE__, #cond);                                       \
            return 1;                                                                                        \
        }                                                                                                    \
    } while (0)

namespace {

int roundtrip(uint32_t epoch, const uint8_t expect[7]) {
    uint8_t regs[7] = {};
    if (!hym8563::encode(epoch, regs)) return 1;
    if (std::memcmp(regs, expect, 7) != 0) {
        std::printf("encode %u -> %02x %02x %02x %02x %02x %02x %02x\n", epoch, regs[0], regs[1], regs[2],
                    regs[3], regs[4], regs[5], regs[6]);
        return 1;
    }
    uint32_t back = 0u;
    if (hym8563::decode(regs, back) != hym8563::Decode::Ok || back != epoch) return 1;
    return 0;
}

int rtc_roundtrip() {
    const uint8_t y2000[7] = {0x00, 0x00, 0x00, 0x01, 0x06, 0x01, 0x00}; // Sat 2000-01-01 00:00:00
    const uint8_t leap[7] = {0x56, 0x34, 0x12, 0x29, 0x04, 0x02, 0x24};  // Thu 2024-02-29 12:34:56
    const uint8_t today[7] = {0x00, 0x00, 0x00, 0x19, 0x06, 0x12, 0x26}; // Sat 2026-12-19 00:00:00
    const uint8_t last[7] = {0x59, 0x59, 0x23, 0x31, 0x04, 0x12, 0x99};  // Thu 2099-12-31 23:59:59
    CHECK(roundtrip(946684800u, y2000) == 0);
    CHECK(roundtrip(1709210096u, leap) == 0);
    CHECK(roundtrip(1797638400u, today) == 0);
    CHECK(roundtrip(4102444799u, last) == 0);
    return 0;
}

int rtc_rejects() {
    uint8_t regs[7] = {};
    CHECK(!hym8563::encode(946684799u, regs));  /* 1999 */
    CHECK(!hym8563::encode(4102444800u, regs)); /* 2100 */
    uint32_t e = 0u;
    const uint8_t vl[7] = {0x80, 0x00, 0x00, 0x01, 0x06, 0x01, 0x00};
    CHECK(hym8563::decode(vl, e) == hym8563::Decode::VoltageLow);
    const uint8_t month13[7] = {0x00, 0x00, 0x00, 0x01, 0x00, 0x13, 0x26};
    CHECK(hym8563::decode(month13, e) == hym8563::Decode::Malformed);
    const uint8_t feb30[7] = {0x00, 0x00, 0x00, 0x30, 0x00, 0x02, 0x26};
    CHECK(hym8563::decode(feb30, e) == hym8563::Decode::Malformed);
    const uint8_t badbcd[7] = {0x1a, 0x00, 0x00, 0x01, 0x00, 0x01, 0x26};
    CHECK(hym8563::decode(badbcd, e) == hym8563::Decode::Malformed);
    const uint8_t hour24[7] = {0x00, 0x00, 0x24, 0x01, 0x00, 0x01, 0x26};
    CHECK(hym8563::decode(hour24, e) == hym8563::Decode::Malformed);
    /* Unused high bits (century, weekday) are masked like Linux does */
    const uint8_t century[7] = {0x00, 0x00, 0x00, 0x01, 0x06, 0x81, 0x00};
    CHECK(hym8563::decode(century, e) == hym8563::Decode::Ok && e == 946684800u);
    return 0;
}

int i2c_values() {
    using namespace rk3x_i2c;
    const uint32_t div = standard_mode_clkdiv(kXin24mHz);
    CHECK(div == 0x000e000fu); /* divl 15 (l=16: 5.33 us), divh 14 (h=15: 5.0 us) */
    CHECK(scl_hz(kXin24mHz, div) <= 100000u && scl_hz(kXin24mHz, div) > 90000u);
    CHECK(standard_mode_clkdiv(1000000u) == 0u);
    /* 200 MHz parent would also meet the minima */
    const uint32_t div200 = standard_mode_clkdiv(200000000u);
    CHECK(scl_hz(200000000u, div200) <= 100000u);
    CHECK(kI2c5SclM0.offset == 0x48u && kI2c5SclM0.value == 0xf0004000u); /* GPIO3_B3, bits 15:12 */
    CHECK(kI2c5SdaM0.offset == 0x4cu && kI2c5SdaM0.value == 0x000f0004u); /* GPIO3_B4, bits 3:0 */
    CHECK(kCruClkSel71 == 0x21cu && kI2c5Route == 0x304u && kSelectM0 == 0x00100000u);
    CHECK(parent_hz(0u) == 200000000u && parent_hz(0x100u) == 100000000u);
    CHECK(parent_hz(0x200u) == 24000000u && parent_hz(0xffffu) == 100000000u);
    CHECK(register_tx_address(0x51u) == 0x010000a2u);
    CHECK(kCruClkGate30 == 0x378u && kUngateI2c5 == 0x03000000u);
    CHECK(kCruClkGate32 == 0x380u && kUngateClkI2c == 0x04000000u);
    CHECK(fifo_word(5u) == 4u && fifo_shift(5u) == 8u);
    return 0;
}

struct Controller {
    uint32_t reg[0x220 / 4]{};
    uint32_t timeout{}, elapsed{}, stops{}, writes{};
    bool nack{};
    uint32_t rd32(unsigned off) const { return reg[off / 4]; }
    void wr32(unsigned off, uint32_t val) {
        using namespace rk3x_i2c;
        ++writes;
        if (off == kRegIpd) {
            reg[off / 4] &= ~val;
            return;
        }
        reg[off / 4] = val;
        uint32_t done = 0;
        if (off == kRegCon && (val & kConStart)) done = kIntStart;
        if (off == kRegCon && (val & kConStop)) {
            ++stops;
            done = kIntStop;
        }
        if (off == kRegMrxCnt && (rd32(kRegCon) & kConLastAck)) done = kIntMbrf;
        if (off == kRegMtxCnt) done = kIntMbtf;
        if (nack && (done == kIntMbrf || done == kIntMbtf)) done |= kIntNakRcv;
        reg[kRegIpd / 4] |= done & rd32(kRegIen) & ~timeout;
    }
};

int transfers() {
    using namespace rk3x_i2c;
    Controller io{};
    auto delay = [&](unsigned us) { io.elapsed += us; };
    RegisterBus<Controller, decltype(delay)> bus{io, delay, 0x51};
    uint8_t data[32]{};
    CHECK(!bus.read_regs(2, data, 33) && !bus.write_regs(2, data, 31) && !io.writes);
    io.reg[kRegRxData0 / 4] = 0x29123456;
    io.reg[kRegRxData0 / 4 + 1] = 0xff240204;
    CHECK(bus.read_regs(2, data, 7) && io.rd32(kRegMrxAddr) == 0x010000a2 &&
          io.rd32(kRegMrxRAddr) == 0x01000002);
    CHECK(data[0] == 0x56 && data[3] == 0x29 && data[6] == 0x24 && data[7] == 0);
    CHECK(bus.write_regs(2, data, 7) && io.rd32(kRegMtxCnt) == 9);
    CHECK(io.rd32(kRegTxData0) == 0x345602a2 && io.rd32(kRegTxData0 + 4) == 0x02042912 &&
          io.rd32(kRegTxData0 + 8) == 0x24);
    io.nack = true;
    CHECK(!bus.write_regs(2, data, 7) && io.stops == 3 && !io.elapsed);
    io.nack = false;
    constexpr unsigned faults[] = {kIntStart, kIntMbrf, kIntStop};
    for (auto fault : faults) {
        io.timeout = fault;
        io.elapsed = 0;
        data[0] = 0xee;
        CHECK(!bus.read_regs(2, data, 7) && data[0] == 0xee && io.elapsed == 20000);
        CHECK(!io.rd32(kRegCon) && !io.rd32(kRegIen) && !io.rd32(kRegIpd));
    }
    io.timeout = 0;
    CHECK(io.stops == 6 && bus.read_regs(2, data, 7));
    return 0;
}

struct Case {
    const char *name;
    int (*fn)();
};
const Case kCases[] = {
    {"rtc_roundtrip", rtc_roundtrip},
    {"rtc_rejects", rtc_rejects},
    {"i2c_values", i2c_values},
    {"transfers", transfers},
};

} // namespace

int main(int argc, char **argv) {
    if (argc < 2) {
        for (const Case &c : kCases)
            std::printf("%s\n", c.name);
        return 0;
    }
    for (const Case &c : kCases) {
        if (std::strcmp(argv[1], c.name) == 0) return c.fn();
    }
    return 2;
}
