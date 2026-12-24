/* Radxa ROCK 3A (Rockchip RK3568) entry point, hooked at bsd_init's call to _IOFindBSDRoot
 * like malum_pi5_entry.cpp. Requires the boot-arg `malum_rock3a=1` (malum_pack.py --board rock3a).
 *
 * Use the firmware board ID, not just a command-line switch, before touching fixed MMIO.
 */

#include "accel_rk3568.hpp"
#include "boot_device.hpp"
#include "bootlogo_rk3568.hpp"
#include "display_rk3568.hpp"
#include "eth_rp1_macb.hpp"
#include "firmware_fdt.hpp"
#include "gpu_mali_rk3568.hpp"
#include "nvme_bcm2712.hpp"
#include "pmic_rk809.hpp"
#include "rtc_hym8563.hpp"
#include "rk3568_pipe.hpp"
#include "shutdown_pi5.hpp"
#include "tsadc_rk3568.hpp"
#include "cpufreq_rk3568.hpp"
#include "wdt_rk3568.hpp"
#include "usb_storage_rp1.hpp"
#include "vma2_kpi.hpp"
#include "xhci_rp1.hpp"

extern "C" volatile uint32_t ravyn_mlog_enabled;

namespace {
using namespace ravyn;

bool rock3a_fdt() noexcept {
    uint8_t *copy = nullptr;
    uint32_t size = 0;
    if (const char *why = bootdev::copy_firmware_fdt(copy, size)) {
        klog("[ROCK3A] no board identification: %s\n", why);
        return false;
    }
    const auto compatible = firmware::Tree{copy, size}.get("", "compatible");
    const bool match = firmware::has_compatible(compatible, "radxa,rock3a") &&
                       firmware::has_compatible(compatible, "rockchip,rk3568");
    bootdev::release_firmware_fdt(copy, size);
    if (!match) klog("[ROCK3A] firmware FDT is not a Radxa ROCK 3A, skipping board drivers\n");
    return match;
}

/* Boot-thread diagnostics only: keep U-Boot's UART2 settings, never wait on a stuck console.
 * Like EL2, use the DW-APB 32-bit THR and LSR (reg-shift 2). No XNU tty is installed. */
MmioRegion uart, pmu;
void report(const char *msg) noexcept {
    klog("[ROCK3A] %s\n", msg);
    if (!uart.valid()) return;
    for (const char *p = msg; *p; ++p) {
        unsigned n = 0;
        while (!(uart.rd32(0x14) & (1u << 5))) {
            if (++n == 10000u) return;
        }
        uart.wr32(0, static_cast<uint8_t>(*p));
    }
}
} // namespace

