#pragma once
#include <stdint.h>

namespace ravyn::nvme::startup {
// An optional command can be rejected normally or can still be in flight. A timed-out
// command owns its DMA memory until a successful reset proves otherwise.
enum class Outcome { Enabled, Rejected, Unknown };
constexpr Outcome outcome(bool ok, bool lost_sync) noexcept {
    return lost_sync ? Outcome::Unknown : ok ? Outcome::Enabled : Outcome::Rejected;
}

// Only the read-only, pre-publication GPT probe may retry. The command layer resets a
// desynchronized queue before returning. Do not retry an offline controller.
template <class Read> bool read_gpt(const bool &online, Read read) noexcept {
    if (!online) return false;
    if (read()) return true;
    return online && read();
}
} // namespace ravyn::nvme::startup
