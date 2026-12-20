// Host driver for malum-kext/rock3a/usb_rk3568.hpp (run by tests/test_rock3a.py).
#include "rock3a/usb_rk3568.hpp"

#include <cstdio>
#include <cstring>

using namespace ravyn::rk3568_usb;

#define CHECK(cond)                                                                                          \
    do {                                                                                                     \
        if (!(cond)) {                                                                                       \
            std::printf("FAIL %s:%d %s\n", __FILE__, __LINE__, #cond);                                       \
            return 1;                                                                                        \
        }                                                                                                    \
    } while (0)

namespace {

int masked_writes() {
    CHECK(clear_bits((1u << 8) | (1u << 9)) == 0x03000000u);
    CHECK(gpio_out_high(5u) == 0x00200020u); /* GPIO0_A5: vcc5v0_usb_otg */
    CHECK(gpio_out_high(6u) == 0x00400040u); /* GPIO0_A6: vcc5v0_usb_host */
    CHECK(iomux_gpio(5u) == 0x00f00000u);    /* GPIO0A_IOMUX_H bits 7:4 = 0 */
    CHECK(iomux_gpio(6u) == 0x0f000000u);    /* bits 11:8 = 0 */
    CHECK(iomux_h_pin(4u) && iomux_h_pin(7u) && !iomux_h_pin(3u) && !iomux_h_pin(8u));
    CHECK(phy_sus(0x000u) == 0x01ff0000u);
    CHECK(phy_sus(0x1d2u) == 0x01ff01d2u);
    CHECK(phy_sus(0xfffu) == 0x01ff01ffu); /* never spills past bit 8 */
    CHECK(u3_port_disable() == 0xffff0181u);
    return 0;
}

int register_offsets() {
    CHECK(kCruClkGateCon10 == 0x328u);
    CHECK(kCruSoftRstCon9 == 0x424u);
    CHECK(kPmuClkGateCon1 == 0x184u && kPmuClkGateCon2 == 0x188u && kPmuClkSelCon8 == 0x120u);
    /* softrst.c: id / 16 selects the register, id % 16 the bit. SRST_USB3OTG0 = 148, OTG1 = 149. */
    CHECK(148u / 16u == 9u && kControllers[0].reset_bit == 1u << (148u % 16u));
    CHECK(149u / 16u == 9u && kControllers[1].reset_bit == 1u << (149u % 16u));
    CHECK(kDwc3Gctl == 0xc110u && kDwc3Gusb2PhyCfg0 == 0xc200u && kDwc3Gusb3PipeCtl0 == 0xc2c0u);
    return 0;
}

int controller_table() {
    const Controller &otg = kControllers[0];
    const Controller &host = kControllers[1];
    CHECK(otg.base == 0xfcc00000ULL && host.base == 0xfd000000ULL);
    CHECK(otg.vbus_pin == 5u && host.vbus_pin == 6u);
    CHECK(otg.phy_sus_off == 0u && otg.phy_sus_on == 0u);
    CHECK(host.phy_sus_off == 4u && host.phy_sus_on == 0x1d2u);
    CHECK(otg.u3_port_off == 0x104u && host.u3_port_off == 0x144u);
    CHECK(otg.pipe_phy_grf == 0xfdc70000ULL && host.pipe_phy_grf == 0xfdc80000ULL);
    /* aclk/ref/suspend in CLKGATE_CON(10) plus aclk_pipe/pclk_pipe */
    CHECK(otg.clk_gate_bits == 0x0703u && host.clk_gate_bits == 0x7003u);
    CHECK((otg.clk_gate_bits & host.clk_gate_bits) == (kGateAclkPipe | kGatePclkPipe));
    return 0;
}

int superspeed_state() {
    CHECK(superspeed(0x1100u, 0x00u) == SuperSpeed::ready);
    CHECK(superspeed(0xabcd1100u, 0xffffffbfu) == SuperSpeed::ready); /* only bits 15:0 and bit 6 count */
    CHECK(superspeed(0x1100u, 0x40u) == SuperSpeed::stale);
    CHECK(superspeed(0x0181u, 0x00u) == SuperSpeed::off);
    CHECK(superspeed(0x0000u, 0x00u) == SuperSpeed::off);
    return 0;
}

int dwc3_values() {
    CHECK(dwc3_id(0x5533300au) && dwc3_id(0x33310000u));
    CHECK(!dwc3_id(0u) && !dwc3_id(0xffffffffu));
    CHECK(kPhyClock == 8u && clear_bits(kClockOff) == 0x00100000u);
    CHECK(gctl_host(0x00003000u) == 0x00001000u);
    CHECK(gctl_host(0x30c12004u) == 0x30c11004u); /* other bits kept */
    CHECK(gctl_host(0x00002000u) == 0x00001000u);
    /* SUSPHY and TRDTIM=9 in, PHYIF=16 bit, TRDTIM=5, ENBLSLPM out, unrelated bit 30 kept */
    CHECK(gusb2phycfg_host(0x40002440u) == 0x40001508u);
    CHECK(gusb2phycfg_host(gusb2phycfg_host(0u)) == gusb2phycfg_host(0u));
    CHECK((gusb2phycfg_host(0xffffffffu) & kU2PhyCfgSusPhy) == 0u);
    return 0;
}

int clocks_and_gpio() {
    CHECK(usbphy0_ref_gate(0u) == kGateClkRef24m);
    CHECK(usbphy0_ref_gate(1u) == kGateXinOsc0UsbPhy0);
    CHECK(usbphy0_ref_gate(0xfffeu) == kGateClkRef24m);
    CHECK(known_gpio_version(0x01000C2Bu) && known_gpio_version(0x0101157Cu) &&
          known_gpio_version(0x010219C8u));
    CHECK(!known_gpio_version(0u) && !known_gpio_version(0xffffffffu));
    return 0;
}

struct Case {
    const char *name;
    int (*fn)();
};
const Case kCases[] = {
    {"masked_writes", masked_writes},       {"register_offsets", register_offsets},
    {"controller_table", controller_table}, {"superspeed_state", superspeed_state},
    {"dwc3_values", dwc3_values},           {"clocks_and_gpio", clocks_and_gpio},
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
    std::printf("unknown case %s\n", argv[1]);
    return 2;
}
