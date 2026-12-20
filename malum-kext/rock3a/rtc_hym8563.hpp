#pragma once
/* Radxa ROCK 3A HYM8563 RTC on RK3568 I2C5, published as IORTC (rtc_hym8563.cpp). */

namespace ravyn::rtc {

bool register_rtc() noexcept;

} // namespace ravyn::rtc
