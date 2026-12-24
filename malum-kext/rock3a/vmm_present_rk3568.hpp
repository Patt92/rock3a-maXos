/* kern.hv_vmm_present on the ROCK 3A. The vma2 device tree says /defaults/vmm-present = 1, so MobileGestalt's
 * IsVirtualDevice (sysctlbyname("kern.hv_vmm_present")) is true. On a virtual device QuartzCore's display
 * framebuffer format (27.3.1 QuartzCore 0x18e28a59c) is RGBA16F 'RGhA' instead of 8-bit 'BGRA', and
 * present_rk3568 converts every RGBA16F swap to the 8-bit scanout on the CPU. WindowServer alone is told
 * there is no VMM; every other process and the kernel's own readers of vmm-present (darwinIsAVP, the EL2
 * property queries) keep the device-tree value. */
#pragma once

namespace ravyn::rk3568_vmm {

inline constexpr char kHiddenFrom[] = "WindowServer";

/* `name` is proc_selfname()'s NUL-terminated p_comm. */
constexpr int reported(const char *name, bool dt_vmm_present) noexcept {
    if (!dt_vmm_present) return 0;
    for (unsigned i = 0;; ++i) {
        if (name[i] != kHiddenFrom[i]) return 1;
        if (!name[i]) return 0;
    }
}

} // namespace ravyn::rk3568_vmm
