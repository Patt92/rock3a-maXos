/* mfmali_dev.h - the plug-in's side of MalumRock3aMali (malum-kext/rock3a/gpu_mali_client_rk3568.cpp).
 *
 * Memory the GPU sees is plain memory of this process, imported into the kernel's address space 1
 * (selector 10, wired while imported) and run on with light chains (selector 11): the GPU is not coherent,
 * so this side cleans and invalidates the CPU caches itself (mfmali_cache_flush, EL0 DC CIVAC) - every
 * range a chain reads before it runs, every range it writes before and after.
 *
 * Two kinds of memory: regions this file allocates and keeps imported (shader code, per-pass descriptors,
 * the tiler heap), and the plug-in's objects (mfcpu_mem.h handles), imported on first use and released when
 * the object is unregistered or evicted for space. All calls hold mfmali_lock() except mfmali_dev_forget,
 * which takes it. */
#ifndef MFMALI_DEV_H
#define MFMALI_DEV_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

struct mfmali_region {
    uint8_t *host;
    uint64_t va;
    uint32_t bytes, used, handle;
};

void mfmali_lock(void);
void mfmali_unlock(void);
/* Whether the GPU path is available: turned on (MALUM_MALI=1, or /private/tmp/malum_mali_on without
 * MALUM_MALI; /private/var/db/malum_mali_off overrides both), the service opens and the regions are
 * imported. The first call decides for the process. */
bool mfmali_dev_ready(void);
/* Diagnostic switches, letters in /private/tmp/malum_mali_knobs read with the device: P no preload (a load
 * pass starts from an undefined tile buffer), K no forward pixel kill, L late pixel kill, M shaders without
 * message preloads, T placeholder textures only, N texture level 0 only, S default samplers, Z every buffer
 * on the zero page (a digit: only that buffer slot), B no blending, I job headers invalidate the GPU caches,
 * D passes alternate between the pass region's halves, W weak-early pixel kill and ZS update,
 * G glass fragment functions replaced by a constant colour, F every pass covers its whole target (no bounds from
 * the draws' scissors), C small passes with a second colour attachment or stencil are drawn again on the CPU
 * and compared (mfcpu_pass.c; the CPU's result stays), X the AIR of every pipeline built is written to
 * /private/tmp/mfair. They change what is drawn or how; off by default. The file is read again at most once
 * a second (mfmali_knob.c). */
bool mfmali_knob(char c);
const char *mfmali_knobs_init(void); /* reads the file now; the letters */
struct mfmali_region *mfmali_shader_region(void);
struct mfmali_region *mfmali_pass_region(void); /* reset at the start of every pass */
uint64_t mfmali_heap_va(uint32_t *bytes);
/* Register spills (TLS) of every thread: the hardware indexes the stack by core and thread
 * (pan_get_total_stack_size with THREAD_TLS_ALLOC, or the maximum thread count when that reads 0), so it is
 * sized for more threads and cores than the G52 has. Shaders spilling more per thread stay on the CPU. */
#define MFMALI_STACK_THREADS (2048u * 4u)
#define MFMALI_STACK_MAX_PER_THREAD 512u
uint64_t mfmali_stack_va(void);
/* Bump allocation; NULL when the region is full. */
void *mfmali_region_alloc(struct mfmali_region *r, uint32_t bytes, uint32_t align, uint64_t *va);

/* The GPU address of [offset, offset + need) of a plug-in object, importing it if needed; 0 and a reason
 * when it cannot be imported. `serial` marks it used by the current pass (not evicted while in use). */
uint64_t mfmali_object_va(uint32_t handle, uint64_t offset, uint64_t need, uint32_t serial, char *err,
                          size_t err_size);
/* mfcpu_mem_unregister hook: drop the import of `handle` before its memory goes away. */
void mfmali_dev_forget(uint32_t handle);

void mfmali_cache_flush(const void *p, size_t bytes);
/* Run the chain at head_va synchronously (selector 11). Returns true when it completed; *exception is
 * the head job's exception status, *fault the AS1 fault status. */
bool mfmali_run(uint64_t head_va, uint32_t *exception, uint32_t *fault, uint64_t *fault_va);

#endif
