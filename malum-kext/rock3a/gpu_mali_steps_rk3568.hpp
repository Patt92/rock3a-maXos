#pragma once
/* Mali-G52 M2 on demand: the WRITE_VALUE job of gpu_mali_job_rk3568.hpp, one hardware stage per call.
 *
 * At boot only M1 runs (M2 at boot reset the board hard twice, with RAM lost, so no log survived).
 * A root process calls these through MalumRock3aMali (gpu_mali_client_rk3568.cpp). If the board dies
 * in a stage, the caller saw the stage it started, and the next boot is a normal M1 boot.
 * Stages: 1 allocate pages and build tables/job, 2 mask interrupts and map AS0, 3 submit and poll,
 * 4 unmap AS0 (only after the slot stopped), 5 free the pages. A failed stage 2 or 3 goes to 4.
 * Unmap and free are separate because the two boot runs and the first on-demand run reset the board
 * after a successful job, in the old combined cleanup.
 */
#include "gpu_mali_job_rk3568.hpp"

namespace ravyn::rk3568_mali {

enum class StepId : uint32_t { kAllocate = 1, kMapAs0 = 2, kSubmit = 3, kUnmapAs0 = 4, kFree = 5 };

struct Status {
    uint32_t gpu_id = 0, clksel6 = 0, next_step = 0;
    bool powered = false;
};

struct StepReport {
    uint32_t step = 0;     // the stage that ran, 0 when nothing ran (no GPU or busy)
    bool ok = false;
    uint64_t pages = 0;    // physical address of the five pages, 0 when none are held
    job::Result result{};  // stage 3 only
};

/* Diagnostics: the four table entries for kGpuVa and the job header flags as the CPU cache holds them
 * and again after a clean+invalidate (what DRAM holds), plus the live AS0 TRANSTAB. All zero when no
 * pages are held. */
struct Dump {
    uint64_t cached[5] = {}, dram[5] = {};
    uint64_t transtab = 0;
};

Status status() noexcept;
Dump dump() noexcept;
StepReport step() noexcept;
/* M3, valid only while the pool is idle (next stage 2: allocated, tables built, AS0 off). Pages are
 * data pages 0..kDataPages-1, seen by the GPU at kGpuVa + page * kPage; transfers are whole pages. */
bool upload(uint32_t page, const void *data, uint32_t len) noexcept;
bool readback(uint32_t page, void *data, uint32_t len) noexcept;
/* Map AS0, run the job chain at kGpuVa + head_offset (64-byte aligned), unmap. `step` 0 = refused;
 * result.exception = the first job header's exception status word. */
StepReport run_chain(uint32_t head_offset) noexcept;
/* Lower clk_gpu_src to its slowest divider; returns CLKSEL_CON6 afterwards (0 without M1). */
uint32_t slow_clock() noexcept;
/* M4: IOSurfaces of the calling task as GPU buffers in address space 1 (gpu_mali_bo_rk3568.cpp).
 * `owner` is the client object; its buffers are released with it. The GPU VA is page-aligned and inside
 * vm::kVmBase.. vm::kVmBase + vm::kVmSize; whole surfaces only, at most 64 MiB, 256 buffers in total. */
struct Import {
    uint32_t handle = 0; // 1..256
    uint64_t va = 0, bytes = 0;
};
bool import_surface(const void *owner, uint32_t surface_id, bool writable, Import &out) noexcept;
/* M10: the calling task's memory at `address` (page-aligned, `bytes` a page multiple, at most 64 MiB). */
bool import_range(const void *owner, uint64_t address, uint64_t bytes, bool writable, Import &out) noexcept;
bool release_bo(const void *owner, uint32_t handle) noexcept;
void release_all(const void *owner) noexcept;
/* Run the chain at `head_va` (inside one of the owner's buffers, 64-byte aligned) on AS1, synchronously.
 * result.exception = that job header's exception status word. `step` 0 = refused. `full_sync` cleans and
 * invalidates every buffer of the owner before and after; otherwise only the first job's header is, and
 * the caller maintains the CPU caches of all other memory the chain touches. */
StepReport submit_chain(const void *owner, uint64_t head_va, bool full_sync) noexcept;

bool publish_client() noexcept;

} // namespace ravyn::rk3568_mali
