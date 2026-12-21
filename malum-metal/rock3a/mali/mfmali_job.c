/* mfmali_job.c - see mfmali_job.h. Compiled with PAN_ARCH 7. */
#define PAN_ARCH 7
#include "genxml/gen_macros.h"

#include "lib/pan_encoder.h"
#include "lib/pan_shader.h"
#include "mfmali_job.h"

_Static_assert(pan_size(COMPUTE_JOB) <= MFMALI_COMPUTE_JOB_BYTES, "compute job size");
_Static_assert(pan_size(RENDERER_STATE) <= MFMALI_RSD_BYTES, "renderer state size");
_Static_assert(pan_size(LOCAL_STORAGE) <= MFMALI_TLS_BYTES, "local storage size");

/* Draw descriptor words 12 (push uniforms), 14 (state) and 28 (thread storage) at job offset 64. */
const uint32_t mfmali_job_address_fields[3] = {64 + 12 * 4, 64 + 14 * 4, 64 + 28 * 4};

void mfmali_emit_compute(void *job, void *rsd, void *tls, const struct pan_shader_info *info,
                         const struct mfmali_compute *c) {
    pan_cast_and_pack(rsd, RENDERER_STATE, cfg) {
        pan_shader_prepare_rsd(info, c->shader_va, &cfg);
    }
    pan_cast_and_pack(tls, LOCAL_STORAGE, cfg) {
        cfg.wls_instances = MALI_LOCAL_STORAGE_NO_WORKGROUP_MEM;
    }
    pan_pack_work_groups_compute(pan_section_ptr(job, COMPUTE_JOB, INVOCATION), c->groups[0], c->groups[1],
                                 c->groups[2], c->local[0], c->local[1], c->local[2], false, false);
    pan_section_pack(job, COMPUTE_JOB, PARAMETERS, cfg) {
        cfg.job_task_split = util_logbase2_ceil(c->local[0] + 1) + util_logbase2_ceil(c->local[1] + 1) +
                             util_logbase2_ceil(c->local[2] + 1);
    }
    pan_section_pack(job, COMPUTE_JOB, DRAW, cfg) {
        cfg.state = c->rsd_va;
        cfg.push_uniforms = c->push_va;
        cfg.thread_storage = c->tls_va;
    }
    pan_section_pack(job, COMPUTE_JOB, HEADER, cfg) {
        cfg.type = MALI_JOB_TYPE_COMPUTE;
        cfg.index = c->job_index;
    }
}
