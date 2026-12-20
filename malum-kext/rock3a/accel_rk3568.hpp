#pragma once

namespace ravyn::display::rock3a::accel {

// Registry property the user-space plug-in checks before it calls itself a device.
inline constexpr char kRenderer[] = "cpu-software-v1";

// Publish MalumRock3aAccelerator once (boot-arg rock3a_metal=1). Returns false on any failure;
// a failed attempt is not retried because its metaclass registration cannot be undone.
bool publish() noexcept;

} // namespace ravyn::display::rock3a::accel
