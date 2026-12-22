/* mfmali_cache.h - precompiled Bifrost programs for shaders too large to compile on the board.
 *
 * QuartzCore's fixed_frag_lph_* specialisations have about 60 000 NIR instructions; the Bifrost compiler
 * needs 19 s and 520 MB for one on the host and froze the board when WindowServer compiled it (BOOT
 * mali37/38), so mfmali_pipe.c leaves them on the CPU, where they cost seconds per pass. The host survey
 * (mali_pipe_survey with MFMALI_CACHE_OUT=DIR) compiles them from the constants the plug-in dumped and
 * writes one file per stage; the bundle carries them in Contents/Resources/mali-cache/.
 *
 * Key: BLAKE3 over a version string, the GPU id, the compile inputs mfmali_pipe.c varies (no_idvs,
 * reserved push words, noperspective mask, the varying layout) and the stage's serialized NIR right before
 * the Bifrost back end. A program from a different NIR (other Mesa, air2nir or constants) misses and the
 * shader stays where it was. File: "MFMC0001", u32 info size, u32 code size, pan_shader_info, code. */
#ifndef MFMALI_CACHE_H
#define MFMALI_CACHE_H

#include <stdbool.h>
#include <stdint.h>

#include "compiler/pan_compiler.h"
#include "util/u_dynarray.h"

#define MFMALI_CACHE_KEY_BYTES 32

typedef struct nir_shader nir_shader;

void mfmali_cache_key(nir_shader *s, const struct pan_compile_inputs *in, uint32_t noperspective,
                      uint8_t key[MFMALI_CACHE_KEY_BYTES]);
/* Diagnostics: the bytes the key is computed from, to compare the board's NIR with the host's */
void mfmali_cache_dump_material(nir_shader *s, const struct pan_compile_inputs *in, uint32_t noperspective,
                                const char *path);
/* true and info/bin filled if the bundle (or MFMALI_CACHE_DIR in the survey) has the program */
bool mfmali_cache_load(const uint8_t key[MFMALI_CACHE_KEY_BYTES], struct pan_shader_info *info,
                       struct util_dynarray *bin);
/* survey only (MFMALI_CACHE_OUT=DIR); a no-op in the plug-in */
void mfmali_cache_store(const uint8_t key[MFMALI_CACHE_KEY_BYTES], const struct pan_shader_info *info,
                        const void *code, uint32_t code_bytes);

#endif
