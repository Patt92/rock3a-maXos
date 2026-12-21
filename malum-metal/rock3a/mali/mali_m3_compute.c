/* Mali-G52 milestone M3 image generator (host tool, Mesa 26.3.2 panfrost compiler and genxml v7).
 *
 * One compute job for `rock3a-mali m3|m4` (image format: mali_image.h), linked for the MalumRock3aMali
 * pool at GPU VA 0x01000000. The kernel: out[i] = i * 3 + 0x1000 for i in 0..63 (one workgroup of 64),
 * with the output address as a 64-bit push constant. The generator prints the Bifrost disassembly and
 * pandecode's decoding of the chain before writing the image. */
#include "compiler/glsl_types.h"
#include "compiler/nir/nir_builder.h"
#include "compiler/pan_compiler.h"
#include "lib/wrap.h"
#include "util/u_dynarray.h"
#include "mali_image.h"
#include "mfmali_job.h"

#include <stdio.h>
#include <string.h>

enum {
    kPage = 4096,
    kLocal = 64,
    kOffJob = 0x000,
    kOffRsd = 0x100,
    kOffTls = 0x180,
    kOffPush = 0x1c0,
    kOffShader = 1 * kPage,
    kOffOut = 2 * kPage,
    kArch = 7,
};
static const uint64_t kGpuVa = 0x01000000ull;
static const uint64_t kGpuId = 0x74021000ull; /* GPU_ID read on the ROCK 3A (G52 r1p0) */

static nir_shader *build_kernel(void) {
    const nir_shader_compiler_options *options = pan_get_nir_shader_compiler_options(kArch, MESA_SHADER_COMPUTE, false);
    nir_builder b = nir_builder_init_simple_shader(MESA_SHADER_COMPUTE, options, "malum_m3");
    b.shader->info.workgroup_size[0] = kLocal;
    b.shader->info.workgroup_size[1] = 1;
    b.shader->info.workgroup_size[2] = 1;
    nir_def *index = nir_channel(&b, nir_load_global_invocation_id(&b, 32), 0);
    nir_def *base = nir_load_push_constant(&b, 1, 64, nir_imm_int(&b, 0)); /* bifrost: base and range 0 */
    nir_def *value = nir_iadd_imm(&b, nir_imul_imm(&b, index, 3), 0x1000);
    nir_def *address = nir_iadd(&b, base, nir_u2u64(&b, nir_imul_imm(&b, index, 4)));
    nir_build_store_global(&b, value, address, .align_mul = 4, .write_mask = 1);
    return b.shader;
}

int main(int argc, char **argv) {
    if (argc != 2) {
        fprintf(stderr, "usage: %s OUT.img\n", argv[0]);
        return 2;
    }
    glsl_type_singleton_init_or_ref();
    nir_shader *nir = build_kernel();
    /* The driver reserves the push-constant words at the start of the FAU (bifrost_nir.c copies
     * fau.reserved into fau.count, which sizes the RSD's uniform preload): two words for one address. */
    struct pan_compile_inputs inputs = {.arch = kArch, .fau.reserved = 2};
    struct pan_shader_info info = {0};
    pan_preprocess_nir(nir, kArch);
    pan_postprocess_nir(nir, &inputs, &info);
    struct util_dynarray binary = UTIL_DYNARRAY_INIT;
    pan_shader_compile(nir, &inputs, &binary, &info);
    if (!binary.size || binary.size > kPage || info.tls_size || info.wls_size) {
        fprintf(stderr, "M3: shader %u bytes, TLS %u, WLS %u not supported\n", binary.size, info.tls_size,
                info.wls_size);
        return 1;
    }

    static uint8_t pool[3 * kPage];
    memcpy(pool + kOffShader, binary.data, binary.size);
    const uint64_t out_va = kGpuVa + kOffOut;
    memcpy(pool + kOffPush, &out_va, sizeof(out_va));
    const struct mfmali_compute c = {.shader_va = kGpuVa + kOffShader, .rsd_va = kGpuVa + kOffRsd,
                                     .tls_va = kGpuVa + kOffTls, .push_va = kGpuVa + kOffPush,
                                     .groups = {1, 1, 1}, .local = {kLocal, 1, 1}, .job_index = 1};
    mfmali_emit_compute(pool + kOffJob, pool + kOffRsd, pool + kOffTls, &info, &c);

    pan_disassemble(stderr, binary.data, binary.size, kGpuId, false);
    struct pandecode_context *dec = pandecode_create_context(true);
    pandecode_inject_mmap(dec, kGpuVa, pool, sizeof(pool), "m3");
    pandecode_jc(dec, kGpuVa + kOffJob, kGpuId);
    pandecode_destroy_context(dec);

    struct mali_image h = {.base_va = kGpuVa, .pages = 3, .head_offset = kOffJob,
                           .out_offset = kOffOut, .out_bytes = kLocal * 4};
    memcpy(h.magic, MALI_IMAGE_MAGIC, sizeof(h.magic));
    const uint32_t relocs[] = {kOffRsd + MFMALI_RSD_SHADER_FIELD, kOffJob + mfmali_job_address_fields[0],
                               kOffJob + mfmali_job_address_fields[1], kOffJob + mfmali_job_address_fields[2],
                               kOffPush};
    h.relocs = sizeof(relocs) / sizeof(relocs[0]);
    memcpy(h.reloc, relocs, sizeof(relocs));
    uint32_t expected[kLocal];
    for (unsigned i = 0; i < kLocal; ++i) expected[i] = i * 3u + 0x1000u;
    if (!mali_image_relocs_complete(pool, kGpuVa, sizeof(pool), kOffShader, &h) ||
        !mali_image_write(argv[1], &h, pool, expected))
        return 1;
    printf("M3: %s, shader %u bytes, work registers %u, FAU words %u\n", argv[1], binary.size, info.work_reg_count,
           info.fau.count);
    util_dynarray_fini(&binary);
    ralloc_free(nir);
    glsl_type_singleton_decref();
    return 0;
}
