// Deterministic host exercise of the boot path, without KPI symbols or board access.
#include "rock3a/display_rk3568.hpp"

#include <cstdio>
#include <cstdlib>
#include <cstring>

using namespace ravyn::rk3568_vo;
using namespace ravyn::display::rock3a;

#define CHECK(expr)                                                                                          \
    do {                                                                                                     \
        if (!(expr)) {                                                                                       \
            std::fprintf(stderr, "%d: %s\n", __LINE__, #expr);                                               \
            std::abort();                                                                                    \
        }                                                                                                    \
    } while (0)

namespace {
struct Video {
    uint64_t v_baseAddr = 0xef800000, v_rowBytes = 7680, v_width = 1920, v_height = 1080;
    uint64_t v_depth = 32, v_offset = 0, v_rotate = 0, v_length = 8388608;
};

void layout() {
    Video v;
    CHECK(matches_console(v));
    v.v_baseAddr |= 1;
    v.v_length = 0;
    CHECK(matches_console(v));
    v.v_length = 8294399;
    CHECK(!matches_console(v));
    v = {};
    v.v_baseAddr += 1ULL << 32;
    CHECK(!matches_console(v));
    v = {};
    v.v_rowBytes = 7684;
    CHECK(!matches_console(v));
    v = {};
    v.v_depth = 24;
    CHECK(!matches_console(v));
    v = {};
    v.v_offset = 4;
    CHECK(!matches_console(v));
}

enum class Fault {
    None,
    Power,
    Ack,
    Idle,
    Pll,
    Geometry,
    StuckCfg,
    LateLatch,
    StuckEnable,
    StaleFrame,
    NoFrame,
    Underflow,
    Nack,
    NoDone,
    NoLock,
    Drop
};
struct Machine;
struct Region {
    Machine &m;
    uint32_t *words;
    uint32_t bytes;
    uint32_t &operator[](uint32_t off) const {
        CHECK(off < bytes && !(off & 3));
        return words[off / 4];
    }
    uint32_t rd32(uint32_t off) const;
    void wr32(uint32_t off, uint32_t value) const;
};

struct Machine {
    uint32_t c[1024]{}, p[1024]{}, pm[1024]{}, v[4096]{}, h[32768]{};
    Region cru{*this, c, sizeof c}, pmucru{*this, p, sizeof p}, pmu{*this, pm, sizeof pm};
    Region vop{*this, v, sizeof v}, tx{*this, h, sizeof h};
    Fault fault;
    unsigned now = 0, next_frame = 0, phy_words = 0, hpd_at = 0;
    bool started = false, fetched = false, touched = false, freeze = false;
    bool early_frame = false;
    explicit Machine(Fault f = Fault::None) : fault(f) {
        cru[0xc0] = 0x50; // CPLL and GPLL normal, locked
        cru[0x44] = cru[0x64] = 0x400;
        cru[0x350] = cru[0x354] = cru[0x440] = 0xffff;
        cru[0x19c] = 0xffff;
        pmucru[0x120] = 0xffff;
        pmucru[0x80] = 1;
        pmu[0xa0] = pmu[0x98] = 0x80;
        pmu[0x50] = pmu[0x60] = pmu[0x68] = 0x10;
        vop[4] = 0x40158023;
        vop[0xc00] = 0x80000000;
        vop[0xac] = 0x20; // stale vblank must not satisfy a frame wait
        h[2] = 0xa0;
        h[3] = 0xc1;
        h[6] = 0xf3;
        h[0x3004] = 2;
        h[0x108] = 2; // stale PHY DONE
    }
    uint64_t now_us() const { return freeze ? 0 : now; }
    void delay_us(uint32_t n) {
        now += n;
        CHECK(now < (hpd_at || !(h[0x3004] & 2) ? 1300000u : 300000u));
        if (hpd_at && now >= hpd_at) h[0x3004] |= 2;
        if (!started || now < next_frame) return;
        next_frame += 16667;
        // FS_FIELD can arrive while the enable commit is still pending.
        if (fetched && fault == Fault::LateLatch && !early_frame)
            early_frame = true;
        else if (fault != Fault::StuckCfg && !(fetched && fault == Fault::StuckEnable))
            vop[0] &= ~1u;
        if (fault != Fault::NoFrame) vop[0xac] |= 0x20;
        if (fetched && fault == Fault::Underflow) vop[0xac] |= 0x10;
        if (phy_words == 18 && fault == Fault::Drop) h[0x3004] &= ~2u;
    }
    const char *run() { return bring_up(cru, pmucru, pmu, vop, tx, *this); }
    void expect_failure(const char *text) {
        const char *reason = run();
        CHECK(reason && std::strstr(reason, text));
        CHECK(!started && !(vop[0x1c10] & 1));
        if (fetched) CHECK(!(h[0x3000] & 8));
    }
};

uint32_t Region::rd32(uint32_t off) const {
    if (words == m.v || words == m.h) {
        CHECK(!m.pmu[0x98] && !m.pmu[0x60] && !m.pmu[0x68]);
        CHECK(!(m.cru[0x440] & 0xc07f));
    }
    return (*this)[off];
}

void Region::wr32(uint32_t off, uint32_t data) const {
    auto &reg = (*this)[off];
    if (words == m.c || words == m.p || words == m.pm) {
        reg = words == m.p && off == 0x48 ? data : apply_hiword(reg, data);
        if (words == m.pm && off == 0xa0 && m.fault != Fault::Power) m.pmu[0x98] = reg;
        if (words == m.pm && off == 0x50) {
            CHECK(!m.pmu[0x98]);
            if (m.fault != Fault::Ack) m.pmu[0x60] = reg;
            if (m.fault != Fault::Idle) m.pmu[0x68] = reg;
        }
        if (words == m.p && off == 0x44) {
            CHECK(!(m.pmucru[0x80] & 4));
            if (!(reg & 0x2000) && m.fault != Fault::Pll) reg |= 0x400;
        }
        return;
    }
    m.touched = true;
    if (words == m.v) {
        CHECK(off < 0x3000); // MMUs never written
        if (off == 0xa4 && m.fault != Fault::StaleFrame) m.vop[0xac] &= ~(data & (data >> 16));
        if (off == 0xc00 && data == 15) {
            m.started = true;
            m.next_frame = m.now + 16667;
        }
        if (off == 0xc00 && data == 0x80000000) {
            m.started = false;
            m.vop[0xac] |= 0x40;
        }
        if (off == 0x1c14 && m.fault == Fault::Geometry) return;
        if (off == 0x1c10 && (data & 1)) {
            CHECK(m.vop[0x1c14] == 0xef800000 && m.vop[0x1c1c] == 1920);
            CHECK(m.vop[0x1c20] == 0x0437077f && m.vop[0x1c24] == 0x0437077f);
            CHECK(!(m.vop[0] & 1));
            m.fetched = true;
        }
        reg = data;
        return;
    }
    CHECK(data <= 255);
    if (off == 4 * 0x10e1) CHECK(((m.h[0] << 8) | m.h[1]) >= 0x200a && !m.phy_words);
    if (off == 4 * 0x108) {
        reg &= ~data;
        return;
    }
    reg = data;
    if (off == 4 * 0x3000) {
        if ((data & 0x18) == 8 && m.fault != Fault::NoLock)
            m.h[0x3004] |= 1;
        else
            m.h[0x3004] &= ~1u;
    }
    if (off == 4 * 0x3026) {
        constexpr unsigned commands[] = {0x060051, 0x150002, 0x100000, 0x130000, 0x170006,
                                         0x190004, 0x09802b, 0x0e0209, 0x058000};
        CHECK(m.h[0x108] == 0 && m.h[0x3020] == 0x69 && data == 0x10);
        CHECK((m.h[0x3000] & 0x3b) == 0x32);
        CHECK((m.h[0x3021] << 16 | m.h[0x3022] << 8 | m.h[0x3023]) == commands[m.phy_words % 9]);
        ++m.phy_words;
        if (m.fault != Fault::NoDone) m.h[0x108] = m.fault == Fault::Nack ? 3 : 2;
    }
}

void scanout() {
    Machine m;
    CHECK(!m.run());
    CHECK(m.fetched && m.started && m.phy_words == 18 && m.now >= 4 * 16667);
    CHECK(m.pmucru[0x40] == 0x4063 && m.pmucru[0x44] == 0x1501 && m.pmucru[0x80] == 5);
    CHECK(m.cru[0x19c] == 0xf300 && m.pmucru[0x120] == 0xff7f);
    CHECK(m.cru[0x350] == 0xf8b8 && m.cru[0x354] == 0xffe7 && m.cru[0x440] == 0x3f80);
    CHECK(m.vop[0x28] == 2 && m.vop[0x30] == 0x10000030);
    CHECK(m.vop[0xc48] == (2200u << 16 | 44) && m.vop[0xc50] == (1125u << 16 | 5));
    CHECK(m.vop[0xc4c] == (192u << 16 | 2112) && m.vop[0xc54] == (43u << 16 | 1123));
    CHECK(m.vop[0xc30] == (1001u << 16 | 44) && m.vop[0x6e0] == 42u << 24);
    CHECK(m.vop[0x608] == 0x885 && (m.vop[0x604] & 7) == 3 && m.vop[0x1c10] == 1);
    constexpr unsigned composer[] = {0x78, 0x80, 7, 0x18, 1, 0x38, 4, 45, 88, 0, 44, 0, 2, 5};
    for (unsigned i = 0; i < 14; ++i)
        CHECK(m.h[0x1000 + i] == composer[i]);
    CHECK(m.h[0x101c] == 16 && m.h[0x804] == 0x47 && m.h[0x200] == 1 && m.h[0x4001] == 0x6c);
    CHECK(m.h[0x4102] == 0x1b && m.h[0x4103] == 0x7c && m.h[0x4119] == 0x20);

    // rock3a_hdmi_hz=50: 1080p50 (VIC 31), only the horizontal front porch and line length change
    select_hdmi_refresh(50u);
    Machine p50;
    CHECK(!p50.run());
    CHECK(p50.vop[0xc48] == (2640u << 16 | 44) && p50.vop[0xc4c] == (192u << 16 | 2112));
    CHECK(p50.h[0x1003] == 0xd0 && p50.h[0x1004] == 2 && p50.h[0x1008] == 0x10 && p50.h[0x1009] == 2);
    CHECK(p50.h[0x101c] == 31 && p50.h[0x100a] == 44 && p50.h[0x1007] == 45);
    select_hdmi_refresh(60u);

    Machine late(Fault::LateLatch);
    CHECK(!late.run() && late.early_frame && late.started);

    Machine inherited;
    inherited.h[0] = 0x20;
    inherited.h[1] = 0x0a;
    inherited.h[0x10e1] = 1; // previous HDMI 2.0 mode left scrambling enabled
    CHECK(!inherited.run() && inherited.h[0x10e1] == 0);
}

void failures() {
    struct Case {
        Fault fault;
        const char *error;
    };
    constexpr Case cases[] = {{Fault::Power, "power timeout"}, {Fault::Ack, "ack timeout"},
                              {Fault::Idle, "bus idle"},       {Fault::Pll, "HPLL"},
                              {Fault::Geometry, "VP0"},        {Fault::StuckCfg, "VP0"},
                              {Fault::StuckEnable, "VP0"},     {Fault::NoFrame, "VP0"},
                              {Fault::StaleFrame, "VP0"},      {Fault::Underflow, "VP0"},
                              {Fault::Nack, "I2C error"},      {Fault::NoDone, "I2C timeout"},
                              {Fault::NoLock, "lock timeout"}, {Fault::Drop, "link lost"}};
    for (auto c : cases) {
        Machine m(c.fault);
        m.freeze = true;
        m.expect_failure(c.error);
        if (c.fault == Fault::Geometry || c.fault == Fault::StuckCfg) CHECK(!m.fetched);
        if (c.fault == Fault::Nack || c.fault == Fault::NoDone) CHECK(m.phy_words == 1);
    }
    constexpr uint32_t bad_offsets[] = {4, 0x28, 0x1100, 0x1ea0, 0x3e04, 0x3f04, 0x3f14};
    for (auto off : bad_offsets) {
        Machine m;
        m.vop[off] = 1;
        m.expect_failure("VOP2");
        CHECK(!m.touched);
    }
    Machine late_sink;
    late_sink.h[0x3004] = 0;
    late_sink.hpd_at = 350000u;
    CHECK(!late_sink.run() && late_sink.started && late_sink.now >= late_sink.hpd_at);
    Machine no_sink;
    no_sink.h[0x3004] = 0;
    no_sink.expect_failure("HPD");
    CHECK(!no_sink.touched && no_sink.pmucru[0x40] == 0);
    CHECK(no_sink.now >= 1000000u && no_sink.now < 1100000u);
    Machine shared;
    shared.cru[0x18c] = 2 << 6;
    shared.expect_failure("HPLL");
    CHECK(!shared.touched && shared.pmucru[0x40] == 0);
    Machine bad_phy;
    bad_phy.h[6] = 0xff;
    bad_phy.expect_failure("unsupported");
    CHECK(!bad_phy.touched);
}
} // namespace

int main(int argc, char **argv) {
    if (argc == 1) {
        std::puts("layout scanout failures");
        return 0;
    }
    if (argc != 2) return 2;
    if (!std::strcmp(argv[1], "layout"))
        layout();
    else if (!std::strcmp(argv[1], "scanout"))
        scanout();
    else if (!std::strcmp(argv[1], "failures"))
        failures();
    else
        return 2;
    return 0;
}
