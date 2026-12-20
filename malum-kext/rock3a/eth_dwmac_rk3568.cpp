/* Radxa ROCK 3A (RK3568) GMAC1 Ethernet as BSD en0, polled from a worker thread like eth_rp1_macb.cpp.
 *
 * Hardware: Synopsys DWC Ethernet QoS 4.20a at 0xfe010000, RGMII ("rgmii-id") to an RTL8211F at MDIO
 * address 0. Register values and their sources are in eth_dwmac_rk3568.hpp. Implements the shared
 * ravyn::eth API declared in eth_rp1_macb.hpp so eth_registry.cpp (en0 TimeSync stub) links unchanged.
 *
 * With power, parent clocks and I/O voltage set by firmware, open the GMAC1/GPIO3 clock gates, select
 * the PHY's 125 MHz clock and the RGMII divider in the CRU, program the GMAC1 M1 pins, RGMII mode and
 * delay lines in the GRF, reset the PHY on GPIO3_B0, reset GMAC1 and the DMA (which only completes with
 * the PHY clock running), set the PHY's 2 ns RGMII delays, restart autonegotiation and start the DMA.
 * Not done: the PMU GRF I/O-domain voltage select (only logged), interrupts, checksum offload, jumbo frames,
 * flow control. MMIO mappings are not released on failure (there is no unmap KPI).
 *
 * DMA: the GMAC is not cache coherent. Descriptors live in uncached ml_io_map() memory; frame buffers are
 * cached, contiguous and below 4 GiB (XNU only manages RAM below 0xf0000000 on this board, board_rock3a.py),
 * so the high address registers stay 0 and every region is checked with dma32_range(). TX copies each
 * frame into its descriptor's 2 KiB slot and cleans it to memory; RX invalidates the written bytes and
 * copies them into a fresh mbuf two bytes in, because XNU on arm64 needs a 32-bit aligned IP header and
 * the DMA buffer address alignment rules for an offset start are not documented in the Linux sources.
 *
 * tx_lock guards TX, link state, active MAC, administrative flags and the stop transition. Only the
 * worker touches MDIO and consumes RX after registration. Once attached, storage lasts until reboot.
 *
 * Boot-args: malum_eth=0 skips the port; malum_eth_phyreset=0 skips GPIO reset, not MDIO setup.
 */

#include "eth_rp1_macb.hpp" /* the ravyn::eth API shared with eth_registry.cpp */
#include "boot_device.hpp"
#include "eth_dwmac_rk3568.hpp"
#include "eth_tx.hpp"
#include "firmware_fdt.hpp"
#include "link_state.hpp"
#include "malum_platform.hpp"
#include "vma2_kpi.hpp"

