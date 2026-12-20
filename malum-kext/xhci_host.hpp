#pragma once
/* Board side of the polled xHCI / HID / mass-storage driver (xhci_rp1.cpp, usb_storage_rp1.cpp), one
 * implementation per board: xhci_host_rp1.cpp (Pi 5, two RP1 DWC3 cores behind PCIe2) and
 * xhci_host_rk3568.cpp (ROCK 3A, two on-chip DWC3 cores). build_malum_kext.py links exactly one.
 * Neither board uses controller interrupts: xhci_rp1.cpp polls its event rings from a worker thread. */

#include <stdint.h>

#include "vma2_kpi.hpp"

namespace ravyn::xhci_host {

inline constexpr uint32_t kMaxControllers = 2u;
// The Pi retains its original controller bits. On the RK3568 no SPI handler is installed.
extern const bool kEnableInterrupts;

/* Physical base of controller `idx` (< kMaxControllers) with its PHY and VBUS ready for the xHCI
 * halt/reset, or 0 when the board does not drive that controller (the reason is logged). The xHCI
 * registers and the DWC3 global registers (0xC100..) both lie in the first 64 KiB. */
uint64_t controller_base(uint32_t idx) noexcept;

/* Bus address the controller must use to reach CPU physical address `phys`. */
uint64_t dma_addr(uint64_t phys) noexcept;

/* DWC3 global-register setup. `before_reset` runs before the xHCI halt and HCRST, `after_reset`
 * after HCRST and before Run/Stop. `snpsid` is GSNPSID (0xC120). */
void dwc3_before_reset(const MmioRegion &mmio, uint8_t idx, uint32_t snpsid) noexcept;
void dwc3_after_reset(const MmioRegion &mmio, uint8_t idx, uint32_t snpsid) noexcept;

/* Called after the controller wrote `len` bytes into `buffer` and before the CPU reads them through
 * a cacheable mapping of the same pages (IOHIDDevice::handleReport on a physical descriptor). */
void sync_for_cpu(IOBufferMemoryDescriptor *buffer, uint32_t len) noexcept;

/* Registry and log names. `bus` completes "[RAVYN-USB] No %s xHCI controllers active". */
struct Names {
    const char *bus;
    const char *provider_class;
    const char *manufacturer;
    const char *keyboard;
    const char *mouse;
    const char *hid;
    const char *storage_product;
    const char *storage_description;
};
extern const Names kNames;

} // namespace ravyn::xhci_host
