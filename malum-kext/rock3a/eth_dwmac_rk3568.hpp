#pragma once
/* RK3568 GMAC1 (Synopsys DWC Ethernet QoS 4.20a, "dwmac4" layout) on the Radxa ROCK 3A, RGMII to an
 * RTL8211F PHY. Pure register values for eth_dwmac_rk3568.cpp and tests/rock3a_eth_driver.cpp.
 *
 * Sources (Linux master f9a8dc781b30, 2026-12-18, GPL-2.0; values only, no code copied):
 *   rk356x-base.dtsi        gmac1 @0xfe010000, grf @0xfdc60000, pmugrf @0xfdc20000, cru @0xfdd20000,
 *                           gpio3 @0xfe760000, snps,axi-config (blen 16/8/4, rd_osr 8, wr_osr 4),
 *                           snps,mixed-burst, one RX and one TX queue
 *   rk3568-rock-3a.dts      phy-mode "rgmii-id", clock_in_out "input" (125 MHz gmac1_clkin from the PHY),
 *                           gmac1m1_* pinctrl, PHY @0 on mdio1, reset GPIO3_B0 active low 20 ms/100 ms
 *   rk3568-pinctrl.dtsi     gmac1m1_* pins/functions/drive levels, eth_phy_rst
 *   pinctrl-rockchip.c      rk3568 iomux/drive/pull register math, GMAC1 M1 route (GRF 0x300 bit 8)
 *   dwmac-rk.c              rk3568 GRF_GMAC1_CON0/CON1, phy_intf_sel mask, RGMII_ID -> set_to_rgmii(0, 0)
 *   clk-rk3568.c, clk.h     CLKSEL_CON(33) GMAC1 muxes, CLKGATE_CON(16/17/31), HIWORD mask flags
 *   rk3568-cru.h, clk.h     SRST_A_GMAC1 = 236, SOFTRST_CON(14) bit 12 (HIWORD)
 *   gpio-rockchip.c         GPIO v2 register layout and write-mask scheme
 *   dwmac4.h, dwmac4_dma.h, dwmac4_descs.h, dwmac4_core.c, dwmac4_dma.c, dwmac4_lib.c, common.h,
 *   hwif.h, stmmac_mdio.c, include/linux/stmmac.h      MAC/MTL/DMA registers, descriptors, MDIO
 *   realtek/realtek_main.c  RTL8211F IDs, page select 0x1f, RGMII delay page 0xd08, PHYSR 0x1a
 * Every function below is deterministic so the host tests can check it.
 */

#include <stddef.h>
#include <stdint.h>

