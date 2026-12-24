/* kern.hv_vmm_present handler (vmm_present_rk3568.hpp). build_malum_kext.py branches XNU's
 * sysctl_hv_vmm_present here, so this replaces it for every caller. */
#include "vmm_present_rk3568.hpp"

#include "vma2_kpi.hpp"

extern "C" int ravyn_hv_vmm_present_hook(void *oidp, void *, int, void *req) {
    uint32_t dt_value = 0u;
    const bool dt_present = kpi_PE_get_default("vmm-present", &dt_value, sizeof(dt_value)) && dt_value != 0u;
    char name[32] = {};
    kpi_proc_selfname(name, static_cast<int>(sizeof(name)));
    int value = ravyn::rk3568_vmm::reported(name, dt_present);
    return kpi_sysctl_handle_int(oidp, &value, 0, req);
}
