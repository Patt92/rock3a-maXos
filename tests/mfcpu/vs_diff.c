/* vs_diff - a vertex function from a pipeline the Metal plug-in dumped (/private/tmp/mfmali-pipe-N.bin,
 * mfcpu_pass.c) run by mfcpu twice over the same random attributes, buffers and vertex ids: with mfcpu's
 * native ALU operations and with every operation through NIR's constant evaluator
 * (mfcpu_alu_force_reference). Prints the outputs that differ; a difference is a native-operation bug.
 *        vs_diff AIRDIR EMPTY.bin   a draw the plug-in dumped (/private/tmp/mfcpu-empty.bin, mfcpu_draw.c): its
 *                                   buffers and vertex ids, the positions printed for every vertex
 * usage: vs_diff AIRDIR PIPE.bin [SLOT=f,f,... ...]   buffers SLOT start with these floats (the rest zero, and
 *        all buffers zero once any is given); then the position of vertices 0..5 is printed as well */
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "air2nir.h"
#include "compiler/nir/nir.h"
#include "mfcpu.h"
#include "mfcpu_internal.h"
#include "mfcpu_render.h"
#include "mfcs.h"

#define LANES 16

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

static uint32_t rnd(void) {
    static uint32_t x = 12345;
    x ^= x << 13, x ^= x >> 17, x ^= x << 5;
    return x;
}

/* A plausible value: small floats (as float bits or, half the time, two halves). */
static uint32_t value(void) {
    const float f = ((int)(rnd() % 2000) - 1000) / 500.0f;
    uint32_t bits;
    memcpy(&bits, &f, 4);
    return (rnd() & 1) ? bits : (mfcpu_float_to_half(f) | mfcpu_float_to_half(f * 0.5f) << 16);
}

