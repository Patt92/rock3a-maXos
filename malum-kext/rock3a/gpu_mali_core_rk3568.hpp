#pragma once
/* Shared state of the Mali driver files (gpu_mali_rk3568.cpp owns it). Valid only once
 * steps::status().powered is true; `lock()` serializes every use of the GPU registers and job slot. */
#include "gpu_mali_rk3568.hpp"
#include "vma2_kpi.hpp"

namespace ravyn::rk3568_mali::core {
IOLock *lock() noexcept;
const MmioRegion &gpu() noexcept;
const Probe &probe() noexcept;
bool powered() noexcept;
/* Lock held. A job slot that did not stop: soft-reset the GPU and power its cores again (bring_up, as
 * panfrost_device_reset). Afterwards no job runs and no address space is configured, so memory the GPU
 * could reach may be unmapped and freed. Returns false when the GPU did not come back. */
bool recover() noexcept;
} // namespace ravyn::rk3568_mali::core