namespace ravyn::eth {
namespace {

using namespace rk3568_eth;

/* Darwin BSD networking constants, as in eth_rp1_macb.cpp (xnu-11215.1.10). */
inline constexpr uint32_t kIftEther = 6u;
inline constexpr uint32_t kIfnetFamilyEther = 2u;
inline constexpr uint32_t kDltEn10mb = 1u;
inline constexpr uint8_t kAfLink = 18u;
inline constexpr uint16_t kIffUp = 0x0001u;
inline constexpr uint16_t kIffBroadcast = 0x0002u;
inline constexpr uint16_t kIffRunning = 0x0040u;
inline constexpr uint16_t kIffPromisc = 0x0100u;
inline constexpr uint16_t kIffSimplex = 0x0800u;
inline constexpr uint16_t kIffMulticast = 0x8000u;
inline constexpr uint32_t kMbufDontWait = 1u;
inline constexpr uint32_t kIfnetVlanMtu = 0x00020000u;
inline constexpr unsigned long kSiocSifFlags = 0x80206910UL;
inline constexpr unsigned long kSiocAddMulti = 0x80206931UL;
inline constexpr unsigned long kSiocDelMulti = 0x80206932UL;
inline constexpr unsigned long kSiocSifMtu = 0x80206934UL;
inline constexpr unsigned long kSiocSifMedia = 0xc0206937UL;
inline constexpr unsigned long kSiocGifMedia64 = 0xc02c6938UL; /* if_private.h: #pragma pack(4), 44 bytes */
inline constexpr unsigned long kSiocGifMedia32 = 0xc0286938UL;
inline constexpr unsigned long kSiocSifLladdr = 0x8020693cUL;
inline constexpr int kIfmEther = 0x00000020;
inline constexpr int kIfmAuto = 0;
inline constexpr int kIfm10T = 3;
inline constexpr int kIfm100Tx = 6;
inline constexpr int kIfm1000T = 16;
inline constexpr int kIfmFdx = 0x00100000;
inline constexpr int kIfmHdx = 0x00200000;
inline constexpr int kIfmAvalid = 0x00000001;
inline constexpr int kIfmActive = 0x00000002;
inline constexpr int kEinval = 22;
inline constexpr int kEnetdown = 50;
inline constexpr int kEnobufs = 55;
inline constexpr int kEnodev = 19;
inline constexpr int kEopnotsupp = 102;

/* Common prefix of XNU ifmediareq32/64; never dereference a user list pointer. */
struct IfMediaReq {
    char ifm_name[16];
    int ifm_current;
    int ifm_mask;
    int ifm_status;
    int ifm_active;
    int ifm_count;
};
struct IfReqInt {
    char ifr_name[16];
    int value; /* ifr_mtu / ifr_media */
};
struct IfReqLladdr {
    char ifr_name[16];
    uint8_t sa_len;
    uint8_t sa_family;
    uint8_t sa_data[14];
};

struct alignas(16) HwDesc {
    volatile uint32_t d0, d1, d2, d3;
};
static_assert(sizeof(HwDesc) == kDescBytes);

inline constexpr uint32_t kRxBatch = 64u;

struct DriverState {
    MmioRegion mac;
    MmioRegion grf;
    MmioRegion cru;
    MmioRegion gpio3;
    IOLock *tx_lock;
    ifnet_t ifp;
    platform::UncachedDmaRegion rx_desc;
    platform::UncachedDmaRegion tx_desc;
    platform::DeviceDmaRegion rx_buf;
    platform::DeviceDmaRegion tx_buf;
    uint8_t *rx_buf_va; /* cached alias of rx_buf */
    uint8_t *tx_buf_va; /* cached alias of tx_buf */
    uint32_t rx_next;   /* next RX descriptor the worker examines */
    uint32_t tx_head;   /* next TX descriptor to fill */
    uint32_t tx_tail;   /* oldest TX descriptor not yet reclaimed */
    uint8_t mac_addr[6];
    LinkState link;
    bool promisc;
    bool running;
    bool dma_started;
    uint64_t last_activity_us;
    uint64_t rx_packets;
    uint64_t rx_drops;
    uint64_t rx_errors;
    eth_tx::Counters tx_counters;
};

/* Registration is single-shot. Start the worker before publishing en0 (no detach KPI).
 * It may not dereference g_drv until registration publishes Online; a failed attach can
 * therefore free all storage immediately. Stopped is terminal, including after quiesce. */
enum Phase : uint8_t { Idle, Starting, Online, Stopped };
Phase g_phase = Idle;
DriverState *g_drv = nullptr;

Phase phase() noexcept {
    return __atomic_load_n(&g_phase, __ATOMIC_ACQUIRE);
}
void publish(Phase p) noexcept {
    __atomic_store_n(&g_phase, p, __ATOMIC_RELEASE);
}

struct BoardMac {
    bool resolved;
    bool ok;
    uint8_t mac[6];
};
BoardMac g_board_mac{};

HwDesc *rx_ring() noexcept {
    return g_drv->rx_desc.as<HwDesc>();
}
HwDesc *tx_ring() noexcept {
    return g_drv->tx_desc.as<HwDesc>();
}
uint32_t rx_ring_pa() noexcept {
    return static_cast<uint32_t>(g_drv->rx_desc.phys);
}
uint32_t tx_ring_pa() noexcept {
    return static_cast<uint32_t>(g_drv->tx_desc.phys);
}

/* The OWN word goes last so the DMA never sees a half-written descriptor. */
void write_desc(HwDesc &d, const DescWords &w) noexcept {
    d.d0 = w.d0;
    d.d1 = w.d1;
    d.d2 = w.d2;
    platform::dsb_st();
    d.d3 = w.d3;
}

/* MDIO is single-owner: entry before publication, then the worker. */
bool mdio_idle() noexcept {
    return platform::wait_us_until(kMdioTimeoutUs, 10u,
                                   []() noexcept { return (g_drv->mac.rd32(kMdioAddr) & kMdioBusy) == 0u; });
}

int mdio_read(uint32_t reg) noexcept {
    if (!mdio_idle()) return -1;
    g_drv->mac.wr32(kMdioData, 0u);
    g_drv->mac.wr32(kMdioAddr, mdio_cmd(kPhyAddr, reg, false));
    if (!mdio_idle()) return -1;
    return static_cast<int>(g_drv->mac.rd32(kMdioData) & 0xffffu);
}

bool mdio_write(uint32_t reg, uint16_t value) noexcept {
    if (!mdio_idle()) return false;
    g_drv->mac.wr32(kMdioData, value);
    g_drv->mac.wr32(kMdioAddr, mdio_cmd(kPhyAddr, reg, true));
    return mdio_idle();
}

/* phy_modify_paged(): save the page, select `page`, set `bits` in `reg`, restore the page. */
bool rtl_set_paged(uint32_t page, uint32_t reg, uint16_t bits) noexcept {
    const int saved = mdio_read(kRtlPageSelect);
    if (saved < 0 || saved == 0xffff) return false;
    const int old = mdio_write(kRtlPageSelect, static_cast<uint16_t>(page)) ? mdio_read(reg) : -1;
    const int check =
        old >= 0 && old != 0xffff && mdio_write(reg, static_cast<uint16_t>(old | bits)) ? mdio_read(reg) : -1;
    const bool ok = check >= 0 && check != 0xffff && (check & bits) == bits;
    return mdio_write(kRtlPageSelect, static_cast<uint16_t>(saved)) && ok;
}

/* ---- SoC glue: clocks, pins, RGMII mode, PHY reset ---- */
void setup_clocks_and_pins() noexcept {
    DriverState &d = *g_drv;
    d.cru.wr32(kCruGate16, cru_ungate(kGate16Bits));
    d.cru.wr32(kCruGate17, cru_ungate(kGate17Bits));
    d.cru.wr32(kCruGate31, cru_ungate(kGate31Bits));
    uint32_t sel = 0u;
    (void)rgmii_speed_sel(1000u, sel);
    d.cru.wr32(kCruClkSel33, cru_clksel33(sel));

    d.grf.wr32(kGrfIofuncSel0, kGmac1RouteM1);
    for (const PinCfg &p : kGmac1Pins) {
        d.grf.wr32(iomux_reg(p.bank, p.pin), iomux_val(p.pin, p.func));
        d.grf.wr32(pull_reg(p.bank, p.pin), pull_none_val(p.pin));
        if (p.drive >= 0)
            d.grf.wr32(drive_reg(p.bank, p.pin), drive_val(p.pin, static_cast<uint32_t>(p.drive)));
    }

    d.grf.wr32(kGrfGmac1Con1, grf_con1_intf_sel(kPhyIntfSelRgmii));
    d.grf.wr32(kGrfGmac1Con0, grf_con0_delays(0u, 0u));
    d.grf.wr32(kGrfGmac1Con1, grf_con1_rgmii());
}

/* Active-low reset on GPIO3_B0. The pin is driven before it is muxed to GPIO so it never floats. */
bool reset_phy() noexcept {
    DriverState &d = *g_drv;
    const uint32_t id = d.gpio3.rd32(kGpioVersionId);
    if (!gpio_v2_id(id)) {
        klog("[ROCK3A-ETH] GPIO3 version 0x%08x is not a Rockchip GPIO v2 bank; PHY not reset\n", id);
        return false;
    }
    const uint32_t pin = kPhyResetPin.pin;
    d.grf.wr32(pull_reg(kPhyResetPin.bank, pin), pull_none_val(pin));
    d.gpio3.wr32(kGpioSwportDrL, gpio_low_bit(pin, false));
    d.gpio3.wr32(kGpioSwportDdrL, gpio_low_bit(pin, true));
    d.grf.wr32(iomux_reg(kPhyResetPin.bank, pin), iomux_val(pin, kPhyResetPin.func));
    kpi_IOSleep(kPhyResetAssertMs);
    d.gpio3.wr32(kGpioSwportDrL, gpio_low_bit(pin, true));
    kpi_IOSleep(kPhyResetDeassertMs);
    return true;
}

/* Like stmmac_mac_link_down/up, gate TE/RE independently of the DMA channels.
 * Do not change the RGMII divider under an enabled MAC, even on a direct mode change. */
void apply_link(const LinkStep &step) noexcept {
    const MmioRegion &m = g_drv->mac;
    if (g_drv->link.up) m.wr32(kMacConfig, m.rd32(kMacConfig) & ~(kCfgTe | kCfgRe));
    if (!step.state.up) return;
    g_drv->cru.wr32(kCruClkSel33, step.clock_sel);
    m.wr32(kMacConfig, step.config & ~(kCfgTe | kCfgRe));
    m.wr32(kMacConfig, step.config);
}

void poll_phy_link() noexcept {
    /* Only registration, then the worker, can change link state. Keep MDIO waits outside tx_lock. */
    const PhyStatus status = read_phy_status(g_drv->link.up, mdio_read);
    LinkState l{};
    {
        platform::ScopedIoLock lock(g_drv->tx_lock);
        if (!g_drv->dma_started) return;
        const LinkStep step = link_step(g_drv->link, status);
        if (!step.changed) return;
        apply_link(step);
        l = g_drv->link = step.state;
    }
    if (const errno_t err = kpi_ifnet_set_baudrate(g_drv->ifp, l.up ? l.speed_mbps * 1000000ULL : 0ULL))
        klog("[ROCK3A-ETH] baudrate update failed: err=%d\n", err);
    update_ethernet_stub_link(l.up, l.speed_mbps);
    if (l.mdio_fault)
        klog("[ROCK3A-ETH] Link DOWN: invalid PHY status (BMCR=%d BMSR=%d PHYSR=%d)\n", status.bmcr,
             status.bmsr, status.physr);
    else if (!l.up)
        klog("[ROCK3A-ETH] Link DOWN (BMCR=%d BMSR=%d)\n", status.bmcr, status.bmsr);
    else
        klog("[ROCK3A-ETH] Link UP: %u Mbps %s-duplex (PHYSR=0x%04x)\n", l.speed_mbps,
             l.full_duplex ? "full" : "half", static_cast<uint32_t>(status.physr));
}

/* ---- Rings ---- */
uint32_t rx_buf_pa(uint32_t idx) noexcept {
    return static_cast<uint32_t>(g_drv->rx_buf.phys) + idx * kBufBytes;
}
uint32_t tx_buf_pa(uint32_t idx) noexcept {
    return static_cast<uint32_t>(g_drv->tx_buf.phys) + idx * kBufBytes;
}

bool init_rings() noexcept {
    DriverState &d = *g_drv;
    /* Keep each device mapping on private XNU pages, not 4 KiB subranges of shared pages. */
    static_assert(kRxRing * kDescBytes <= kHostPageSize && kTxRing * kDescBytes <= kHostPageSize);
    if (!d.rx_desc.alloc(kHostPageSize, kHostPageSize) || !d.tx_desc.alloc(kHostPageSize, kHostPageSize) ||
        !d.rx_buf.alloc(kRxRing * kBufBytes) || !d.tx_buf.alloc(kTxRing * kBufBytes)) {
        klog("[ROCK3A-ETH] DMA memory allocation failed\n");
        return false;
    }
    if (!dma32_range(d.rx_desc.phys, d.rx_desc.size_bytes) ||
        !dma32_range(d.tx_desc.phys, d.tx_desc.size_bytes) ||
        !dma32_range(d.rx_buf.phys, d.rx_buf.size_bytes) ||
        !dma32_range(d.tx_buf.phys, d.tx_buf.size_bytes)) {
        klog("[ROCK3A-ETH] DMA memory above 4 GiB (rx 0x%llx tx 0x%llx); only 32-bit addresses are "
             "programmed\n",
             static_cast<unsigned long long>(d.rx_buf.phys), static_cast<unsigned long long>(d.tx_buf.phys));
        return false;
    }
    d.rx_buf_va = static_cast<uint8_t *>(kpi_IOBufferMemoryDescriptor_getBytesNoCopy(d.rx_buf.desc));
    d.tx_buf_va = static_cast<uint8_t *>(kpi_IOBufferMemoryDescriptor_getBytesNoCopy(d.tx_buf.desc));
    if (!d.rx_buf_va || !d.tx_buf_va) {
        klog("[ROCK3A-ETH] missing cached DMA mapping\n");
        return false;
    }
    for (uint32_t i = 0; i < kRxRing; ++i)
        write_desc(rx_ring()[i], rx_arm(rx_buf_pa(i)));
    for (uint32_t i = 0; i < kTxRing; ++i)
        write_desc(tx_ring()[i], DescWords{0u, 0u, 0u, 0u});
    platform::dsb_sy();
    d.rx_next = 0u;
    d.tx_head = 0u;
    d.tx_tail = 0u;
    return true;
}

/* stmmac_hw_setup() order: DMA bus and channels, MAC core, address and filter, MTL, RX queue enable. */
bool program_mac() noexcept {
    const MmioRegion &m = g_drv->mac;
    m.wr32(kDmaSysBusMode, dma_sys_bus_mode(m.rd32(kDmaSysBusMode)));
    m.wr32(kDmaChCtrl, m.rd32(kDmaChCtrl) | kDmaPblx8);
    m.wr32(kDmaChIntrEna, 0u);
    m.wr32(kDmaChTxCtrl, dma_tx_ctrl(m.rd32(kDmaChTxCtrl)));
    m.wr32(kDmaChRxCtrl, dma_rx_ctrl(m.rd32(kDmaChRxCtrl), kBufBytes));
    m.wr32(kDmaChTxBaseHi, 0u);
    m.wr32(kDmaChTxBase, tx_ring_pa());
    m.wr32(kDmaChRxBaseHi, 0u);
    m.wr32(kDmaChRxBase, rx_ring_pa());
    m.wr32(kDmaChTxRingLen, kTxRing - 1u);
    m.wr32(kDmaChRxRingLen, kRxRing - 1u);
    m.wr32(kDmaChTxTail, ring_addr(tx_ring_pa(), 0u));
    m.wr32(kDmaChRxTail, ring_addr(rx_ring_pa(), kRxRing));

    const FifoSizes fifo = fifo_sizes(m.rd32(kMacHwFeature1));
    uint32_t rx_op = 0u;
    uint32_t tx_op = 0u;
    if (!mtl_rx_op(m.rd32(kMtlRxqOpMode), fifo.rx_bytes, rx_op) ||
        !mtl_tx_op(m.rd32(kMtlTxqOpMode), fifo.tx_bytes, tx_op)) {
        klog("[ROCK3A-ETH] unusable MTL FIFO sizes tx=%u rx=%u\n", fifo.tx_bytes, fifo.rx_bytes);
        return false;
    }

    uint32_t cfg = 0u;
    if (!mac_config(g_drv->link.speed_mbps, g_drv->link.full_duplex, false, cfg)) return false;
    m.wr32(kMacConfig, cfg);
    m.wr32(kMacIntEn, 0u);
    m.wr32(kMacAddr0High, mac_addr_high(g_drv->mac_addr));
    m.wr32(kMacAddr0Low, mac_addr_low(g_drv->mac_addr));
    m.wr32(kMacPacketFilter, packet_filter(false));
    m.wr32(kMacQ0TxFlowCtrl, 0u);
    m.wr32(kMacRxFlowCtrl, 0u);
    m.wr32(kMtlRxqOpMode, rx_op);
    m.wr32(kMtlTxqOpMode, tx_op);
    m.wr32(kMacRxqCtrl0, rxq_ctrl0_enable_q0(m.rd32(kMacRxqCtrl0)));
    klog("[ROCK3A-ETH] MTL FIFOs tx=%u rx=%u bytes, rings rx=0x%08x tx=0x%08x\n", fifo.tx_bytes,
         fifo.rx_bytes, rx_ring_pa(), tx_ring_pa());
    return true;
}

/* Start the channels, but leave TE/RE off until poll_phy_link resolves the mode. */
void start_dma() noexcept {
    const MmioRegion &m = g_drv->mac;
    m.wr32(kDmaChRxCtrl, m.rd32(kDmaChRxCtrl) | kDmaStart);
    m.wr32(kDmaChTxCtrl, m.rd32(kDmaChTxCtrl) | kDmaStart);
    g_drv->dma_started = true;
}

/* ---- RX ---- */
uint32_t poll_rx_batch() noexcept {
    DriverState &d = *g_drv;
    mbuf_t head = nullptr;
    mbuf_t tail = nullptr;
    ifnet_stat_increment_param stats{};
    uint32_t idx = d.rx_next;
    uint32_t processed = 0u;
    bool deliver;
    {
        platform::ScopedIoLock lock(d.tx_lock);
        if (!d.dma_started) return 0u;
        deliver = d.running && d.link.up;
    }
    while (processed < kRxBatch) {
        HwDesc &desc = rx_ring()[idx];
        const RxResult r = classify_rx(desc.d3);
        if (r.kind == RxKind::NotReady) break;
        platform::dsb_ld();
        if (r.kind != RxKind::Frame) {
            ++d.rx_errors;
            ++stats.errors_in;
            if (eth_tx::should_log_event(d.rx_errors))
                klog("[ROCK3A-ETH] RX descriptor %u dropped: RDES3=0x%08x\n", idx, desc.d3);
        } else if (deliver) {
            mbuf_t m = nullptr;
            unsigned int one_chunk = 1u;
            auto *data = (kpi_mbuf_allocpacket(kMbufDontWait, kBufBytes, &one_chunk, &m) == 0 && m)
                             ? static_cast<uint8_t *>(kpi_mbuf_data(m))
                             : nullptr;
            uint8_t *eth_hdr = data ? data + kRxIpAlign : nullptr;
            if (!data || (reinterpret_cast<uintptr_t>(data) & 3u) != 0u ||
                kpi_mbuf_setdata(m, eth_hdr + 14u, r.len - 14u) || kpi_mbuf_pkthdr_setrcvif(m, d.ifp)) {
                if (m) kpi_mbuf_freem(m);
                ++d.rx_drops;
                ++stats.dropped;
            } else {
                uint8_t *frame = d.rx_buf_va + idx * kBufBytes;
                cpu_cache_clean_inv(frame, r.len); /* drop stale lines before reading what the DMA wrote */
                mem_copy(eth_hdr, frame, r.len);
                kpi_mbuf_pkthdr_setheader(m, eth_hdr);
                kpi_mbuf_pkthdr_setlen(m, r.len - 14u);
                // XNU's setnextpkt is void. Link only fully initialized packets, after all fallible work.
                kpi_mbuf_setnextpkt(m, nullptr);
                kpi_bpf_tap_in(d.ifp, kDltEn10mb, m, eth_hdr, 14u);
                if (tail) kpi_mbuf_setnextpkt(tail, m);
                else head = m;
                tail = m;
                ++stats.packets_in;
                stats.bytes_in += r.len;
            }
        }
        write_desc(desc, rx_arm(rx_buf_pa(idx)));
        idx = (idx + 1u) & (kRxRing - 1u);
        ++processed;
    }
    if (processed > 0u) {
        d.rx_next = idx;
        platform::dsb_st();
        platform::ScopedIoLock lock(d.tx_lock);
        if (d.dma_started) d.mac.wr32(kDmaChRxTail, ring_addr(rx_ring_pa(), idx));
    }
    /* XNU consumes the chain even on error. */
    if (head) {
        const errno_t err = kpi_ifnet_input_extended(d.ifp, head, tail, &stats);
        if (err) {
            d.rx_drops += stats.packets_in;
            if (eth_tx::should_log_event(++d.rx_errors))
                klog("[ROCK3A-ETH] ifnet rejected %u packets: err=%d\n", stats.packets_in, err);
        } else {
            d.rx_packets += stats.packets_in;
        }
    }
    return processed;
}

/* ---- TX (caller holds tx_lock) ---- */
uint32_t reclaim_tx_locked() noexcept {
    DriverState &d = *g_drv;
    uint32_t n = 0u;
    while (d.tx_tail != d.tx_head) {
        const uint32_t des3 = tx_ring()[d.tx_tail].d3;
        const TxKind k = classify_tx(des3);
        if (k == TxKind::Pending) break;
        if (k == TxKind::DoneError) {
            const uint64_t errs = ++d.tx_counters.hw_desc_err;
            if (eth_tx::should_log_event(errs))
                klog("[ROCK3A-ETH] TX error TDES3=0x%08x idx=%u (errors=%llu)\n", des3, d.tx_tail,
                     static_cast<unsigned long long>(errs));
        }
        d.tx_tail = (d.tx_tail + 1u) & (kTxRing - 1u);
        ++d.tx_counters.reclaim_frames;
        ++d.tx_counters.reclaim_descs;
        ++n;
    }
    return n;
}

errno_t dwmac_output(ifnet_t ifp, mbuf_t m) noexcept {
    if (!m) return kEinval;
    if (!is_online()) {
        kpi_mbuf_freem(m);
        return kEnetdown;
    }
    DriverState &d = *g_drv;
    const size_t len = kpi_mbuf_pkthdr_len(m);
    kpi_IOLockLock(d.tx_lock);
    if (!d.running || !d.link.up) {
        ++d.tx_counters.drop_not_running;
        kpi_IOLockUnlock(d.tx_lock);
        kpi_mbuf_freem(m);
        return kEnetdown;
    }
    if (len < eth_tx::kTxMinFrameLen || len > kMaxFrame) {
        const uint64_t n = ++d.tx_counters.drop_bad_len;
        kpi_IOLockUnlock(d.tx_lock);
        if (eth_tx::should_log_event(n)) klog("[ROCK3A-ETH] TX drop: length %zu\n", len);
        kpi_mbuf_freem(m);
        kpi_ifnet_stat_increment_out(ifp, 0u, 0u, 1u);
        return kEinval;
    }
    reclaim_tx_locked();
    /* A burst can fill the ring: 1514 bytes take ~12 us at 1 Gbps, so wait briefly (eth_tx budget). */
    for (uint32_t spin = 0u; eth_tx::ring_avail(d.tx_head, d.tx_tail, kTxRing) == 0u &&
                             spin < eth_tx::kTxReclaimWaitMaxSpins && d.running && d.link.up;
         ++spin) {
        kpi_IOLockUnlock(d.tx_lock);
        udelay(eth_tx::kTxReclaimWaitStepUs);
        kpi_IOLockLock(d.tx_lock);
        ++d.tx_counters.submit_wait_spins;
        reclaim_tx_locked();
    }
    if (!d.running || !d.link.up || eth_tx::ring_avail(d.tx_head, d.tx_tail, kTxRing) == 0u) {
        const bool full = d.running && d.link.up;
        if (full)
            ++d.tx_counters.drop_ring_full;
        else
            ++d.tx_counters.drop_not_running;
        const uint64_t drops = d.tx_counters.total_drops();
        kpi_IOLockUnlock(d.tx_lock);
        if (full && eth_tx::should_log_event(drops)) klog("[ROCK3A-ETH] TX drop: ring full\n");
        kpi_mbuf_freem(m);
        kpi_ifnet_stat_increment_out(ifp, 0u, 0u, 1u);
        return full ? kEnobufs : kEnetdown;
    }
    const uint32_t idx = d.tx_head;
    uint8_t *slot = d.tx_buf_va + idx * kBufBytes;
    if (kpi_mbuf_copydata(m, 0u, len, slot) != 0) {
        const uint64_t n = ++d.tx_counters.drop_bad_len;
        kpi_IOLockUnlock(d.tx_lock);
        if (eth_tx::should_log_event(n)) klog("[ROCK3A-ETH] TX drop: mbuf chain shorter than %zu\n", len);
        kpi_mbuf_freem(m);
        kpi_ifnet_stat_increment_out(ifp, 0u, 0u, 1u);
        return kEinval;
    }
    cpu_cache_clean_inv(slot, len);
    write_desc(tx_ring()[idx], tx_frame(tx_buf_pa(idx), static_cast<uint32_t>(len)));
    d.tx_head = (idx + 1u) & (kTxRing - 1u);
    platform::dsb_st();
    d.mac.wr32(kDmaChTxTail, ring_addr(tx_ring_pa(), d.tx_head));
    ++d.tx_counters.submit_ok;
    ++d.tx_counters.submit_linear; /* every frame is copied into its slot */
    eth_tx::record_high_water(d.tx_counters, eth_tx::ring_used(d.tx_head, d.tx_tail, kTxRing), 0u);
    d.last_activity_us = now_usec();
    kpi_IOLockUnlock(d.tx_lock);
    kpi_bpf_tap_out(ifp, kDltEn10mb, m, nullptr, 0u);
    kpi_mbuf_freem(m);
    kpi_ifnet_stat_increment_out(ifp, 1u, len, 0u);
    return 0;
}

errno_t dwmac_ioctl(ifnet_t ifp, unsigned long cmd, void *data) noexcept {
    if (phase() == Stopped || !g_drv) return kEnodev;
    DriverState &d = *g_drv;
    switch (cmd) {
    case kSiocSifFlags: {
        const uint16_t fl = kpi_ifnet_flags(ifp);
        const bool want_promisc = (fl & kIffPromisc) != 0u;
        const bool want_up = (fl & kIffUp) != 0u;
        kpi_IOLockLock(d.tx_lock);
        if (want_promisc != d.promisc) {
            d.promisc = want_promisc;
            d.mac.wr32(kMacPacketFilter, packet_filter(want_promisc));
        }
        d.running = want_up && phase() != Stopped;
        kpi_IOLockUnlock(d.tx_lock);
        return kpi_ifnet_set_flags(ifp, want_up ? kIffRunning : 0u, kIffRunning);
    }
    case kSiocAddMulti:
    case kSiocDelMulti:
        return 0; /* the filter passes all multicast (PM); the stack filters groups */
    case kSiocSifMtu: {
        if (!data) return kEinval;
        const int mtu = static_cast<const IfReqInt *>(data)->value;
        if (mtu < 68 || mtu > 1500) return kEinval;
        return kpi_ifnet_set_mtu(ifp, static_cast<uint32_t>(mtu));
    }
    case kSiocSifLladdr: {
        if (!data) return kEinval;
        const auto *req = static_cast<const IfReqLladdr *>(data);
        uint8_t mac[6];
        mem_copy(mac, req->sa_data, 6u);
        if (!valid_lladdr(req->sa_len, req->sa_family, mac)) return kEinval;
        if (const errno_t err = kpi_ifnet_set_lladdr(ifp, mac, 6u)) return err;
        {
            platform::ScopedIoLock lock(d.tx_lock);
            mem_copy(d.mac_addr, mac, 6u);
            d.mac.wr32(kMacAddr0High, mac_addr_high(mac));
            d.mac.wr32(kMacAddr0Low, mac_addr_low(mac));
        }
        update_ethernet_stub_mac(mac);
        return 0;
    }
    case kSiocSifMedia: {
        /* Only autonegotiation is implemented; forcing a speed is reported as unsupported. */
        if (!data) return kEinval;
        return static_cast<const IfReqInt *>(data)->value == (kIfmEther | kIfmAuto) ? 0 : kEopnotsupp;
    }
    case kSiocGifMedia64:
    case kSiocGifMedia32: {
        if (!data) return kEinval;
        auto *ifmr = static_cast<IfMediaReq *>(data);
        platform::ScopedIoLock lock(d.tx_lock);
        const LinkState l = d.link;
        ifmr->ifm_current = kIfmEther | kIfmAuto;
        ifmr->ifm_mask = 0;
        ifmr->ifm_status = kIfmAvalid | (l.up ? kIfmActive : 0);
        int active = kIfmEther;
        if (l.up) {
            active |= l.speed_mbps == 1000u ? kIfm1000T : (l.speed_mbps == 100u ? kIfm100Tx : kIfm10T);
            active |= l.full_duplex ? kIfmFdx : kIfmHdx;
        }
        ifmr->ifm_active = active;
        ifmr->ifm_count = 0;
        return 0;
    }
    default:
        return kpi_ether_ioctl(ifp, static_cast<uint32_t>(cmd), data);
    }
}

/* Keep the RX handoff and hardware counts together within the 256-byte RAM-log record.
 * Only this worker updates RX counters. Hardware samples need not be simultaneous with software. */
void log_stats() noexcept {
    const DriverState &d = *g_drv;
    const MmioRegion &m = d.mac;
    eth_tx::Counters tx{};
    bool running, link;
    {
        platform::ScopedIoLock lock(d.tx_lock);
        if (!d.dma_started) return;
        tx = d.tx_counters;
        running = d.running;
        link = d.link.up;
    }
    klog("[ROCK3A-ETH] STAT rx=%llu rx_drop=%llu rx_err=%llu rx_gb=%u rx_crc=%u rx_ovf=%u "
         "tx_ok=%llu tx_g=%u running=%d link=%d mmc=0x%x\n",
         d.rx_packets, d.rx_drops, d.rx_errors, m.rd32(kMmcRxFramesGb), m.rd32(kMmcRxCrcErr),
         m.rd32(kMmcRxFifoOverflow), tx.submit_ok, m.rd32(kMmcTxFramesG), running, link, m.rd32(kMmcCntrl));
    if (tx.hw_desc_err || tx.drop_ring_full || tx.drop_not_running || tx.drop_bad_len ||
        tx.submit_ok != tx.reclaim_frames)
        klog("[ROCK3A-ETH] TX reclaimed=%llu tx_err=%llu drop_full=%llu drop_down=%llu drop_len=%llu "
             "MTL_TXDBG=0x%08x CUR_TX=0x%08x\n",
             tx.reclaim_frames, tx.hw_desc_err, tx.drop_ring_full, tx.drop_not_running, tx.drop_bad_len,
             m.rd32(kMtlTxqDebug), m.rd32(kDmaChCurTxDesc));
}

/* Same adaptive polling as eth_rp1_macb.cpp: hot loop while traffic flows, 1 ms sleeps when idle. */
void worker_thread(void *) {
    while (phase() == Starting)
        kpi_IOSleep(1u); /* attach in progress; no driver storage accessed */
    if (!is_online()) {
        kpi_IOExitThread();
        return;
    }
    DriverState &d = *g_drv;
    uint64_t last_phy_us = now_usec();
    const uint64_t online_us = last_phy_us;
    uint64_t last_stats_us = last_phy_us;
    while (is_online()) {
        const uint32_t rx_n = poll_rx_batch();
        uint64_t idle_us;
        uint32_t status;
        uint64_t now;
        {
            platform::ScopedIoLock lock(d.tx_lock);
            if (!d.dma_started) break;
            const uint32_t tx_n = reclaim_tx_locked();
            now = now_usec();
            if (rx_n || tx_n) d.last_activity_us = now;
            idle_us = now - d.last_activity_us;
            status = d.mac.rd32(kDmaChStatus);
            if (status) d.mac.wr32(kDmaChStatus, status); /* W1C; RX tail writes resume RBU */
        }
        if (status & (kStFbe | kStTps | kStRps)) {
            klog("[ROCK3A-ETH] DMA stopped: status=0x%08x; taking en0 offline\n", status);
            quiesce();
            kpi_ifnet_set_flags(d.ifp, 0u, kIffRunning);
            kpi_ifnet_set_baudrate(d.ifp, 0u);
            update_ethernet_stub_link(false, 0u);
            break;
        }
        /* Continuous traffic must not starve link polling or DMA fault handling. */
        if (now - last_phy_us >= link::poll_interval_us(d.link.up)) {
            last_phy_us = now;
            poll_phy_link();
        }
        if (now - last_stats_us >= stats_interval_us(now - online_us)) {
            last_stats_us = now;
            log_stats();
        }
        if (idle_us < 500ULL)
            __asm__ volatile("yield");
        else if (idle_us < 10000ULL)
            udelay(5u);
        else
            kpi_IOSleep(1u);
    }
    kpi_IOExitThread();
}

bool resolve_board_mac(uint8_t (&out)[6]) noexcept {
    uint8_t *fdt = nullptr;
    uint32_t size = 0u;
    if (const char *why = bootdev::copy_firmware_fdt(fdt, size)) {
        klog("[ROCK3A-ETH] no board MAC: firmware FDT unavailable (%s)\n", why);
        return false;
    }
    const firmware::Tree tree{fdt, size};
    /* U-Boot's fdt_fixup_ethernet() writes env ethaddr into the node that /aliases/ethernet0 names. */
    const firmware::FdtValue alias = tree.get("/aliases", "ethernet0");
    const char *path = "/ethernet@fe010000";
    if (alias.size <= 256u && fdt_string_len(alias.bytes, alias.size) && alias.bytes[0] == '/') {
        const char *candidate = reinterpret_cast<const char *>(alias.bytes);
        constexpr uint32_t gmac1_reg[] = {0, static_cast<uint32_t>(kGmac1Pa), 0, 0x10000};
        if (firmware::cells(tree.get(candidate, "reg"), gmac1_reg)) path = candidate;
    }
    bool ok = false;
    const char *source = nullptr;
    constexpr const char *properties[] = {"mac-address", "local-mac-address"};
    for (const char *prop : properties) {
        const firmware::FdtValue v = tree.get(path, prop);
        if (v.size != 6u) continue;
        mem_copy(out, v.bytes, 6u);
        if (mac_usable(out)) {
            ok = true;
            source = prop;
            break;
        }
    }
    if (!ok) {
        const firmware::FdtValue serial = tree.get("", "serial-number"); /* "" selects the root node */
        ok = derive_mac(serial.bytes, fdt_string_len(serial.bytes, serial.size), out);
        source = ok ? "derived from /serial-number" : nullptr;
    }
    if (ok)
        klog("[ROCK3A-ETH] board MAC %02x:%02x:%02x:%02x:%02x:%02x (%s %s)\n", out[0], out[1], out[2], out[3],
             out[4], out[5], path, source);
    else
        klog("[ROCK3A-ETH] no board MAC: %s has no usable local-mac-address/mac-address and the FDT has no "
             "/serial-number\n",
             path);
    bootdev::release_firmware_fdt(fdt, size);
    return ok;
}

void release_driver() noexcept {
    DriverState &d = *g_drv;
    if (d.ifp) kpi_ifnet_release(d.ifp);
    d.rx_desc.release();
    d.tx_desc.release();
    d.rx_buf.release();
    d.tx_buf.release();
    if (d.tx_lock) kpi_IOLockFree(d.tx_lock);
    kpi_IOFreeData(g_drv, sizeof(DriverState));
    g_drv = nullptr;
}

bool bring_up_hardware() noexcept {
    DriverState &d = *g_drv;
    if (!d.mac.map(kGmac1Pa, kGmac1MapSize) || !d.grf.map(kGrfPa, kGrfMapSize) ||
        !d.cru.map(kCruPa, kCruMapSize) || !d.gpio3.map(kGpio3Pa, kGpio3MapSize)) {
        klog("[ROCK3A-ETH] failed to map GMAC1/GRF/CRU/GPIO3\n");
        return false;
    }
    setup_clocks_and_pins();
    MmioRegion pmugrf{};
    if (pmugrf.map(kPmuGrfPa, kPmuGrfMapSize))
        klog("[ROCK3A-ETH] PMU_GRF IO_VSEL0=0x%08x IO_VSEL1=0x%08x (I/O domains left as U-Boot set them)\n",
             pmugrf.rd32(kPmuGrfIoVsel0), pmugrf.rd32(kPmuGrfIoVsel1));

    uint32_t phy_reset = 1u;
    kpi_PE_parse_boot_argn("malum_eth_phyreset", &phy_reset, sizeof(phy_reset));
    if (phy_reset != 0u && !reset_phy()) return false;

    /* stmmac_dvr_probe asserts then deasserts the dedicated stmmaceth reset. */
    d.cru.wr32(kCruSoftRst14, wm16(kSrstGmac1, kSrstGmac1));
    d.cru.wr32(kCruSoftRst14, wm16(0u, kSrstGmac1));
    const uint32_t version = d.mac.rd32(kMacVersion);
    if (!snpsver_supported(version)) {
        klog("[ROCK3A-ETH] GMAC1 version 0x%08x is not a DWMAC4/5 core (clock gated?)\n", version);
        return false;
    }
    d.mac.wr32(kDmaBusMode, d.mac.rd32(kDmaBusMode) | kDmaSoftReset);
    if (!platform::wait_us_until(kDmaResetTimeoutUs, 100u, []() noexcept {
            return (g_drv->mac.rd32(kDmaBusMode) & kDmaSoftReset) == 0u;
        })) {
        klog("[ROCK3A-ETH] DMA soft reset did not complete in 1 s: no 125 MHz RGMII clock from the PHY "
             "(PHY in reset, CLKOUT off or GMAC1 M1 clkinout pin not muxed)\n");
        return false;
    }

    const int id1 = mdio_read(2u);
    const int id2 = mdio_read(3u);
    const uint32_t phy_id = (static_cast<uint32_t>(id1 & 0xffff) << 16) | static_cast<uint32_t>(id2 & 0xffff);
    klog("[ROCK3A-ETH] GMAC1 version 0x%08x, PHY@%u ID 0x%08x\n", version, kPhyAddr, phy_id);
    if (id1 < 0 || id2 < 0 || !rtl8211f_id(phy_id)) {
        klog("[ROCK3A-ETH] expected an RTL8211F (0x%08x) on MDIO address %u\n", kPhyIdRtl8211f, kPhyAddr);
        return false;
    }
    /* phy-mode "rgmii-id": the PHY adds both delays; the GRF delay lines are programmed to 0. */
    if (!mdio_write(kRtlPageSelect, 0u) || !rtl_set_paged(kRtlRgmiiPage, kRtlTxcr, kRtlTxDelay) ||
        !rtl_set_paged(kRtlRgmiiPage, kRtlRxcr, kRtlRxDelay)) {
        klog("[ROCK3A-ETH] RTL8211F RGMII delay setup failed (MDIO)\n");
        return false;
    }
    /* Clause 22: BMCR AN enable + restart. The worker follows negotiation. */
    if (!mdio_write(4u, anar(d.mac.rd32(kMacHwFeature0))) || !mdio_write(9u, kAdvertise1000Full) ||
        !mdio_write(0u, kBmcrAnEnable | kBmcrAnRestart)) {
        klog("[ROCK3A-ETH] PHY autonegotiation restart failed (MDIO)\n");
        return false;
    }
    return init_rings() && program_mac();
}

bool attach_ifnet() noexcept {
    DriverState &d = *g_drv;
    static constexpr uint8_t kBroadcast[6] = {0xff, 0xff, 0xff, 0xff, 0xff, 0xff};
    ifnet_init_params init{};
    static constexpr char kUniqueId[] = "rk3568-gmac1-en0";
    init.uniqueid = kUniqueId;
    init.uniqueid_len = sizeof(kUniqueId) - 1u;
    init.name = "en";
    init.unit = 0u;
    init.family = kIfnetFamilyEther;
    init.type = kIftEther;
    init.output = dwmac_output;
    init.demux = kpi_ether_demux;
    init.add_proto = kpi_ether_add_proto;
    init.del_proto = kpi_ether_del_proto;
    init.check_multi = kpi_ether_check_multi;
    init.framer = kpi_ether_frameout;
    init.softc = g_drv;
    init.ioctl = dwmac_ioctl;
    init.broadcast_addr = kBroadcast;
    init.broadcast_len = 6u;
    errno_t err = kpi_ifnet_allocate(&init, &d.ifp);
    if (err != 0 || !d.ifp) {
        d.ifp = nullptr;
        klog("[ROCK3A-ETH] ifnet_allocate(en0) failed: err=%d\n", err);
        return false;
    }
    if ((err = kpi_ifnet_set_mtu(d.ifp, 1500u)) || (err = kpi_ifnet_set_addrlen(d.ifp, 6u)) ||
        (err = kpi_ifnet_set_hdrlen(d.ifp, 14u)) || (err = kpi_ifnet_set_baudrate(d.ifp, 0u)) ||
        (err = kpi_ifnet_set_flags(d.ifp, kIffBroadcast | kIffSimplex | kIffMulticast | kIffRunning,
                                   0xffffu)) ||
        (err = kpi_ifnet_set_offload(d.ifp, kIfnetVlanMtu))) {
        klog("[ROCK3A-ETH] en0 configuration failed: err=%d\n", err);
        return false;
    }
    sockaddr_dl sdl{};
    sdl.sdl_len = sizeof(sockaddr_dl);
    sdl.sdl_family = kAfLink;
    sdl.sdl_type = kIftEther;
    sdl.sdl_alen = 6u;
    mem_copy(sdl.sdl_data, d.mac_addr, 6u);
    if (!kpi_IOCreateThread(worker_thread, nullptr)) {
        klog("[ROCK3A-ETH] cannot start polling thread\n");
        return false;
    }
    d.running = true;
    err = kpi_ifnet_attach(d.ifp, &sdl);
    if (err != 0) {
        klog("[ROCK3A-ETH] ifnet_attach(en0) failed: err=%d\n", err);
        return false;
    }
    kpi_bpfattach(d.ifp, kDltEn10mb, 14u);
    return true;
}

} // namespace

bool register_ethernet() noexcept {
    if (phase() != Idle) return is_online();
    uint32_t enabled = 1u;
    kpi_PE_parse_boot_argn("malum_eth", &enabled, sizeof(enabled));
    if (enabled == 0u) {
        klog("[ROCK3A-ETH] disabled by malum_eth=0\n");
        return false;
    }

    uint8_t mac[6] = {};
    if (!board_mac(mac)) return false;
    g_drv = static_cast<DriverState *>(kpi_IOMallocData(sizeof(DriverState)));
    if (!g_drv) {
        klog("[ROCK3A-ETH] state allocation failed\n");
        return false;
    }
    publish(Starting);
    mem_zero(g_drv, sizeof(DriverState));
    DriverState &d = *g_drv;
    mem_copy(d.mac_addr, mac, 6u);
    d.link = LinkState{false, 1000u, true, false};
    d.tx_lock = kpi_IOLockAlloc();
    if (!d.tx_lock) klog("[ROCK3A-ETH] lock allocation failed\n");
    if (!d.tx_lock || !bring_up_hardware() || !attach_ifnet()) {
        publish(Stopped);
        /* The DMA is not started yet; the soft-reset MAC may keep the rings' addresses but never fetches. */
        release_driver();
        return false;
    }
    {
        platform::ScopedIoLock lock(d.tx_lock);
        start_dma();
        d.last_activity_us = now_usec();
    }
    poll_phy_link();
    klog("[ROCK3A-ETH] ONLINE: en0 on RK3568 GMAC1 (%u RX / %u TX descriptors, polled), link %s\n", kRxRing,
         kTxRing, d.link.up ? "up" : "negotiating");
    publish(Online);
    return true;
}

bool is_online() noexcept {
    return phase() == Online;
}

void get_mac_address(uint8_t out_mac[6]) noexcept {
    if (!out_mac) return;
    if (is_online()) {
        platform::ScopedIoLock lock(g_drv->tx_lock);
        mem_copy(out_mac, g_drv->mac_addr, 6u);
    } else if (!board_mac(out_mac))
        mem_zero(out_mac, 6u);
}

/* Read once (single-threaded bring-up: the en0 stub and register_ethernet() run from the entry stage). */
bool board_mac(uint8_t out_mac[6]) noexcept {
    if (!out_mac) return false;
    if (!g_board_mac.resolved) {
        g_board_mac.resolved = true;
        g_board_mac.ok = resolve_board_mac(g_board_mac.mac);
    }
    if (!g_board_mac.ok) return false;
    mem_copy(out_mac, g_board_mac.mac, 6u);
    return true;
}

void *get_ifnet() noexcept {
    return is_online() ? static_cast<void *>(g_drv->ifp) : nullptr;
}

/* GEM-specific TSR counters stay 0; hw_desc_err counts TDES3 error summaries, submit_linear every frame. */
eth_tx::Counters get_tx_counters() noexcept {
    eth_tx::Counters snap{};
    if (!is_online()) return snap;
    kpi_IOLockLock(g_drv->tx_lock);
    snap = g_drv->tx_counters;
    kpi_IOLockUnlock(g_drv->tx_lock);
    return snap;
}

/* Halt/restart path: stop both DMA channels (bounded wait for their "process stopped" status), then the
 * MAC transmitter and receiver. A timeout is logged, not proof that DMA has drained. */
void quiesce() noexcept {
    if (!is_online()) return;
    DriverState &d = *g_drv;
    /* Serialize the bounded stop with submission, RX tail writes and W1C status reads.
     * Never free ring storage here, even if the device fails to acknowledge stop. */
    kpi_IOLockLock(d.tx_lock);
    if (!d.dma_started) {
        kpi_IOLockUnlock(d.tx_lock);
        return;
    }
    publish(Stopped);
    d.dma_started = false;
    d.running = false;
    d.mac.wr32(kDmaChStatus, kStTps | kStRps);
    d.mac.wr32(kDmaChTxCtrl, d.mac.rd32(kDmaChTxCtrl) & ~kDmaStart);
    const bool tx_stopped = platform::wait_us_until(
        2000u, 10u, []() noexcept { return (g_drv->mac.rd32(kDmaChStatus) & kStTps) != 0u; });
    d.mac.wr32(kDmaChRxCtrl, d.mac.rd32(kDmaChRxCtrl) & ~kDmaStart);
    const bool rx_stopped = platform::wait_us_until(
        2000u, 10u, []() noexcept { return (g_drv->mac.rd32(kDmaChStatus) & kStRps) != 0u; });
    d.mac.wr32(kMacConfig, d.mac.rd32(kMacConfig) & ~(kCfgTe | kCfgRe));
    kpi_IOLockUnlock(d.tx_lock);
    klog("[ROCK3A-ETH] quiesce: TX DMA %s, RX DMA %s\n", tx_stopped ? "stopped" : "still running after 2 ms",
         rx_stopped ? "stopped" : "still running after 2 ms");
}

} // namespace ravyn::eth
