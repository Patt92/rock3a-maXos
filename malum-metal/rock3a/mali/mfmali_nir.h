/* mfmali_nir.h - NIR lowering between air2nir and the Mali Bifrost compiler.
 *
 * air2nir addresses Metal buffer arguments as ubo/ssbo with the [[buffer(n)]] slot as a constant index and
 * a byte offset. On Mali every buffer is a GPU VA: the job's push uniforms start with one 64-bit address
 * per slot (slot n at byte 8n), and each access becomes a global access to address[n] + offset. The
 * driver reserves 2 * MFMALI_MAX_BUFFERS FAU words for that table (pan_compile_inputs.fau.reserved).
 * Unsupported forms (a dynamic slot, get_ssbo_size) fail with a reason instead of compiling. */
#ifndef MFMALI_NIR_H
#define MFMALI_NIR_H

#include <stddef.h>
#include <stdint.h>

#include "compiler/nir/nir.h"

#define MFMALI_MAX_BUFFERS 16u

/* Returns 1 and the mask of slots the shader uses, or 0 and a reason in `err`. */
int mfmali_lower_buffers(nir_shader *s, uint32_t *used_slots, char *err, size_t err_size);

#endif
