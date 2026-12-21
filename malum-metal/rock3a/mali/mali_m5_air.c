/* Mali-G52 milestone M5 image generator (host tool): one Metal compute kernel from AIR bitcode on the GPU.
 *
 * AIR -> air2nir (as mfcpu) -> mfmali_lower_buffers -> Mesa's Bifrost compiler -> one compute job, linked
 * for the MalumRock3aMali pool (GPU VA 0x01000000, image format mali_image.h). Each buffer slot up to the
 * highest one the kernel uses gets one page: slot 0 the parameters, the others pseudo-random bytes. The expected output is what the CPU
 * back end (mfcpu) computes for the same kernel, dispatch and buffers on the host, so the board compares
 * the GPU against the CPU reference byte for byte.
 * usage: mali_m5_air FILE.bc FUNCTION GX GY GZ PARAMS_HEX OUT.img
 *   G*: threadgroups per dimension; PARAMS_HEX: up to 64 little-endian 32-bit words for slot 0. */
#include "air2nir.h"
#include "compiler/glsl_types.h"
#include "compiler/nir/nir.h"
#include "compiler/pan_compiler.h"
#include "lib/wrap.h"
#include "mali_image.h"
#include "mfcpu_mem.h"
#include "mfcs.h"
#include "mfmali_job.h"
#include "mfmali_nir.h"
#include "util/u_dynarray.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

enum {
    kPage = 4096,
    kArch = 7,
    kOffJob = 0x000,
    kOffRsd = 0x100,
    kOffTls = 0x180,
    kOffPush = 0x1c0,
    kOffShader = 1 * kPage,
    kOffSlot0 = 2 * kPage, /* slot n at kOffSlot0 + n * kPage */
    kMaxSlots = 14, /* the AS0 pool holds 16 pages */
};
static const uint64_t kGpuVa = 0x01000000ull;
static const uint64_t kGpuId = 0x74021000ull;

static void *read_file(const char *path, size_t *size) {
    FILE *f = fopen(path, "rb");
    if (!f) return NULL;
    fseek(f, 0, SEEK_END);
    *size = (size_t)ftell(f);
    fseek(f, 0, SEEK_SET);
    void *p = malloc(*size);
    if (p && fread(p, 1, *size, f) != *size) {
        free(p);
        p = NULL;
    }
    fclose(f);
    return p;
}

/* CPU reference: the same kernel through mfcs on the host, over copies of the buffers. */
static int cpu_reference(const void *bc, size_t size, const char *name, uint8_t *slots, unsigned nslots,
                         const uint32_t groups[3], const uint32_t local[3]) {
    char err[512] = "";
    struct mfcs_pipeline *p = mfcs_pipeline_create(bc, size, name, NULL, err, sizeof(err));
    if (!p) {
        fprintf(stderr, "M5: CPU pipeline: %s\n", err);
        return 0;
    }
    struct mfcs_bindings bind;
    memset(&bind, 0, sizeof(bind));
    for (unsigned s = 0; s < nslots; ++s) {
        uint32_t va = 0;
        bind.buffers[s].handle = mfcpu_mem_register(slots + s * kPage, kPage, &va);
        bind.buffers[s].va = va;
        bind.buffers[s].size = kPage;
    }
    const int ok = mfcs_dispatch(p, &bind, groups, local, NULL, err, sizeof(err));
    for (unsigned s = 0; s < nslots; ++s) mfcpu_mem_unregister(bind.buffers[s].handle);
    mfcs_pipeline_destroy(p);
    if (!ok) fprintf(stderr, "M5: CPU dispatch: %s\n", err);
    return ok;
}

