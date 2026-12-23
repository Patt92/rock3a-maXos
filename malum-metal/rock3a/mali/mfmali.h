/* mfmali.h - what the CPU back end (mfcpu) calls of the Mali-G52 render path, without Mesa's headers.
 * Built in with MFCPU_WITH_MALI (the Darwin bundle, scripts/build-rock3a-mfcpu.py); see mfmali_draw.h. */
#ifndef MFMALI_H
#define MFMALI_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "air2nir.h"
#include "mfcs.h"

struct mfmali_program;
struct mfrp_pass;

bool mfmali_dev_ready(void);
void mfmali_dev_forget(uint32_t handle);
struct mfmali_program *mfmali_program_build(const struct mfrp_pipeline_desc *d, const struct mf_air_constants *vs_fc,
                                            const struct mf_air_constants *fs_fc, char *err, size_t err_size);
/* The program from the user's program cache (mfmali_cache.h), or NULL: nothing is compiled. */
struct mfmali_program *mfmali_program_cached(const struct mfrp_pipeline_desc *d, const struct mf_air_constants *vs_fc,
                                             const struct mf_air_constants *fs_fc);
void mfmali_program_free(struct mfmali_program *p);
int mfmali_pass_run(struct mfrp_pass *pass, char *why, size_t why_size);
/* Diagnostics: a switch of /private/tmp/malum_mali_knobs (mfmali_dev.h), and a pass in full in the log (its
 * attachments, and per draw the pipeline's colour descriptions and the stencil state; up to 12 draws). */
bool mfmali_knob(char c);
void mfmali_log_pass(const struct mfrp_pass *pass, const char *what);

#endif
