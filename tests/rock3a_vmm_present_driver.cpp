// Host model for rock3a/vmm_present_rk3568.hpp: which process sees kern.hv_vmm_present = 0.
#include "rock3a/vmm_present_rk3568.hpp"

#include <cstdio>
#include <cstring>
#include <initializer_list>

using ravyn::rk3568_vmm::reported;

namespace {
static_assert(reported("WindowServer", true) == 0);

bool hidden_from_windowserver() { return reported("WindowServer", true) == 0; }

bool others_see_device_tree() {
    for (const char *name : {"", "mg", "launchd", "bluetoothd", "WindowServe", "WindowServer2", "windowserver",
                             "WindowServerHelper"})
        if (reported(name, true) != 1) return false;
    return true;
}

bool no_vmm_in_device_tree() { return reported("WindowServer", false) == 0 && reported("launchd", false) == 0; }
} // namespace

int main(int argc, char **argv) {
    if (argc == 1) return std::puts("hidden_from_windowserver others_see_device_tree no_vmm_in_device_tree") < 0;
    if (!std::strcmp(argv[1], "hidden_from_windowserver")) return !hidden_from_windowserver();
    if (!std::strcmp(argv[1], "others_see_device_tree")) return !others_see_device_tree();
    if (!std::strcmp(argv[1], "no_vmm_in_device_tree")) return !no_vmm_in_device_tree();
    return 2;
}
