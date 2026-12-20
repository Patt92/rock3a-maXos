#pragma once
/* HYM8563 RTC register image <-> Unix time. Layout and the 2000..2099 year window follow Linux
 * drivers/rtc/rtc-hym8563.c: seconds..year are 7 BCD registers from 0x02; SEC bit 7 (VL) means
 * the oscillator stopped and the calendar is invalid; the century flag is not used. */

#include <stdint.h>

namespace ravyn::hym8563 {

inline constexpr uint8_t kI2cAddr = 0x51u;
inline constexpr uint8_t kRegCtl1 = 0x00u;
inline constexpr uint8_t kRegSec = 0x02u;
inline constexpr uint8_t kCtl1Stop = 1u << 5;
inline constexpr uint8_t kSecVl = 1u << 7;
inline constexpr uint32_t kTimeRegs = 7u;
/* 2000-01-01 and 2100-01-01 00:00:00 UTC */
inline constexpr uint32_t kMinEpoch = 946684800u;
inline constexpr uint32_t kEndEpoch = 4102444800u;

constexpr bool bcd_ok(uint8_t v) noexcept {
    return (v & 0xfu) <= 9u && (v >> 4) <= 9u;
}
constexpr uint32_t from_bcd(uint8_t v) noexcept {
    return (v >> 4) * 10u + (v & 0xfu);
}
constexpr uint8_t to_bcd(uint32_t v) noexcept {
    return static_cast<uint8_t>(((v / 10u) << 4) | (v % 10u));
}

/* Days since 1970-01-01 for a proleptic Gregorian date (H. Hinnant's days_from_civil). */
constexpr int64_t days_from_civil(int64_t y, uint32_t m, uint32_t d) noexcept {
    y -= m <= 2u ? 1 : 0;
    const int64_t era = (y >= 0 ? y : y - 399) / 400;
    const uint32_t yoe = static_cast<uint32_t>(y - era * 400);
    const uint32_t doy = (153u * (m > 2u ? m - 3u : m + 9u) + 2u) / 5u + d - 1u;
    const uint32_t doe = yoe * 365u + yoe / 4u - yoe / 100u + doy;
    return era * 146097 + static_cast<int64_t>(doe) - 719468;
}

constexpr uint32_t days_in_month(uint32_t y, uint32_t m) noexcept {
    constexpr uint8_t kDays[12] = {31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31};
    const bool leap = (y % 4u == 0u && y % 100u != 0u) || y % 400u == 0u;
    return m == 2u && leap ? 29u : kDays[m - 1u];
}

enum class Decode { Ok, VoltageLow, Malformed };

/* regs[0..6] = SEC, MIN, HOUR, DAY, WEEKDAY, MONTH, YEAR */
constexpr Decode decode(const uint8_t regs[kTimeRegs], uint32_t &epoch) noexcept {
    if (regs[0] & kSecVl) return Decode::VoltageLow;
    const uint8_t sec = regs[0] & 0x7fu, min = regs[1] & 0x7fu, hour = regs[2] & 0x3fu;
    const uint8_t day = regs[3] & 0x3fu, mon = regs[5] & 0x1fu, year = regs[6];
    if (!bcd_ok(sec) || !bcd_ok(min) || !bcd_ok(hour) || !bcd_ok(day) || !bcd_ok(mon) || !bcd_ok(year))
        return Decode::Malformed;
    const uint32_t s = from_bcd(sec), mi = from_bcd(min), h = from_bcd(hour);
    const uint32_t d = from_bcd(day), mo = from_bcd(mon), y = 2000u + from_bcd(year);
    if (s > 59u || mi > 59u || h > 23u || mo < 1u || mo > 12u || d < 1u || d > days_in_month(y, mo))
        return Decode::Malformed;
    const int64_t days = days_from_civil(y, mo, d);
    epoch = static_cast<uint32_t>(days * 86400 + h * 3600u + mi * 60u + s);
    return Decode::Ok;
}

/* Returns false outside 2000..2099. VL is written clear. */
constexpr bool encode(uint32_t epoch, uint8_t regs[kTimeRegs]) noexcept {
    if (epoch < kMinEpoch || epoch >= kEndEpoch) return false;
    const uint32_t days = epoch / 86400u, rem = epoch % 86400u;
    /* civil_from_days, valid for days >= 0 */
    const uint32_t z = days + 719468u;
    const uint32_t era = z / 146097u, doe = z - era * 146097u;
    const uint32_t yoe = (doe - doe / 1460u + doe / 36524u - doe / 146096u) / 365u;
    const uint32_t doy = doe - (365u * yoe + yoe / 4u - yoe / 100u);
    const uint32_t mp = (5u * doy + 2u) / 153u;
    const uint32_t d = doy - (153u * mp + 2u) / 5u + 1u;
    const uint32_t m = mp < 10u ? mp + 3u : mp - 9u;
    const uint32_t y = yoe + era * 400u + (m <= 2u ? 1u : 0u);
    regs[0] = to_bcd(rem % 60u);
    regs[1] = to_bcd((rem / 60u) % 60u);
    regs[2] = to_bcd(rem / 3600u);
    regs[3] = to_bcd(d);
    regs[4] = to_bcd((days + 4u) % 7u); /* 1970-01-01 was a Thursday; 0 = Sunday */
    regs[5] = to_bcd(m);
    regs[6] = to_bcd(y - 2000u);
    return true;
}

} // namespace ravyn::hym8563