namespace ravyn::rk3568_eth {

/* ---- Physical blocks (rk356x-base.dtsi) ---- */
inline constexpr uint64_t kGmac1Pa = 0xfe010000ULL;
inline constexpr uint32_t kGmac1MapSize = 0x2000u; /* MAC 0x000..0x3ff, MTL 0xc00.., DMA 0x1000..0x11ff */
inline constexpr uint64_t kGrfPa = 0xfdc60000ULL;
inline constexpr uint32_t kGrfMapSize = 0x1000u;
inline constexpr uint64_t kPmuGrfPa = 0xfdc20000ULL;
inline constexpr uint32_t kPmuGrfMapSize = 0x1000u;
inline constexpr uint64_t kCruPa = 0xfdd20000ULL;
inline constexpr uint32_t kCruMapSize = 0x1000u;
inline constexpr uint64_t kGpio3Pa = 0xfe760000ULL;
inline constexpr uint32_t kGpio3MapSize = 0x100u;

/* Rockchip "hiword mask" registers: bits 31:16 enable the write of bits 15:0. */
constexpr uint32_t wm16(uint32_t value, uint32_t mask) noexcept {
    return ((mask & 0xffffu) << 16) | (value & mask & 0xffffu);
}

/* ---- GRF: RGMII mode and delay lines (dwmac-rk.c rk3568_ops, common.h PHY_INTF_SEL_RGMII = 1) ---- */
inline constexpr uint32_t kGrfGmac1Con0 = 0x0388u;
inline constexpr uint32_t kGrfGmac1Con1 = 0x038cu;
inline constexpr uint32_t kPhyIntfSelRgmii = 1u;

/* rk_encode_wm16(intf, GENMASK(6, 4)) written to gmac_grf_reg (GMAC1_CON1). */
constexpr uint32_t grf_con1_intf_sel(uint32_t intf) noexcept {
    return wm16(intf << 4, 0x0070u);
}
/* rk3568_set_to_rgmii(): MODE_RMII_RGMII (clear bit 7) | RXCLK_DLY_ENABLE (bit 1) | TXCLK_DLY_ENABLE (bit 0). */
constexpr uint32_t grf_con1_rgmii() noexcept {
    return wm16(0x0003u, 0x0083u);
}
/* CLK_RX_DL_CFG bits 14:8, CLK_TX_DL_CFG bits 6:0. "rgmii-id" passes 0/0: the PHY adds both 2 ns delays. */
constexpr uint32_t grf_con0_delays(uint32_t tx_delay, uint32_t rx_delay) noexcept {
    return wm16(((rx_delay & 0x7fu) << 8) | (tx_delay & 0x7fu), 0x7f7fu);
}

/* ---- GRF pin control (pinctrl-rockchip.c, RK3568 banks 1..4 live in the GRF) ---- */
inline constexpr uint32_t kGrfIofuncSel0 = 0x0300u;
/* RK_MUXROUTE_GRF(4, RK_PA7, 3, 0x0300, WRITE_MASK_VAL(8, 8, 1)): GMAC1 IO mux M1. */
inline constexpr uint32_t kGmac1RouteM1 = (1u << 8) | (1u << 24);

struct PinCfg {
    uint8_t bank; /* 1..4 (bank 0 is in the PMU GRF and is not used here) */
    uint8_t pin;  /* 0..31: RK_PA0 = 0 .. RK_PD7 = 31 */
    uint8_t func; /* iomux function */
    int8_t drive; /* drive-strength level, -1 = leave as is (pcfg_pull_none) */
};

/* rk3568-rock-3a.dts pinctrl-0 of &gmac1 (gmac1m1_miim, _tx_bus2, _rx_bus2, _rgmii_clk, _clkinout,
 * _rgmii_bus), every pin bias-disable. */
inline constexpr PinCfg kGmac1Pins[] = {
    {4, 14, 3, -1}, /* gmac1_mdcm1     RK_PB6 */
    {4, 15, 3, -1}, /* gmac1_mdiom1    RK_PB7 */
    {4, 4, 3, 2},   /* gmac1_txd0m1    RK_PA4 */
    {4, 5, 3, 2},   /* gmac1_txd1m1    RK_PA5 */
    {4, 6, 3, -1},  /* gmac1_txenm1    RK_PA6 */
    {4, 7, 3, -1},  /* gmac1_rxd0m1    RK_PA7 */
    {4, 8, 3, -1},  /* gmac1_rxd1m1    RK_PB0 */
    {4, 9, 3, -1},  /* gmac1_rxdvcrsm1 RK_PB1 */
    {4, 3, 3, -1},  /* gmac1_rxclkm1   RK_PA3 */
    {4, 0, 3, 1},   /* gmac1_txclkm1   RK_PA0 */
    {4, 17, 3, -1}, /* gmac1_mclkinoutm1 RK_PC1: 125 MHz from the PHY CLKOUT */
    {4, 1, 3, -1},  /* gmac1_rxd2m1    RK_PA1 */
    {4, 2, 3, -1},  /* gmac1_rxd3m1    RK_PA2 */
    {3, 30, 3, 2},  /* gmac1_txd2m1    RK_PD6 */
    {3, 31, 3, 2},  /* gmac1_txd3m1    RK_PD7 */
};
/* eth_phy_rst: <3 RK_PB0 RK_FUNC_GPIO &pcfg_pull_none> */
inline constexpr PinCfg kPhyResetPin = {3, 8, 0, -1};

/* IOMUX_WIDTH_4BIT banks: 8 bytes per 8 pins, banks 1..4 consecutive from grf_mux_offset 0. */
constexpr uint32_t iomux_reg(uint32_t bank, uint32_t pin) noexcept {
    return (bank - 1u) * 0x20u + (pin / 8u) * 8u + ((pin % 8u) >= 4u ? 4u : 0u);
}
constexpr uint32_t iomux_val(uint32_t pin, uint32_t func) noexcept {
    const uint32_t bit = (pin % 4u) * 4u;
    return (0xfu << (bit + 16u)) | ((func & 0xfu) << bit);
}
/* rk3568_calc_drv_reg_and_bit: RK3568_DRV_GRF_OFFSET 0x200, stride 0x40, 2 pins x 8 bits per register;
 * rockchip_set_drv() for RK3568 writes (1 << (strength + 1)) - 1. */
constexpr uint32_t drive_reg(uint32_t bank, uint32_t pin) noexcept {
    return 0x200u + (bank - 1u) * 0x40u + (pin / 2u) * 4u;
}
constexpr uint32_t drive_val(uint32_t pin, uint32_t level) noexcept {
    const uint32_t bit = (pin % 2u) * 8u;
    return (0xffu << (bit + 16u)) | ((((1u << (level + 1u)) - 1u) & 0xffu) << bit);
}
/* rk3568_calc_pull_reg_and_bit: RK3568_PULL_GRF_OFFSET 0x80, stride 0x10, 8 pins x 2 bits; bias-disable is
 * index 0 of rockchip_pull_list[0] (pull_type 0 for banks 1..4). */
constexpr uint32_t pull_reg(uint32_t bank, uint32_t pin) noexcept {
    return 0x80u + (bank - 1u) * 0x10u + (pin / 8u) * 4u;
}
constexpr uint32_t pull_none_val(uint32_t pin) noexcept {
    return 3u << ((pin % 8u) * 2u + 16u);
}

/* ---- PMU GRF I/O voltage select (io-domain.c), logged only ---- */
inline constexpr uint32_t kPmuGrfIoVsel0 = 0x0140u;
inline constexpr uint32_t kPmuGrfIoVsel1 = 0x0144u;

/* ---- GPIO v2 (gpio-rockchip.c gpio_regs_v2) ---- */
inline constexpr uint32_t kGpioSwportDrL = 0x00u;  /* pins 0..15 */
inline constexpr uint32_t kGpioSwportDdrL = 0x08u; /* pins 0..15 */
inline constexpr uint32_t kGpioVersionId = 0x78u;
constexpr bool gpio_v2_id(uint32_t id) noexcept {
    return id == 0x01000C2Bu || id == 0x0101157Cu || id == 0x010219C8u; /* GPIO_TYPE_V2, _V2_1, _V2_2 */
}
/* rockchip_gpio_writel_bit() for pins 0..15. */
constexpr uint32_t gpio_low_bit(uint32_t pin, bool value) noexcept {
    return (1u << (pin + 16u)) | (value ? (1u << pin) : 0u);
}
inline constexpr uint32_t kPhyResetAssertMs = 20u;    /* reset-assert-us = <20000> */
inline constexpr uint32_t kPhyResetDeassertMs = 100u; /* reset-deassert-us = <100000> */

/* ---- CRU (clk-rk3568.c, clk.h RK3568_CLKSEL_CON(x) = 0x100 + 4x, CLKGATE_CON(x) = 0x300 + 4x) ---- */
inline constexpr uint32_t kCruSoftRst14 = 0x400u + 14u * 4u;
inline constexpr uint32_t kSrstGmac1 = 1u << 12;
inline constexpr uint32_t kCruClkSel33 = 0x100u + 33u * 4u;
inline constexpr uint32_t kCruGate16 = 0x300u + 16u * 4u; /* bit 0 aclk_usb, bit 2 pclk_usb */
inline constexpr uint32_t kCruGate17 = 0x300u + 17u * 4u; /* bit 3 aclk_gmac1, bit 4 pclk_gmac1 */
inline constexpr uint32_t kCruGate31 = 0x300u + 31u * 4u; /* bit 6 pclk_gpio3 */
/* GFLAGS = HIWORD_MASK | SET_TO_DISABLE: writing 0 under the mask opens the gate. */
constexpr uint32_t cru_ungate(uint32_t bits) noexcept {
    return wm16(0u, bits);
}
inline constexpr uint32_t kGate16Bits = (1u << 0) | (1u << 2);
inline constexpr uint32_t kGate17Bits = (1u << 3) | (1u << 4);
inline constexpr uint32_t kGate31Bits = 1u << 6;

/* mux_gmac1_rgmii_speed_p = {clk_gmac1, clk_gmac1, clk_gmac1_tx_div50, clk_gmac1_tx_div5}; dwmac-rk.c
 * rgmii_clock() asks for 125 MHz / 25 MHz / 2.5 MHz from the 125 MHz clk_gmac1. */
constexpr bool rgmii_speed_sel(uint32_t speed_mbps, uint32_t &sel) noexcept {
    switch (speed_mbps) {
    case 1000u:
        sel = 0u;
        return true;
    case 100u:
        sel = 3u;
        return true;
    case 10u:
        sel = 2u;
        return true;
    default:
        return false;
    }
}
/* CLKSEL_CON(33): bits 1:0 clk_gmac1_rx_tx = rgmii_speed (0), bit 2 clk_gmac1 = gmac1_clkin (1, the DT's
 * assigned parent for clock_in_out "input"), bits 5:4 rgmii_speed divider. Bit 3 (RMII) is not touched. */
constexpr uint32_t cru_clksel33(uint32_t rgmii_sel) noexcept {
    return wm16((1u << 2) | ((rgmii_sel & 3u) << 4), 0x0037u);
}

/* ---- DWMAC4 MAC (dwmac4.h, hwif.h) ---- */
inline constexpr uint32_t kMacConfig = 0x000u;
inline constexpr uint32_t kMacPacketFilter = 0x008u;
inline constexpr uint32_t kMacQ0TxFlowCtrl = 0x070u;
inline constexpr uint32_t kMacRxFlowCtrl = 0x090u;
inline constexpr uint32_t kMacRxqCtrl0 = 0x0a0u;
inline constexpr uint32_t kMacIntEn = 0x0b4u;
inline constexpr uint32_t kMacVersion = 0x110u; /* GMAC4_VERSION */
inline constexpr uint32_t kMacHwFeature0 = 0x11cu;
inline constexpr uint32_t kMacHwFeature1 = 0x120u;
inline constexpr uint32_t kMdioAddr = 0x200u;
inline constexpr uint32_t kMdioData = 0x204u;
inline constexpr uint32_t kMacAddr0High = 0x300u;
inline constexpr uint32_t kMacAddr0Low = 0x304u;

inline constexpr uint32_t kCfgRe = 1u << 0;
inline constexpr uint32_t kCfgTe = 1u << 1;
inline constexpr uint32_t kCfgDcrs = 1u << 9;
inline constexpr uint32_t kCfgDm = 1u << 13;
inline constexpr uint32_t kCfgFes = 1u << 14;
inline constexpr uint32_t kCfgPs = 1u << 15;
inline constexpr uint32_t kCfgJd = 1u << 17;
inline constexpr uint32_t kCfgBe = 1u << 18;
/* GMAC_CORE_INIT without JE: RX buffers are 2 KiB and frames must not span descriptors. With JE clear the
 * receive watchdog cuts anything over 2048 bytes. */
inline constexpr uint32_t kCfgCoreInit = kCfgJd | kCfgPs | kCfgBe | kCfgDcrs;

/* dwmac4_setup(): speed10 = PS, speed100 = FES | PS, speed1000 = 0, duplex = DM. */
constexpr bool mac_config(uint32_t speed_mbps, bool full_duplex, bool enable, uint32_t &out) noexcept {
    uint32_t v = kCfgCoreInit & ~(kCfgFes | kCfgPs);
    switch (speed_mbps) {
    case 1000u:
        break;
    case 100u:
        v |= kCfgFes | kCfgPs;
        break;
    case 10u:
        v |= kCfgPs;
        break;
    default:
        return false;
    }
    if (full_duplex) v |= kCfgDm;
    if (enable) v |= kCfgRe | kCfgTe;
    out = v;
    return true;
}

inline constexpr uint32_t kFilterPr = 1u << 0; /* promiscuous */
inline constexpr uint32_t kFilterPm = 1u << 4; /* pass all multicast */
constexpr uint32_t packet_filter(bool promisc) noexcept {
    return kFilterPm | (promisc ? kFilterPr : 0u);
}

/* dwmac4_rx_queue_enable(): RX queue 0 in DCB mode (stmmac_platform.c: queue 0 always MTL_QUEUE_DCB). */
constexpr uint32_t rxq_ctrl0_enable_q0(uint32_t old) noexcept {
    return (old & ~3u) | 2u;
}

/* stmmac_dwmac4_set_mac_addr(): AE (bit 31) | DCS = channel 0 | addr[5:4]; low = addr[3:0]. */
constexpr uint32_t mac_addr_high(const uint8_t (&mac)[6]) noexcept {
    return (1u << 31) | (static_cast<uint32_t>(mac[5]) << 8) | mac[4];
}
constexpr uint32_t mac_addr_low(const uint8_t (&mac)[6]) noexcept {
    return (static_cast<uint32_t>(mac[3]) << 24) | (static_cast<uint32_t>(mac[2]) << 16) |
           (static_cast<uint32_t>(mac[1]) << 8) | mac[0];
}

constexpr bool snpsver_supported(uint32_t version) noexcept {
    const uint32_t snps = version & 0xffu; /* DWMAC_SNPSVER */
    return snps >= 0x40u && snps <= 0x52u; /* DWMAC_CORE_4_00 .. DWMAC_CORE_5_20 */
}

/* ---- MDIO (dwmac4_setup mii masks, stmmac_mdio.c, include/linux/stmmac.h) ---- */
inline constexpr uint32_t kMdioBusy = 1u << 0;     /* MII_ADDR_GBUSY */
inline constexpr uint32_t kMdioGocWrite = 1u << 2; /* MII_GMAC4_WRITE */
inline constexpr uint32_t kMdioGocRead = 3u << 2;  /* MII_GMAC4_READ */
/* CR (bits 11:8). Linux picks it from the "stmmaceth" clock rate (125 MHz -> STMMAC_CSR_100_150M, /62),
 * but which clock feeds clk_csr_i on RK3568 is not documented there. STMMAC_CSR_250_300M (/124) keeps MDC
 * at or below the 802.3 2.5 MHz limit for any CSR clock up to 310 MHz; a slower MDC is always legal. */
inline constexpr uint32_t kMdioCr = 0x5u;
inline constexpr uint32_t kMdioTimeoutUs = 10000u; /* stmmac_mdio_wait(): 10 ms */

constexpr uint32_t mdio_cmd(uint32_t phy, uint32_t reg, bool write) noexcept {
    return ((phy & 0x1fu) << 21) | ((reg & 0x1fu) << 16) | (kMdioCr << 8) |
           (write ? kMdioGocWrite : kMdioGocRead) | kMdioBusy;
}

/* ---- MTL (dwmac4.h, dwmac4_dma.c) ---- */
inline constexpr uint32_t kMtlTxqOpMode = 0x0d00u; /* MTL_CHAN_TX_OP_MODE(0) */
inline constexpr uint32_t kMtlRxqOpMode = 0x0d30u; /* MTL_CHAN_RX_OP_MODE(0) */

struct FifoSizes {
    uint32_t tx_bytes;
    uint32_t rx_bytes;
};
/* dwmac4_get_hw_feature(): tx = 128 << HW_FEATURE1[10:6], rx = 128 << HW_FEATURE1[4:0]. */
constexpr FifoSizes fifo_sizes(uint32_t hw_feature1) noexcept {
    const uint32_t tx_shift = (hw_feature1 >> 6) & 0x1fu;
    const uint32_t rx_shift = hw_feature1 & 0x1fu;
    return {tx_shift < 18u ? 128u << tx_shift : 0u, rx_shift < 18u ? 128u << rx_shift : 0u};
}
/* Store-and-forward needs room for a full frame (smallest supported power-of-two FIFO: 2 KiB).
 * dwmac4_dma_rx_chan_op_mode() in store-and-forward mode, one queue owning the whole FIFO, no hardware
 * flow control (EHFC clear): DIS_TCP_EF | RSF | RQS = fifo / 256 - 1 (bits 29:20). */
constexpr bool mtl_rx_op(uint32_t old, uint32_t rx_fifo_bytes, uint32_t &out) noexcept {
    if (rx_fifo_bytes < 2048u || rx_fifo_bytes % 256u || rx_fifo_bytes / 256u - 1u > 0x3ffu) return false;
    out = (old & ~(0x3ffu << 20) & ~(1u << 7) & ~3u) | ((rx_fifo_bytes / 256u - 1u) << 20) | (1u << 6) |
          (1u << 5);
    return true;
}
/* dwmac4_dma_tx_chan_op_mode(): TSF | TXQEN (DCB) | TQS = fifo / 256 - 1 (bits 24:16). */
constexpr bool mtl_tx_op(uint32_t old, uint32_t tx_fifo_bytes, uint32_t &out) noexcept {
    if (tx_fifo_bytes < 2048u || tx_fifo_bytes % 256u || tx_fifo_bytes / 256u - 1u > 0x1ffu) return false;
    out = (old & ~(0x1ffu << 16) & ~(3u << 2)) | ((tx_fifo_bytes / 256u - 1u) << 16) | (1u << 3) | (1u << 1);
    return true;
}

/* ---- DMA (dwmac4_dma.h, common.h, dwmac4_lib.c) ---- */
inline constexpr uint32_t kDmaBusMode = 0x1000u;
inline constexpr uint32_t kDmaSoftReset = 1u << 0;
inline constexpr uint32_t kDmaResetTimeoutUs = 1000000u; /* dwmac4_dma_reset(): 1 s */
inline constexpr uint32_t kDmaSysBusMode = 0x1004u;
inline constexpr uint32_t kDmaChCtrl = 0x1100u;
inline constexpr uint32_t kDmaChTxCtrl = 0x1104u;
inline constexpr uint32_t kDmaChRxCtrl = 0x1108u;
inline constexpr uint32_t kDmaChTxBaseHi = 0x1110u;
inline constexpr uint32_t kDmaChTxBase = 0x1114u;
inline constexpr uint32_t kDmaChRxBaseHi = 0x1118u;
inline constexpr uint32_t kDmaChRxBase = 0x111cu;
inline constexpr uint32_t kDmaChTxTail = 0x1120u;
inline constexpr uint32_t kDmaChRxTail = 0x1128u;
inline constexpr uint32_t kDmaChTxRingLen = 0x112cu;
inline constexpr uint32_t kDmaChRxRingLen = 0x1130u;
inline constexpr uint32_t kDmaChIntrEna = 0x1134u;
inline constexpr uint32_t kDmaChCurTxDesc = 0x1144u;
inline constexpr uint32_t kDmaChCurRxDesc = 0x114cu;
inline constexpr uint32_t kDmaChStatus = 0x1160u;

/* MMC counters (mmc.h MMC_GMAC4_OFFSET 0x700 + mmc_core.c offsets). Read-only diagnostics: the
 * driver never writes MMC_CNTRL, so the DMA soft reset leaves free-running counters unless
 * MMC_CNTRL bit 2 (reset on read) is set; the log prints MMC_CNTRL so either case is readable. */
inline constexpr uint32_t kMmcCntrl = 0x700u;
/* dwmac4.h MTL_CHAN_TX_DEBUG / MTL_CHAN_RX_DEBUG for queue 0 (MTL channel base 0xd00 + 0x08 / 0x38). */
inline constexpr uint32_t kMtlTxqDebug = 0x0d08u, kMtlRxqDebug = 0x0d38u;
inline constexpr uint32_t kMmcTxFramesGb = 0x718u;
inline constexpr uint32_t kMmcTxUnderflow = 0x748u;
inline constexpr uint32_t kMmcTxCarrierErr = 0x760u;
inline constexpr uint32_t kMmcTxFramesG = 0x768u;
inline constexpr uint32_t kMmcRxFramesGb = 0x780u;
inline constexpr uint32_t kMmcRxBroadcastG = 0x78cu;
inline constexpr uint32_t kMmcRxCrcErr = 0x794u;
inline constexpr uint32_t kMmcRxUnicastG = 0x7c4u;
inline constexpr uint32_t kMmcRxFifoOverflow = 0x7d4u;

/* Diagnostic counter line cadence: dense while DHCP runs, then sparse (bounded RAM-log use). */
constexpr uint64_t stats_interval_us(uint64_t since_online_us) noexcept {
    return since_online_us < 180000000ULL ? 10000000ULL : 60000000ULL;
}

inline constexpr uint32_t kDmaStart = 1u << 0; /* DMA_CONTROL_ST / DMA_CONTROL_SR */
inline constexpr uint32_t kDmaTxOsp = 1u << 4;
inline constexpr uint32_t kDmaPblx8 = 1u << 16;
inline constexpr uint32_t kDmaPbl = 8u; /* DEFAULT_DMA_PBL, x8 (no snps,no-pbl-x8) */

inline constexpr uint32_t kStTps = 1u << 1; /* transmit process stopped */
inline constexpr uint32_t kStTbu = 1u << 2;
inline constexpr uint32_t kStRbu = 1u << 7;
inline constexpr uint32_t kStRps = 1u << 8;  /* receive process stopped */
inline constexpr uint32_t kStFbe = 1u << 12; /* fatal bus error: the channel stopped */
inline constexpr uint32_t kStAis = 1u << 14;
inline constexpr uint32_t kStNis = 1u << 15;

/* dwmac4_dma_init() (snps,mixed-burst -> MB) and dwmac4_dma_axi() (BLEN 16|8|4 = 0b111 << 1,
 * RD_OSR_LMT 8 in 19:16, WR_OSR_LMT 4 in 27:24). FB, AAL and EAME stay clear: buffers are below 4 GiB. */
constexpr uint32_t dma_sys_bus_mode(uint32_t old) noexcept {
    const uint32_t keep =
        old & ~((0xfu << 24) | (0xfu << 16) | (1u << 14) | (1u << 12) | (1u << 11) | (0x7fu << 1) | 1u);
    return keep | (4u << 24) | (8u << 16) | (1u << 14) | (7u << 1);
}
/* dwmac4_dma_init_tx_chan(): TXPBL in 21:16 plus OSP. */
constexpr uint32_t dma_tx_ctrl(uint32_t old) noexcept {
    return (old & ~((0x3fu << 16) | kDmaTxOsp | kDmaStart)) | (kDmaPbl << 16) | kDmaTxOsp;
}
/* dwmac4_dma_init_rx_chan() + dwmac4_set_bfsize(): RXPBL in 21:16, buffer size in DMA_RBSZ_MASK (14:1). */
constexpr uint32_t dma_rx_ctrl(uint32_t old, uint32_t buf_bytes) noexcept {
    return (old & ~((0x3fu << 16) | (0x3fffu << 1) | kDmaStart)) | (kDmaPbl << 16) |
           ((buf_bytes & 0x3fffu) << 1);
}

/* ---- Rings ---- */
inline constexpr uint32_t kRxRing = 256u;
inline constexpr uint32_t kTxRing = 128u;
inline constexpr uint32_t kBufBytes = 2048u; /* one frame per descriptor, also the RBSZ value */
inline constexpr uint32_t kDescBytes = 16u;  /* normal descriptors, DSL = 0 */
inline constexpr uint32_t kFcsBytes = 4u;    /* no ACS/CST: the FCS stays in RDES3.PL (stmmac_rx) */
inline constexpr uint32_t kMinFrame = 60u;   /* RX: Ethernet minimum sans FCS; TX uses hardware padding */
inline constexpr uint32_t kMaxFrame = 1518u; /* without FCS: 1500 MTU + header + one VLAN tag */
inline constexpr uint32_t kRxIpAlign = 2u;   /* XNU on arm64 requires a 32-bit aligned IP header */
static_assert(kRxRing - 1u <= 0x3ffu && kTxRing - 1u <= 0x3ffu, "DMA ring length field is 10 bits");
static_assert((kTxRing & (kTxRing - 1u)) == 0u, "eth_tx ring math needs a power of two");
static_assert((kRxRing & (kRxRing - 1u)) == 0u, "RX ring index wraps with a mask");
static_assert(kMaxFrame + kFcsBytes <= kBufBytes && kMaxFrame + kRxIpAlign <= kBufBytes);

/* DMA tail pointer: one past the last descriptor given to the DMA (stmmac_rx_refill(), stmmac_xmit()). */
constexpr uint32_t ring_addr(uint32_t base, uint32_t index) noexcept {
    return base + index * kDescBytes;
}
constexpr bool dma32_range(uint64_t pa, uint64_t bytes) noexcept {
    return pa != 0u && bytes != 0u && pa <= 0x100000000ULL && bytes <= 0x100000000ULL - pa;
}

/* Descriptor words in CPU order (the MAC is little-endian like the CPU). */
struct DescWords {
    uint32_t d0, d1, d2, d3;
};
inline constexpr uint32_t kDes3Own = 1u << 31;
inline constexpr uint32_t kDes3Ctxt = 1u << 30;
inline constexpr uint32_t kDes3Fd = 1u << 29;
inline constexpr uint32_t kDes3Ld = 1u << 28;
inline constexpr uint32_t kRdes3Buf1V = 1u << 24;
inline constexpr uint32_t kDes3Es = 1u << 15;

/* dwmac4_set_addr() + dwmac4_set_rx_owner() with interrupts not requested (no IOC). */
constexpr DescWords rx_arm(uint32_t buf_pa) noexcept {
    return {buf_pa, 0u, 0u, kDes3Own | kRdes3Buf1V};
}
/* dwmac4_rd_prepare_tx_desc() for a single-buffer frame: B1L in TDES2[13:0], FD | LD, FL in TDES3[14:0],
 * CIC = 0 (no checksum insertion), CPC = 0 (MAC appends pad and CRC). No IOC: completions are polled. */
constexpr DescWords tx_frame(uint32_t buf_pa, uint32_t len) noexcept {
    return {buf_pa, 0u, len & 0x3fffu, kDes3Own | kDes3Fd | kDes3Ld | (len & 0x7fffu)};
}

enum class RxKind : uint8_t { NotReady, Frame, Error, Fragment };
struct RxResult {
    RxKind kind;
    uint32_t len; /* bytes to deliver, FCS removed */
};
/* dwmac4_wrback_get_rx_status() + stmmac_rx(): context descriptors and anything that is not a complete
 * single-descriptor frame is discarded; ES (error summary) drops the frame. */
constexpr RxResult classify_rx(uint32_t des3) noexcept {
    if (des3 & kDes3Own) return {RxKind::NotReady, 0u};
    if ((des3 & kDes3Ctxt) || (des3 & (kDes3Fd | kDes3Ld)) != (kDes3Fd | kDes3Ld))
        return {RxKind::Fragment, 0u};
    if (des3 & kDes3Es) return {RxKind::Error, 0u};
    const uint32_t pl = des3 & 0x7fffu;
    if (pl < kMinFrame + kFcsBytes || pl - kFcsBytes > kMaxFrame) return {RxKind::Error, 0u};
    return {RxKind::Frame, pl - kFcsBytes};
}

enum class TxKind : uint8_t { Pending, Done, DoneError };
/* dwmac4_wrback_get_tx_status(): every submitted packet is a single, last, non-context descriptor. */
constexpr TxKind classify_tx(uint32_t des3) noexcept {
    if (des3 & kDes3Own) return TxKind::Pending;
    return (des3 & (kDes3Es | kDes3Ctxt | kDes3Ld)) == kDes3Ld ? TxKind::Done : TxKind::DoneError;
}

/* ---- RTL8211F (realtek_main.c) ---- */
/* Clause 22 ANAR and CTRL1000 (linux/mii.h). Do not advertise half duplex on
 * a full-only DWMAC (GMAC_HW_FEAT_HDSEL), or the obsolete 1000BASE-T half mode. */
constexpr uint16_t anar(uint32_t hw_feature0) noexcept {
    return (hw_feature0 & (1u << 2)) ? 0x01e1u : 0x0141u;
}
inline constexpr uint16_t kAdvertise1000Full = 0x0200u;
inline constexpr uint32_t kPhyAddr = 0u; /* rgmii_phy1: ethernet-phy@0 */
inline constexpr uint32_t kPhyIdRtl8211f = 0x001cc916u;
inline constexpr uint32_t kPhyIdRtl8211fvd = 0x001cc878u; /* same rtl8211f_config_init() */
inline constexpr uint32_t kRtlPageSelect = 0x1fu;
inline constexpr uint32_t kRtlRgmiiPage = 0xd08u;
inline constexpr uint32_t kRtlTxcr = 0x11u;
inline constexpr uint16_t kRtlTxDelay = 1u << 8;
inline constexpr uint32_t kRtlRxcr = 0x15u;
inline constexpr uint16_t kRtlRxDelay = 1u << 3;
inline constexpr uint32_t kRtlPhysr = 0x1au; /* RTL_PHYSR = MII_RESV2 */

constexpr bool rtl8211f_id(uint32_t id) noexcept {
    return id == kPhyIdRtl8211f || id == kPhyIdRtl8211fvd;
}
/* rtlgen_decode_physr(): duplex bit 3, speed bits 5:4 (and 10:9, multi-gig, rejected here). */
constexpr bool decode_physr(int physr, uint32_t &speed_mbps, bool &full_duplex) noexcept {
    if (physr < 0 || physr >= 0xffff) return false;
    const uint32_t v = static_cast<uint32_t>(physr);
    switch (v & 0x0630u) {
    case 0x0000u:
        speed_mbps = 10u;
        break;
    case 0x0010u:
        speed_mbps = 100u;
        break;
    case 0x0020u:
        speed_mbps = 1000u;
        break;
    default:
        return false;
    }
    full_duplex = (v & 0x0008u) != 0u;
    return true;
}

struct LinkState {
    bool up;
    uint32_t speed_mbps;
    bool full_duplex;
    bool mdio_fault;
};
struct LinkStep {
    LinkState state;
    bool changed; /* MAC speed/duplex, CRU divider and reported baud rate must follow */
    uint32_t clock_sel, config; /* resolved CRU and enabled MAC values; zero while down */
};
/* Clause 22 (linux/mii.h). BMSR may describe the old link during a restart. */
inline constexpr uint16_t kBmcrAnEnable = 0x1000u;
inline constexpr uint16_t kBmcrAnRestart = 0x0200u;
inline constexpr uint16_t kBmcrReset = 0x8000u;
inline constexpr uint16_t kBmsrLink = 0x0004u;
inline constexpr uint16_t kBmsrAnComplete = 0x0020u;

struct PhyStatus {
    int bmcr, bmsr, physr; /* -1 on timeout or if not sampled */

