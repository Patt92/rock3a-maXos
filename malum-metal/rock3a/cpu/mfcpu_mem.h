/* mfcpu_mem.h - host memory registry for the CPU back end (see mfcpu_mem.c). */
#ifndef MFCPU_MEM_H
#define MFCPU_MEM_H

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* Register host memory; returns its handle (0 = failed) and its pseudo GPU address in *va. */
uint32_t mfcpu_mem_register(void *host, uint64_t length, uint32_t *va);
void mfcpu_mem_unregister(uint32_t handle);
/* The host address of byte 'offset' of a registered object if 'need' bytes from there are inside
 * it (NULL otherwise); *avail = bytes from there to the end. */
uint8_t *mfcpu_mem_host(uint32_t handle, uint64_t offset, uint64_t need, uint64_t *avail);

#ifdef __cplusplus
}
#endif
#endif
