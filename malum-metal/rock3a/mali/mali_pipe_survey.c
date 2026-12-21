/* Host survey of mfmali_pipe.c: compiles vertex/fragment function pairs from extracted AIR (metallib.py
 * extract-all) for the Mali-G52 exactly as the Metal plug-in does at translation, and prints per pair
 * whether it compiles and why not. A compiler abort shows which pair caused it (the line before).
 * usage: mali_pipe_survey AIRDIR VS FS [VS FS ...] REPORT.txt   (built by build-rock3a-mali-m3.py survey)
 *        mali_pipe_survey AIRDIR PIPE.bin REPORT.txt   a pipeline whose constants the plug-in dumped
 *                                                      (/private/tmp/mfmali-pipe-N.bin, mfcpu_pass.c) */
#include "air2nir.h"
#include "compiler/glsl_types.h"
#include "mfcs.h"
#include "mfmali_pipe.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static void *slurp(const char *dir, const char *name, size_t *size) {
    char path[1024];
    snprintf(path, sizeof(path), "%s/%s.bc", dir, name);
    FILE *f = fopen(path, "rb");
    if (!f) return NULL;
    fseek(f, 0, SEEK_END);
    *size = (size_t)ftell(f);
    fseek(f, 0, SEEK_SET);
    void *p = malloc(*size);
    if (p && fread(p, 1, *size, f) != *size) p = NULL;
    fclose(f);
    return p;
}

static void air_constants(const struct mfcs_constants *in, struct mf_air_constants *out) {
    memset(out, 0, sizeof(*out));
    for (unsigned i = 0; i < MFCS_MAX_FUNCTION_CONSTANTS; i++)
        if (in->set[i / 64] >> (i % 64) & 1) mf_air_constant_set(out, i, in->bytes[i], MF_AIR_FC_BYTES);
}

/* One dumped pipeline: names and constants from PIPE.bin. */
static int dumped_pipeline(const char *dir, const char *dump, const char *report_path) {
    FILE *f = fopen(dump, "rb");
    char magic[8], names[2][64];
    uint32_t has[2];
    static struct mfcs_constants vc, fc;
    if (!f || fread(magic, 8, 1, f) != 1 || memcmp(magic, "MFPIPE01", 8) || fread(names, sizeof(names), 1, f) != 1 ||
        fread(has, sizeof(has), 1, f) != 1 || fread(&vc, sizeof(vc), 1, f) != 1 || fread(&fc, sizeof(fc), 1, f) != 1) {
        fprintf(stderr, "%s is not a pipeline dump\n", dump);
        return 1;
    }
    fclose(f);
    static struct mf_air_constants vac, fac;
    air_constants(&vc, &vac);
    air_constants(&fc, &fac);
    size_t vs_size = 0, fs_size = 0;
    void *vs = slurp(dir, names[0], &vs_size), *fs = slurp(dir, names[1], &fs_size);
    if (!vs || !fs) {
        fprintf(stderr, "no bitcode for %s / %s\n", names[0], names[1]);
        return 1;
    }
    struct mfrp_pipeline_desc d;
    memset(&d, 0, sizeof(d));
    d.vs_bitcode = vs, d.vs_size = vs_size, d.vs_name = names[0];
    d.fs_bitcode = fs, d.fs_size = fs_size, d.fs_name = names[1];
    d.rasterization_enabled = 1;
    d.color[0].pixel_format = 115; /* WindowServer's RGBA16Float */
    char err[256] = "";
    printf("pipeline %s/%s (constants %u/%u)\n", names[0], names[1], has[0], has[1]);
    fflush(stdout);
    struct mfmali_program *p = mfmali_program_build(&d, has[0] ? &vac : NULL, has[1] ? &fac : NULL, err, sizeof(err));
    FILE *r = fopen(report_path, "w");
    if (!r) return 1;
    fprintf(r, "%s/%s: %s\n", names[0], names[1], p ? "ok" : err);
    fclose(r);
    mfmali_program_free(p);
    return 0;
}

int main(int argc, char **argv) {
    if (argc == 4 && strstr(argv[2], ".bin")) {
        glsl_type_singleton_init_or_ref();
        return dumped_pipeline(argv[1], argv[2], argv[3]);
    }
    if (argc < 5 || (argc - 3) % 2) {
        fprintf(stderr, "usage: %s AIRDIR VS FS [VS FS ...] REPORT.txt\n", argv[0]);
        return 2;
    }
    glsl_type_singleton_init_or_ref();
    FILE *report = fopen(argv[argc - 1], "w");
    if (!report) return 1;
    unsigned ok = 0, total = 0;
    for (int i = 2; i + 1 < argc - 1; i += 2, ++total) {
        size_t vs_size = 0, fs_size = 0;
        void *vs = slurp(argv[1], argv[i], &vs_size), *fs = slurp(argv[1], argv[i + 1], &fs_size);
        printf("pair %s/%s\n", argv[i], argv[i + 1]);
        fflush(stdout);
        char err[256] = "";
        struct mfmali_program *p = NULL;
        if (vs && fs) {
            struct mfrp_pipeline_desc d;
            memset(&d, 0, sizeof(d));
            d.vs_bitcode = vs;
            d.vs_size = vs_size;
            d.vs_name = argv[i];
            d.fs_bitcode = fs;
            d.fs_size = fs_size;
            d.fs_name = argv[i + 1];
            d.rasterization_enabled = 1;
            p = mfmali_program_build(&d, NULL, NULL, err, sizeof(err));
        } else {
            snprintf(err, sizeof(err), "missing bitcode");
        }
        fprintf(report, "%s/%s: %s\n", argv[i], argv[i + 1], p ? "ok" : err);
        if (p) {
            fprintf(report, "  vs %u bytes, fs %u bytes, fau %u/%u words, work registers %u/%u\n", p->vs.code_bytes,
                    p->fs.code_bytes, p->vs.info.fau.count, p->fs.info.fau.count, p->vs.info.work_reg_count,
                    p->fs.info.work_reg_count);
            fprintf(report, "  fs textures 0x%x samplers 0x%x inline %u (slot %u), sampler count %u\n",
                    p->fs.air.texture_mask, p->fs.air.sampler_mask, p->fs.air.inline_sampler_count,
                    p->fs.inline_slot[0], p->fs.info.sampler_count);
            const struct pan_varying_layout *ls[2] = {&p->layout, &p->fs.info.varyings.formats};
            for (unsigned k = 0; k < 2; ++k)
                for (unsigned v = 0; v < ls[k]->count; ++v)
                    fprintf(report, "  %s slot %u: location %u type 0x%x comps %u section %u offset %d\n",
                            k ? "fs" : "vs", v, ls[k]->slots[v].location, ls[k]->slots[v].alu_type,
                            ls[k]->slots[v].ncomps, ls[k]->slots[v].section, ls[k]->slots[v].offset);
            ok++;
        }
        mfmali_program_free(p);
        free(vs);
        free(fs);
    }
    static const unsigned types[3] = {nir_type_float32, nir_type_uint32, nir_type_int32};
    for (unsigned k = 0; k < 3; ++k) {
        char err[256] = "";
        const struct mfmali_program *pre = mfmali_preload_program(types[k], err, sizeof(err));
        fprintf(report, "preload type 0x%x: %s (fs output 0x%x)\n", types[k], pre ? "ok" : err,
                pre ? pre->fs.info.bifrost.blend[0].type : 0);
    }
    fprintf(report, "%u of %u pairs compile\n", ok, total);
    fclose(report);
    printf("%u of %u pairs compile\n", ok, total);
    return 0;
}
