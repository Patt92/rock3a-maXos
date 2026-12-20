/* Hardware-free, independent register and packet vectors for ROCK 3A GMAC1. */
#include "rock3a/eth_dwmac_rk3568.hpp"
#include "eth_tx.hpp"
#include <cstdio>

using namespace ravyn::rk3568_eth;

#define CHECK(expr)                                                                                          \
    do {                                                                                                     \
        if (!(expr)) {                                                                                       \
            std::fprintf(stderr, "%d: %s\n", __LINE__, #expr);                                               \
            return 1;                                                                                        \
        }                                                                                                    \
    } while (0)

int main() {
    // Counter lines: every 10 s for the first 3 minutes (DHCP), then every minute.
    CHECK(stats_interval_us(0) == 10000000ULL && stats_interval_us(179999999ULL) == 10000000ULL);
    CHECK(stats_interval_us(180000000ULL) == 60000000ULL);
    CHECK(kMmcCntrl == 0x700 && kMmcTxFramesGb == 0x718 && kMmcRxFramesGb == 0x780 && kMmcRxCrcErr == 0x794 &&
          kMmcRxUnicastG == 0x7c4 && kMmcRxFifoOverflow == 0x7d4 && kMmcTxFramesG == 0x768);
    // GPIO3_B0 shares the register with other consumers. Never write GPIO3_C1 (PCIe reset).
    CHECK(kPhyResetPin.bank == 3 && kPhyResetPin.pin == 8 && kPhyResetPin.func == 0);
    CHECK(gpio_v2_id(0x01000c2b) && !gpio_v2_id(0) && !gpio_v2_id(0xffffffff));
    CHECK(gpio_low_bit(8, false) == 0x01000000 && gpio_low_bit(8, true) == 0x01000100);
    CHECK(iomux_reg(3, 8) == 0x48 && iomux_val(8, 0) == 0x000f0000);
    CHECK(pull_reg(3, 8) == 0xa4 && pull_none_val(8) == 0x00030000);
    CHECK(kGmac1RouteM1 == 0x01000100 && grf_con1_intf_sel(kPhyIntfSelRgmii) == 0x00700010);
    CHECK(grf_con1_rgmii() == 0x00830003 && grf_con0_delays(0, 0) == 0x7f7f0000);
    uint32_t bank3 = 0, bank4 = 0;
    for (const PinCfg &p : kGmac1Pins) {
        CHECK((p.bank == 3 || p.bank == 4) && p.pin < 32 && p.func == 3);
        uint32_t &pins = p.bank == 3 ? bank3 : bank4;
        CHECK(!(pins & (1u << p.pin)));
        pins |= 1u << p.pin;
        if (p.bank == 3 || p.pin == 4 || p.pin == 5)
            CHECK(p.drive == 2);
        else
            CHECK(p.drive == (p.pin == 0 ? 1 : -1));
    }
    CHECK(bank3 == 0xc0000000 && bank4 == 0x2c3ff);
    CHECK(iomux_reg(4, 17) == 0x70 && iomux_val(17, 3) == 0x00f00030);
    CHECK(drive_reg(3, 31) == 0x2bc && drive_val(31, 2) == 0xff000700);
    CHECK(kCruSoftRst14 == 0x438 && wm16(kSrstGmac1, kSrstGmac1) == 0x10001000);
    CHECK(cru_ungate(kGate16Bits) == 0x50000 && cru_ungate(kGate17Bits) == 0x180000);
    CHECK(cru_ungate(kGate31Bits) == 0x400000 && kCruClkSel33 == 0x184);
    CHECK(mdio_cmd(0, 26, false) == 0x001a050d && mdio_cmd(0, 31, true) == 0x001f0505);
    CHECK(anar(0x23) == 0x141 && anar(0x27) == 0x1e1 && kAdvertise1000Full == 0x200);
    CHECK(rtl8211f_id(0x001cc916) && rtl8211f_id(0x001cc878) && !rtl8211f_id(0x001cc915));

    struct Mode {
        int status;
        uint32_t speed, clock, config;
    };
    constexpr Mode modes[] = {{0x0000, 10, 0x00370024, 0x68203},
                              {0x0010, 100, 0x00370034, 0x6c203},
                              {0x0828, 1000, 0x00370004, 0x62203}};
    // A previous link can still be visible while BMCR.ANRESTART is set. BMSR.LSTATUS
    // latches low even when the link comes back before the next poll.
    auto sample = [](bool was_up, int bmcr, int first, int current, int physr) {
        bool latched = true;
        return read_phy_status(was_up, [&](uint32_t reg) {
            if (reg == 0) return bmcr;
            if (reg == 26) return physr;
            if (reg != 1) return -1;
            if (!latched) return current;
            latched = false;
            return first;
        });
    };
    LinkState state{false, 1000, true, false};
    uint32_t sel = 0, config = 0;
    const auto restarting = link_step(state, sample(false, 0x1200, 0x792d, 0x792d, 0x28));
    CHECK(!restarting.state.up && !restarting.state.mdio_fault);
    CHECK(!restarting.config && !restarting.clock_sel);
    CHECK(!link_step(state, {0x1000, 4, 0x28}).state.up); // link bit alone, AN not complete
    for (const auto &m : modes) {
        auto step = link_step(state, {0x1000, 0x792d, m.status});
        CHECK(step.changed && step.state.up && !step.state.mdio_fault && step.state.speed_mbps == m.speed);
        CHECK(step.config == m.config && step.clock_sel == m.clock);
        state = step.state;
        CHECK(!link_step(state, {0x1000, 0x792d, m.status}).changed);
        CHECK(rgmii_speed_sel(state.speed_mbps, sel) && cru_clksel33(sel) == m.clock);
        CHECK(mac_config(state.speed_mbps, state.full_duplex, false, config) && config == (m.config & ~3u));
        CHECK(mac_config(state.speed_mbps, state.full_duplex, true, config) && config == m.config);
    }
    const auto lost = link_step(state, sample(true, 0x1000, 0x7929, 0x792d, 0x18));
    CHECK(lost.changed && !lost.state.up && !lost.state.mdio_fault);
    const auto back = link_step(lost.state, sample(false, 0x1000, 0x7929, 0x792d, 0x18));
    CHECK(back.changed && back.state.up && back.state.speed_mbps == 100 && back.state.full_duplex);
    CHECK(!link_step(state, {0x1200, 0x792d, 0x28}).state.up);
    CHECK(!link_step(state, {0x9000, 0x792d, 0x28}).state.up);
    CHECK(!link_step(state, {0, 0x792d, 0x28}).state.up);
    constexpr int bad_reads[] = {-1, 0xffff};
    for (int bad : bad_reads) {
        CHECK(link_step(state, sample(true, bad, 0x792d, 0x792d, 0x28)).state.mdio_fault);
        CHECK(link_step(lost.state, sample(false, 0x1000, bad, 0x792d, 0x28)).state.mdio_fault);
        CHECK(link_step(lost.state, sample(false, 0x1000, 0x7929, bad, 0x28)).state.mdio_fault);
    }
    CHECK(!rgmii_speed_sel(2500, sel) && !mac_config(2500, true, true, config));
    constexpr int faults[] = {-1, 0xffff, 0x30, 0x210};
    for (int bad : faults) {
        auto fault = link_step(state, {0x1000, 0x24, bad});
        CHECK(fault.changed && !fault.state.up && fault.state.mdio_fault);
        CHECK(!link_step(fault.state, {0x1000, 0x24, bad}).changed);
        CHECK(link_step(fault.state, {0x1000, 0x24, 0x28}).state.up);
    }
    CHECK(link_step(state, {0x1000, -1, 0}).state.mdio_fault);
    CHECK(!link_step(state, {0x1000, 0xffff, 0}).state.up);
    const auto down = link_step(state, {0x1000, 0x20, -1});
    CHECK(!down.state.up && !down.state.mdio_fault);

    CHECK(dma_sys_bus_mode(0x1801) == 0x0408400e);
    CHECK(dma_tx_ctrl(1) == 0x00080010 && dma_rx_ctrl(1, kBufBytes) == 0x00081000);
    const auto fifo = fifo_sizes((5u << 6) | 6u);
    CHECK(fifo.rx_bytes == 8192 && fifo.tx_bytes == 4096);
    CHECK(mtl_tx_op(0, fifo.tx_bytes, config) && config == 0x000f000a);
    CHECK(mtl_rx_op(0x80, fifo.rx_bytes, config) && config == 0x01f00060);
    CHECK(!mtl_tx_op(0, 1024, config) && !mtl_rx_op(0, 2049, config));
    CHECK(!mtl_tx_op(0, 131328, config) && !mtl_rx_op(0, fifo_sizes(0xffffffff).rx_bytes, config));
    CHECK(dma32_range(0xfffff000ULL, 4096) && !dma32_range(0xfffff000ULL, 4097));
    CHECK(!dma32_range(0, 1) && !dma32_range(1, 0) && !dma32_range(1, UINT64_MAX));
    CHECK(!dma32_range(0x100000000ULL, 1) && !dma32_range(UINT64_MAX, 2));
    CHECK(ring_addr(0x12340000, kRxRing) == 0x12341000);
    CHECK(ravyn::eth_tx::ring_avail(kTxRing - 1, 0, kTxRing) == 0);
    CHECK(ravyn::eth_tx::ring_avail(0, kTxRing - 1, kTxRing) == kTxRing - 2);
    const auto rx = rx_arm(0x400000);
    CHECK(rx.d0 == 0x400000 && !rx.d1 && !rx.d2 && rx.d3 == 0x81000000);
    CHECK(classify_rx(rx.d3).kind == RxKind::NotReady);
    const auto tx = tx_frame(0x800000, 1518);
    CHECK(tx.d0 == 0x800000 && !tx.d1 && tx.d2 == 1518 && tx.d3 == 0xb00005ee);
    CHECK(classify_tx(tx.d3) == TxKind::Pending && classify_tx(0x10000000) == TxKind::Done);
    CHECK(classify_tx(0x10008000) == TxKind::DoneError && classify_tx(0) == TxKind::DoneError);
    CHECK(classify_rx(0x30008040).kind == RxKind::Error && classify_rx(0x70000040).kind == RxKind::Fragment);
    CHECK(classify_rx(0x10000040).kind == RxKind::Fragment &&
          classify_rx(0x20000040).kind == RxKind::Fragment);
    for (uint32_t len = 0; len < 0x8000; ++len) {
        const auto result = classify_rx(0x30000000 | len);
        const bool valid = len >= 64 && len <= 1522;
        CHECK(result.kind == (valid ? RxKind::Frame : RxKind::Error));
        CHECK(result.len == (valid ? len - 4 : 0));
    }

    constexpr uint8_t mac[6] = {0x02, 0x11, 0x22, 0x33, 0x44, 0x55};
    constexpr uint8_t multicast[6] = {1}, zero[6] = {};
    CHECK(valid_lladdr(6, 18, mac) && !valid_lladdr(8, 18, mac) && !valid_lladdr(6, 2, mac));
    CHECK(!mac_usable(multicast) && !mac_usable(zero));
    CHECK(mac_addr_high(mac) == 0x80005544 && mac_addr_low(mac) == 0x33221102);
    constexpr uint8_t serial[] = "0123456789abcdef", blank[] = "00000000", embedded[] = "a\0b";
    uint8_t derived[6]{};
    CHECK(fdt_string_len(serial, sizeof serial) == 16 && !fdt_string_len(serial, 16));
    CHECK(!fdt_string_len(embedded, sizeof embedded) && !fdt_string_len(nullptr, 1));
    CHECK(!derive_mac(nullptr, 1, derived) && !derive_mac(blank, 8, derived));
    CHECK(derive_mac(serial, 16, derived) && mac_usable(derived));
    CHECK(mac_addr_low(derived) == 0x2a512dea && mac_addr_high(derived) == 0x800099cc);
    return 0;
}