extern "C" int ravyn_pi5_before_find_bsd_root(char *rootName, unsigned int rootNameSize, uint32_t *rootDev,
                                              uint32_t *flags) {
    static bool s_initialized = false;
    static bool s_active = false;
    if (!s_initialized) {
        s_initialized = true;
        int is_rock3a = 0;
        if (kpi_PE_parse_boot_argn("malum_rock3a", &is_rock3a, sizeof(is_rock3a)) && is_rock3a == 1) {
            // Only the ROCK 3A EL2 stub (malum_pack.py --board rock3a) answers this HVC.
            ravyn_mlog_enabled = 1u;
            klog("[ROCK3A] kext entry reached (bsd_init -> IOFindBSDRoot)\n");
        }
        if (is_rock3a == 1 && rock3a_fdt()) {
            s_active = true;
            (void)uart.map(0xfe660000ULL, 0x100u);
            report("[ROCK3A] drivers: ");
            uint32_t keep_min = ravyn::rk3568_wdt::kDefaultMinutes;
            kpi_PE_parse_boot_argn("rock3a_wdt_keep_min", &keep_min, sizeof(keep_min));
            if (ravyn::rk3568_wdt::start_keepalive(keep_min)) report("wdt-keep ");
            ravyn::bootdev::init();
            report(ravyn::rtc::register_rtc() ? "rtc+ " : "rtc- ");
            const bool pipe = pmu.map(rk3568::kPmu, 0x1000u) && rk3568::pipe_active(pmu);
            if (!pipe) report("PD_PIPE-off ");
            report(pipe && ravyn::nvme::register_nvme(/*only_boot_disk=*/true) ? "nvme+ " : "nvme- ");
            uint32_t hdmi = 1u;
            kpi_PE_parse_boot_argn("rock3a_hdmi", &hdmi, sizeof(hdmi));
            uint32_t hdmi_hz = 60u; // 50: 1080p50 for capture devices limited to 50 Hz (rk3568_vo_soc.hpp)
            kpi_PE_parse_boot_argn("rock3a_hdmi_hz", &hdmi_hz, sizeof(hdmi_hz));
            rk3568_vo::select_hdmi_refresh(hdmi_hz);
            uint32_t rails = 1u;
            kpi_PE_parse_boot_argn("rock3a_hdmi_rails", &rails, sizeof(rails));
            if (hdmi && rails) report(ravyn::rk809::enable_hdmi_rails() ? "pmic+ " : "pmic- ");
            const bool scanout = hdmi && ravyn::display::register_display();
            report(scanout ? "hdmi+ " : "hdmi- ");
            if (scanout) report(ravyn::bootlogo::show() ? "logo+ " : "logo- ");
            uint32_t bootfb = 0;
            if (scanout && kpi_PE_parse_boot_argn("rock3a_bootfb", &bootfb, sizeof(bootfb)) && bootfb == 1u)
                ravyn::display::rock3a::publish_boot_display();
            uint32_t present = 0;
            if (scanout && kpi_PE_parse_boot_argn("rock3a_present", &present, sizeof(present)) && present == 1u)
                ravyn::display::rock3a::start_presentation();
            uint32_t metal = 0;
            if (kpi_PE_parse_boot_argn("rock3a_metal", &metal, sizeof(metal)) && metal == 1u)
                report(ravyn::display::rock3a::accel::publish() ? "metal+ " : "metal- ");
            // Off by default: the Mali bring-up is experimental (docs/ROCK3A.md, Mali-G52).
            uint32_t mali = 0;
            if (kpi_PE_parse_boot_argn("rock3a_mali", &mali, sizeof(mali)) && mali == 1u)
                report(ravyn::rk3568_mali::start() ? "mali+ " : "mali- ");
            report(ravyn::rk3568_cpu::raise() ? "cpu+ " : "cpu- ");
            ravyn::eth::register_timesync_ethernet_stub(false);
            report(ravyn::eth::register_ethernet() ? "eth+ " : "eth- ");
            report(ravyn::tsadc::start_monitor() ? "temp+ " : "temp- ");
            report(ravyn::shutdown::register_quiesce() ? "shutdown+ " : "shutdown- ");
            ravyn::bootlogo::advance(ravyn::bootlogo::Stage::kDrivers);
            report("IOFindBSDRoot\r\n");
        }
    }
    const int status = kpi_IOFindBSDRoot(rootName, rootNameSize, rootDev, flags);
    if (s_active) {
        report(status == 0 ? "[ROCK3A] root resolved\r\n" : "[ROCK3A] root lookup failed\r\n");
        if (status != 0) return status;
        if (rootName && rootNameSize) {
            const uint64_t root_id = ravyn::bootdev::root_resolved(rootName);
            ravyn::bootdev::publish_boot_uuid(root_id);
        }
        ravyn::bootlogo::advance(ravyn::bootlogo::Stage::kRoot);
        ravyn::nvme::root_device_resolved();
        // This profile boots only from NVMe. Never let a USB clone with the same GUID race root.
        ravyn::usb_stor::root_device_resolved();
        const bool pipe = pmu.valid() && rk3568::pipe_active(pmu);
        report(pipe && ravyn::xhci::register_usb() ? "[ROCK3A] usb+\r\n" : "[ROCK3A] usb-\r\n");
        ravyn::bootlogo::advance(ravyn::bootlogo::Stage::kUsb);
    }
    return status;
}
