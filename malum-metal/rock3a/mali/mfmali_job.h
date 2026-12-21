/* mfmali_job.h - Mali-G52 (Bifrost v7, job manager) compute job descriptors, packed with Mesa's genxml.
 *
 * One Compute Job as gallium/drivers/panfrost/pan_precomp.c emits it for PAN_ARCH 7: job header, invocation
 * (workgroup counts and size), task split, draw descriptor pointing at the renderer state, push uniforms and
 * local storage. Local storage has no TLS and no workgroup memory; shaders needing either are refused by
 * the caller. All addresses are GPU VAs; the CPU pointers are where the descriptors are written. */
#ifndef MFMALI_JOB_H
#define MFMALI_JOB_H

#include <stdint.h>

struct pan_shader_info;

/* Descriptor sizes (all 64-byte aligned): job 192, renderer state 64, local storage 32. */
#define MFMALI_COMPUTE_JOB_BYTES 192u
#define MFMALI_RSD_BYTES 64u
#define MFMALI_TLS_BYTES 32u

struct mfmali_compute {
    uint64_t shader_va, rsd_va, tls_va, push_va;
    uint32_t groups[3], local[3];
    uint16_t job_index;
};

void mfmali_emit_compute(void *job, void *rsd, void *tls, const struct pan_shader_info *info,
                         const struct mfmali_compute *c);

/* Offsets inside the descriptors that hold GPU addresses (relocation helpers for images). */
extern const uint32_t mfmali_job_address_fields[3]; /* draw: push uniforms, state, thread storage */
#define MFMALI_RSD_SHADER_FIELD 0u

#endif
