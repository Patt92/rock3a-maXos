#pragma once
/* PCIe root-port side of the NVMe driver (nvme_bcm2712.cpp), one implementation per board:
 * nvme_host_bcm2712.cpp (Pi 5 PCIe1) and nvme_host_rk3568.cpp (ROCK 3A PCIe3x2).
 * build_malum_kext.py links exactly one of them. */

#include <stdint.h>

namespace ravyn::nvme_host {

struct Endpoint {
    uint64_t bar0_pa;    /* CPU physical address of BAR0 */
    uint32_t bar0_bytes; // Usable register span, not the page-rounded mapping.
    uint32_t id;         /* vendor (15:0) and device (31:16) ID */
    uint8_t link_gen;
    uint8_t link_width;
};

/* Brings up or verifies the link, checks that the device on the secondary bus is an NVMe
 * controller (class 01:08:02), enables memory decoding and bus mastering, and returns BAR0.
 * Logs the reason and returns false otherwise. */
bool attach(Endpoint &out) noexcept;

/* Bus address the controller must use to reach CPU physical address `phys`. */
uint64_t dma_addr(uint64_t phys) noexcept;

/* Per-command activity indication. */
void activity() noexcept;

/* Name used in log messages ("PCIe1", "PCIe3x2"). */
const char *link_name() noexcept;

} // namespace ravyn::nvme_host
