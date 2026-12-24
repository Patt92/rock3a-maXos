/* mfmali_cache.h - Bifrost programs kept in files: precompiled ones in the bundle for shaders too large to
 * compile on the board, and the board's own compilations in the user's cache directory.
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
 * shader stays where it was. File: "MFMC0001", u32 info size, u32 code size, pan_shader_info, code.
 *
 * Every program the board compiles is also written to <DARWIN_USER_CACHE_DIR>/malum-mali (one per user, mode
 * 0700) and read from there by the next process and after a restart: a session compiles more than 200
 * pipelines, single ones for up to two minutes, and draws them on the CPU meanwhile. Those files are
 * "MFMC0002", BLAKE3 of the rest, then the same fields. A change in how mfmali_pipe.c compiles the same
 * NIR (options that are not in the key) needs a new kVersion in mfmali_cache.c.
 *
 * Reaching that key still means translating the AIR, a second per QuartzCore pipeline on the A55. So whole
 * pipelines are kept there too, <key>.prog: struct mfmali_program and both stages' code, "MFMP0001" and
 * BLAKE3 as above. Their key is computed from the caller's input alone (bitcode, names, function constants,
 * linked functions, target formats) and from the identity of the code that translates (mfmali_compiler_id,
 * a digest of the archives the bundle links), because nothing in it stands for the translation itself: a
 * bundle with another libmfmali, libmfcpu, Mesa or LLVM does not use the old .prog files, but still the .bin
 * files; one that changes only the plug-in uses both. */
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
/* true and info/bin filled if the bundle or the user's cache has the program (survey: MFMALI_CACHE_DIR,
 * MFMALI_USER_CACHE) */
bool mfmali_cache_load(const uint8_t key[MFMALI_CACHE_KEY_BYTES], struct pan_shader_info *info,
                       struct util_dynarray *bin);
/* Whole pipelines (.prog): the key of a pipeline description (false: this binary has no identity, nothing is
 * cached), and reading (malloc'd code, not uploaded) and writing one. */
struct mfmali_program;
struct mf_air_constants;
struct mfrp_pipeline_desc;
bool mfmali_cache_program_key(const struct mfrp_pipeline_desc *d, const struct mf_air_constants *vs_fc,
                              const struct mf_air_constants *fs_fc, uint8_t key[MFMALI_CACHE_KEY_BYTES]);
struct mfmali_program *mfmali_cache_load_program(const uint8_t key[MFMALI_CACHE_KEY_BYTES]);
void mfmali_cache_store_program(const uint8_t key[MFMALI_CACHE_KEY_BYTES], const struct mfmali_program *p);
/* into the user's cache; the survey also writes the bundle's form (MFMALI_CACHE_OUT=DIR) */
void mfmali_cache_store(const uint8_t key[MFMALI_CACHE_KEY_BYTES], const struct pan_shader_info *info,
                        const void *code, uint32_t code_bytes);

#endif