int main(int argc, char **argv) {
    if (argc < 3) {
        fprintf(stderr, "usage: %s AIRDIR PIPE.bin [SLOT=f,f,...]\n", argv[0]);
        return 2;
    }
    FILE *f = fopen(argv[2], "rb");
    char magic[8], names[2][64];
    uint32_t has[2] = {0, 0}, params[4] = {0, 6, 0, 0};
    static struct mfcs_constants vc, fc;
    static uint8_t empty_buf[MFCPU_MAX_BUFFERS][65536];
    static uint32_t empty_size[MFCPU_MAX_BUFFERS];
    bool empty = false;
    if (!f || fread(magic, 8, 1, f) != 1 || fread(names, sizeof(names), 1, f) != 1) return fprintf(stderr, "bad dump\n"), 1;
    if (!memcmp(magic, "MFEMPTY1", 8)) {
        empty = true;
        if (fread(has, 4, 1, f) != 1 || fread(&vc, sizeof(vc), 1, f) != 1 || fread(params, sizeof(params), 1, f) != 1)
            return fprintf(stderr, "bad dump\n"), 1;
        uint32_t slot, bytes;
        while (fread(&slot, 4, 1, f) == 1 && fread(&bytes, 4, 1, f) == 1 && slot < MFCPU_MAX_BUFFERS && bytes <= 65536) {
            if (fread(empty_buf[slot], 1, bytes, f) != bytes) break;
            empty_size[slot] = bytes;
        }
    } else if (memcmp(magic, "MFPIPE01", 8) || fread(has, sizeof(has), 1, f) != 1 || fread(&vc, sizeof(vc), 1, f) != 1 ||
               fread(&fc, sizeof(fc), 1, f) != 1) {
        return fprintf(stderr, "bad dump\n"), 1;
    }
    fclose(f);
    static struct mf_air_constants ac;
    for (unsigned i = 0; i < MFCS_MAX_FUNCTION_CONSTANTS; i++)
        if (vc.set[i / 64] >> (i % 64) & 1) mf_air_constant_set(&ac, i, vc.bytes[i], MF_AIR_FC_BYTES);
    mfcs_init(0);
    size_t size = 0;
    void *bc = slurp(argv[1], names[0], &size);
    if (!bc) return fprintf(stderr, "no %s\n", names[0]), 1;
    char err[512] = "";
    struct mf_air_varyings vary;
    memset(&vary, 0, sizeof(vary));
    struct mf_air_info info;
    struct mfcs_sampler inl[MFCPU_INLINE_SAMPLERS];
    if (getenv("VS_DIFF_NIR")) { /* the translated NIR, before mfcpu's own lowering */
        struct mf_air_varyings v2;
        struct mf_air_info i2;
        memset(&v2, 0, sizeof(v2));
        nir_shader *ns = mf_air_to_nir(NULL, bc, size, names[0], has[0] ? &ac : NULL, &v2, &i2, err, sizeof(err));
        if (ns) nir_print_shader(ns, stdout);
        return 0;
    }
    struct mfcpu_prog *p = mfcpu_translate(bc, size, names[0], has[0] ? &ac : NULL, NULL, 0, &vary, &info, inl, err,
                                           sizeof(err));
    if (!p) return fprintf(stderr, "%s: %s\n", names[0], err), 1;
    printf("%s: %u instructions, inputs 0x%llx, outputs 0x%llx\n", names[0], p->count,
           (unsigned long long)p->inputs_read, (unsigned long long)p->outputs_written);
    static uint8_t bufmem[MFCPU_MAX_BUFFERS][4096];
    struct mfcpu_buf bufs[MFCPU_MAX_BUFFERS];
    for (unsigned b = 0; b < MFCPU_MAX_BUFFERS; b++) {
        for (unsigned i = 0; i < 4096; i += 4) {
            const uint32_t x = value();
            memcpy(&bufmem[b][i], &x, 4);
        }
        bufs[b] = (struct mfcpu_buf){bufmem[b], 4096};
    }
    if (argc > 3 || empty) memset(bufmem, 0, sizeof(bufmem));
    for (unsigned b = 0; empty && b < MFCPU_MAX_BUFFERS; b++)
        if (empty_size[b]) bufs[b] = (struct mfcpu_buf){empty_buf[b], empty_size[b]};
    for (int a = 3; a < argc; a++) {
        unsigned slot = (unsigned)atoi(argv[a]);
        const char *at = strchr(argv[a], '=');
        for (unsigned i = 0; at && slot < MFCPU_MAX_BUFFERS && i < 1024; i++) {
            const float x = strtof(at + 1, NULL);
            memcpy(&bufmem[slot][4 * i], &x, 4);
            at = strchr(at + 1, ',');
        }
    }
    static uint32_t in[MFCPU_MAX_IO][4][LANES], out[2][MFCPU_MAX_IO][4][LANES];
    for (unsigned loc = 0; loc < MFCPU_MAX_IO; loc++)
        for (unsigned c = 0; c < 4; c++)
            for (unsigned l = 0; l < LANES; l++) in[loc][c][l] = value();
    uint32_t vid[LANES], zero[LANES] = {0};
    for (unsigned l = 0; l < LANES; l++) vid[l] = params[0] + l; /* non-indexed draws: vertex_start + i */
    for (int run = 0; run < 2; run++) {
        mfcpu_alu_force_reference = run == 1;
        struct mfcpu_env env;
        memset(&env, 0, sizeof(env));
        env.lanes = LANES;
        env.buffers = bufs;
        static struct mfcpu_image images[MFCS_MAX_TEXTURES];
        static struct mfcs_sampler samplers[MFCS_MAX_SAMPLERS + MFCPU_INLINE_SAMPLERS];
        env.images = images;
        env.samplers = samplers;
        env.sv[MFCPU_SV_VERTEX_ID] = vid;
        env.sv[MFCPU_SV_INSTANCE_ID] = zero;
        env.sv[MFCPU_SV_BASE_INSTANCE] = zero;
        env.sv[MFCPU_SV_BASE_VERTEX] = zero;
        uint32_t *vals = calloc((size_t)p->slots * LANES + 1, 4);
        uint8_t *scratch = p->scratch_bytes ? calloc(LANES, p->scratch_bytes) : NULL;
        uint8_t active[LANES];
        memset(active, 1, sizeof(active));
        env.vals = vals;
        env.scratch = scratch;
        env.active = active;
        env.err = err;
        env.err_size = sizeof(err);
        for (unsigned loc = 0; loc < MFCPU_MAX_IO; loc++)
            for (unsigned c = 0; c < 4; c++) {
                if (p->inputs_read >> loc & 1) env.inputs[loc][c] = in[loc][c];
                if (p->outputs_written >> loc & 1) env.outputs[loc][c] = out[run][loc][c];
            }
        if (!mfcpu_run(p, &env)) return fprintf(stderr, "run %d: %s\n", run, err), 1;
        free(vals);
        free(scratch);
    }
    for (unsigned l = 0; l < 6; l++) {
        float pos[4];
        for (unsigned c = 0; c < 4; c++) memcpy(&pos[c], &out[0][0][c][l], 4); /* VARYING_SLOT_POS = 0 */
        printf("vertex %u: position %g %g %g %g\n", l, pos[0], pos[1], pos[2], pos[3]);
    }
    unsigned diffs = 0;
    for (unsigned loc = 0; loc < MFCPU_MAX_IO; loc++)
        for (unsigned c = 0; c < 4; c++)
            for (unsigned l = 0; l < LANES; l++)
                if (out[0][loc][c][l] != out[1][loc][c][l] && diffs++ < 24) {
                    float a, b;
                    memcpy(&a, &out[0][loc][c][l], 4);
                    memcpy(&b, &out[1][loc][c][l], 4);
                    printf("output %u.%u lane %u: native 0x%08x (%g) reference 0x%08x (%g)\n", loc, c, l,
                           out[0][loc][c][l], a, out[1][loc][c][l], b);
                }
    printf("%u differing output values\n", diffs);
    return diffs != 0;
}
