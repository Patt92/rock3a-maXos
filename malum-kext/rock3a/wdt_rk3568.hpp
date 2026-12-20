#pragma once
/* ROCK 3A log build: keep the U-Boot-armed DesignWare watchdog (0xfe600000) from resetting the
 * board for a chosen time, then let it expire so U-Boot saves the RAM logs (config/rock3a-malum.cmd).
 *
 * Registers (Linux drivers/watchdog/dw_wdt.c): CR 0x00 (bit 0 enable, bit 1 interrupt-first mode),
 * TORR 0x04, CCVR 0x08, CRR 0x0c (writing 0x76 restarts the counter and clears the interrupt).
 * U-Boot sets TOP 15 at 24 MHz: 2^31 cycles = 89.5 s per stage, reset after the second stage.
 * Never arm a watchdog that U-Boot left off: normal (non-log) boots have none.
 */

#include <stdint.h>

namespace ravyn::rk3568_wdt {

inline constexpr uint64_t kPa = 0xfe600000ULL;
inline constexpr uint32_t kSize = 0x100u;
inline constexpr uint32_t kCr = 0x00u, kCcvr = 0x08u, kCrr = 0x0cu;
inline constexpr uint32_t kCrEnable = 1u << 0;
inline constexpr uint32_t kRestart = 0x76u;
inline constexpr uint32_t kKickIntervalMs = 30000u; /* well inside one 89.5 s stage */
/* Lauf 10: 20 minutes was long enough that the power was cut before the log save. Until en0 works
 * there is nothing to do on the board in that time, so keep the run under about 10 minutes. */
inline constexpr uint32_t kDefaultMinutes = 5u;
inline constexpr uint32_t kMaxMinutes = 24u * 60u;

/* Keep-alive duration in microseconds, or 0: watchdog off, keep-alive disabled, or out of range. */
constexpr uint64_t keepalive_us(uint32_t cr, uint32_t minutes) noexcept {
    if (!(cr & kCrEnable) || minutes == 0u || minutes > kMaxMinutes) return 0u;
    return static_cast<uint64_t>(minutes) * 60000000ULL;
}

/* Boot thread only. True when the keep-alive thread runs. */
bool start_keepalive(uint32_t minutes) noexcept;

} // namespace ravyn::rk3568_wdt