    static constexpr bool valid(int v) noexcept { return v >= 0 && v < 0xffff; }
    constexpr bool can_sample_link() const noexcept {
        return valid(bmcr) && (bmcr & (kBmcrReset | kBmcrAnEnable | kBmcrAnRestart)) == kBmcrAnEnable;
    }
    constexpr bool negotiated() const noexcept {
        return can_sample_link() && valid(bmsr) &&
               (bmsr & (kBmsrLink | kBmsrAnComplete)) == (kBmsrLink | kBmsrAnComplete);
    }
};

/* genphy_update_link() in polling mode: preserve a latched loss while up; only
 * clear the latch and sample again when waiting for a new link. */
template <typename Read>
constexpr PhyStatus read_phy_status(bool was_up, Read read) noexcept {
    PhyStatus s{read(0u), -1, -1};
    if (!s.can_sample_link()) return s;
    s.bmsr = read(1u);
    if (!was_up && PhyStatus::valid(s.bmsr) && !(s.bmsr & kBmsrLink)) s.bmsr = read(1u);
    if (s.negotiated()) s.physr = read(kRtlPhysr);
    return s;
}

constexpr LinkStep link_step(const LinkState &prev, const PhyStatus &s) noexcept {
    const bool fault = !PhyStatus::valid(s.bmcr) || (s.can_sample_link() && !PhyStatus::valid(s.bmsr));
    LinkState next{false, prev.speed_mbps, prev.full_duplex, fault};
    uint32_t sel = 0u, cfg = 0u;
    if (s.negotiated()) {
        next.up = decode_physr(s.physr, next.speed_mbps, next.full_duplex) &&
                  rgmii_speed_sel(next.speed_mbps, sel) &&
                  mac_config(next.speed_mbps, next.full_duplex, true, cfg);
        next.mdio_fault = !next.up;
    }
    const bool changed = next.up != prev.up || next.speed_mbps != prev.speed_mbps ||
                         next.full_duplex != prev.full_duplex || next.mdio_fault != prev.mdio_fault;
    return {next, changed, next.up ? cru_clksel33(sel) : 0u, cfg};
}

/* ---- Board MAC ---- */
constexpr bool mac_usable(const uint8_t (&mac)[6]) noexcept {
    return (mac[0] & 1u) == 0u && (mac[0] | mac[1] | mac[2] | mac[3] | mac[4] | mac[5]) != 0u;
}
/* XNU if.c SIOCGIFLLADDR follows SIOCSIFLLADDR: sa_len counts only the address. */
constexpr bool valid_lladdr(uint8_t sa_len, uint8_t sa_family, const uint8_t (&mac)[6]) noexcept {
    return sa_len == 6u && sa_family == 18u /* AF_LINK */ && mac_usable(mac);
}
/* Fallback when the FDT carries no MAC for the GMAC: FNV-1a 64 over "malum-rk3568-gmac1:" followed by the
 * FDT /serial-number (U-Boot fdt_root() copies env serial#, which Rockchip's rockchip_cpuid_set() derives
 * from the OTP CPU id), low six bytes, then unicast + locally administered (bit 0 clear, bit 1 set) as
 * U-Boot's rockchip_setup_macaddr() does. Stable per board, but not the MAC U-Boot would have used. */
constexpr bool derive_mac(const uint8_t *serial, uint32_t len, uint8_t (&out)[6]) noexcept {
    if (!serial || len == 0u) return false;
    constexpr char kDomain[] = "malum-rk3568-gmac1:";
    uint64_t h = 0xcbf29ce484222325ULL;
    for (uint32_t i = 0; i + 1u < sizeof(kDomain); ++i) {
        h ^= static_cast<uint8_t>(kDomain[i]);
        h *= 0x100000001b3ULL;
    }
    bool nonzero = false;
    for (uint32_t i = 0; i < len; ++i) {
        if (serial[i] < 0x21 || serial[i] > 0x7e) return false;
        if (serial[i] != '0') nonzero = true;
        h ^= serial[i];
        h *= 0x100000001b3ULL;
    }
    if (!nonzero) return false; /* an unprogrammed serial would alias across boards */
    for (uint32_t i = 0; i < 6u; ++i)
        out[i] = static_cast<uint8_t>(h >> (8u * i));
    out[0] = static_cast<uint8_t>((out[0] & 0xfeu) | 0x02u);
    return true;
}
/* An FDT string property: non-empty, NUL-terminated, no embedded NUL. Returns the length without NUL. */
constexpr uint32_t fdt_string_len(const uint8_t *bytes, uint32_t size) noexcept {
    if (!bytes || size < 2u || bytes[size - 1u] != 0u) return 0u;
    for (uint32_t i = 0; i + 1u < size; ++i)
        if (bytes[i] == 0u) return 0u;
    return size - 1u;
}

} // namespace ravyn::rk3568_eth