int main(int argc, char **argv) {
    if (argc != 8) {
        fprintf(stderr, "usage: %s FILE.bc FUNCTION GX GY GZ PARAMS_HEX OUT.img\n", argv[0]);
        return 2;
    }
    size_t size = 0;
    void *bc = read_file(argv[1], &size);
    const uint32_t groups[3] = {(uint32_t)atoi(argv[3]), (uint32_t)atoi(argv[4]), (uint32_t)atoi(argv[5])};
    if (!bc || !groups[0] || !groups[1] || !groups[2]) {
        fprintf(stderr, "M5: cannot read %s or bad grid\n", argv[1]);
        return 1;
    }
    glsl_type_singleton_init_or_ref();
    mfcs_init(0);

    char err[512] = "";
    struct mf_air_varyings varyings;
    struct mf_air_info air;
    memset(&varyings, 0, sizeof(varyings));
    memset(&air, 0, sizeof(air));
    nir_shader *nir = mf_air_to_nir(NULL, bc, size, argv[2], NULL, &varyings, &air, err, sizeof(err));
    if (!nir) {
        fprintf(stderr, "M5: air2nir: %s\n", err);
        return 1;
    }
    const uint32_t local[3] = {nir->info.workgroup_size[0], nir->info.workgroup_size[1], nir->info.workgroup_size[2]};
    uint32_t used = 0;
    if (!mfmali_lower_buffers(nir, &used, err, sizeof(err))) {
        fprintf(stderr, "M5: %s\n", err);
        return 1;
    }
    unsigned nslots = 0;
    while (nslots < 32 && (used >> nslots)) ++nslots;
    if (nslots > kMaxSlots) {
        fprintf(stderr, "M5: kernel uses buffer slots 0x%x, the image holds %u\n", used, kMaxSlots);
        return 1;
    }
    const unsigned pages = 2 + nslots;
    struct pan_compile_inputs inputs = {.arch = kArch, .fau.reserved = 2 * MFMALI_MAX_BUFFERS};
    struct pan_shader_info info = {0};
    pan_preprocess_nir(nir, kArch);
    pan_postprocess_nir(nir, &inputs, &info);
    struct util_dynarray binary = UTIL_DYNARRAY_INIT;
    pan_shader_compile(nir, &inputs, &binary, &info);
    if (!binary.size || binary.size > kPage || info.tls_size || info.wls_size) {
        fprintf(stderr, "M5: shader %u bytes, TLS %u, WLS %u not supported\n", binary.size, info.tls_size,
                info.wls_size);
        return 1;
    }

    static uint8_t pool[MALI_IMAGE_MAX_PAGES * kPage];
    memcpy(pool + kOffShader, binary.data, binary.size);
    uint8_t *slots = pool + kOffSlot0;
    uint32_t seed = 0x12345678u;
    for (unsigned i = 0; nslots && i < (nslots - 1) * kPage; ++i) {
        seed = seed * 1664525u + 1013904223u;
        slots[kPage + i] = (uint8_t)(seed >> 24);
    }
    const char *hex = argv[6];
    for (unsigned w = 0; w < 64 && *hex; ++w) {
        char *end;
        const uint32_t v = (uint32_t)strtoul(hex, &end, 16);
        memcpy(slots + w * 4, &v, 4);
        hex = *end == ',' ? end + 1 : end;
    }
    for (unsigned s = 0; s < MFMALI_MAX_BUFFERS; ++s) {
        const uint64_t va = s < nslots ? kGpuVa + kOffSlot0 + s * kPage : 0;
        memcpy(pool + kOffPush + s * 8, &va, 8);
    }
    static uint8_t expected[kMaxSlots * kPage];
    const uint32_t out_bytes = nslots * kPage;
    memcpy(expected, slots, out_bytes);
    if (!cpu_reference(bc, size, argv[2], expected, nslots, groups, local)) return 1;

    const struct mfmali_compute c = {.shader_va = kGpuVa + kOffShader, .rsd_va = kGpuVa + kOffRsd,
                                     .tls_va = kGpuVa + kOffTls, .push_va = kGpuVa + kOffPush,
                                     .groups = {groups[0], groups[1], groups[2]},
                                     .local = {local[0], local[1], local[2]}, .job_index = 1};
    mfmali_emit_compute(pool + kOffJob, pool + kOffRsd, pool + kOffTls, &info, &c);
    pan_disassemble(stderr, binary.data, binary.size, kGpuId, false);
    struct pandecode_context *dec = pandecode_create_context(true);
    pandecode_inject_mmap(dec, kGpuVa, pool, pages * kPage, "m5");
    pandecode_jc(dec, kGpuVa + kOffJob, kGpuId);
    pandecode_destroy_context(dec);

    /* Compare every slot: inputs must stay unchanged, outputs must match the CPU byte for byte. */
    struct mali_image h = {.base_va = kGpuVa, .pages = pages, .head_offset = kOffJob,
                           .out_offset = kOffSlot0, .out_bytes = out_bytes};
    memcpy(h.magic, MALI_IMAGE_MAGIC, sizeof(h.magic));
    uint32_t n = 0;
    h.reloc[n++] = kOffRsd + MFMALI_RSD_SHADER_FIELD;
    for (unsigned i = 0; i < 3; ++i) h.reloc[n++] = kOffJob + mfmali_job_address_fields[i];
    for (unsigned s = 0; s < nslots; ++s) h.reloc[n++] = kOffPush + s * 8; /* 4 + 14 <= MALI_IMAGE_MAX_RELOCS */
    h.relocs = n;
    unsigned changed = 0;
    for (unsigned i = 0; i < out_bytes; ++i) changed += expected[i] != slots[i];
    if (!mali_image_relocs_complete(pool, kGpuVa, pages * kPage, kOffShader, &h) ||
        !mali_image_write(argv[7], &h, pool, expected))
        return 1;
    printf("M5: %s %s, shader %u bytes, %u work registers, workgroup %ux%ux%u x %ux%ux%u, CPU changed %u bytes\n",
           argv[7], argv[2], binary.size, info.work_reg_count, local[0], local[1], local[2], groups[0], groups[1],
           groups[2], changed);
    util_dynarray_fini(&binary);
    ralloc_free(nir);
    free(bc);
    return 0;
}
