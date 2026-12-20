#pragma once
#include "present_rk3568.hpp"
#include "vma2_kpi.hpp"

namespace ravyn::display::rock3a {
IOService *boot_provider() noexcept;
}

namespace ravyn::display::rock3a::present {
// Single producer: boot diagnostic before publication, then one authorized client.
// A submit is synchronous: the producer must finish writing before submitting.
IOReturn submit(task_t task, const Request &request) noexcept;
bool restore_console() noexcept;
bool linked() noexcept;
bool publish_client(IOService *provider) noexcept;
} // namespace ravyn::display::rock3a::present

namespace ravyn::display::rock3a::mfb {
// IOMobileFramebufferLegacy service for WindowServer (mfb_rk3568.cpp). Replaces publish_client
// when booted with rock3a_mfb=1; both use present::submit, never at the same time.
bool publish(IOService *provider) noexcept;
} // namespace ravyn::display::rock3a::mfb
