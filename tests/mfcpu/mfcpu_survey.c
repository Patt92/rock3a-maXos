/* mfcpu coverage survey: every AIR function that air2nir translates is prepared, compiled to
 * mfcpu bytecode and run once over 16 lanes with zeroed inputs and no resources bound.
 * usage: mfcpu_survey OUT.txt DIR...   Lists what fails to compile or faults at run time. */
#include <dirent.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "air2nir.h"
#include "compiler/nir/nir.h"
#include "mfcpu.h"
#include "mfcpu_internal.h"

static void census_line(const char *op, unsigned bits, unsigned sbits, uint64_t calls, void *ctx) {
    fprintf((FILE *)ctx, "EVAL    %-24s %2u from %2u: %llu calls\n", op, bits, sbits, (unsigned long long)calls);
}

static void *read_file(const char *path, size_t *size) {
    FILE *f = fopen(path, "rb");
    if (!f) return NULL;
    fseek(f, 0, SEEK_END);
    *size = (size_t)ftell(f);
    fseek(f, 0, SEEK_SET);
    void *p = malloc(*size);
    if (p && fread(p, 1, *size, f) != *size) { free(p); p = NULL; }
    fclose(f);
    return p;
}

static int cmp_name(const void *a, const void *b) { return strcmp(*(char *const *)a, *(char *const *)b); }

int main(int argc, char **argv) {
    if (argc < 3) { fprintf(stderr, "usage: %s OUT.txt DIR...\n", argv[0]); return 2; }
    glsl_type_singleton_init_or_ref();
    FILE *out = fopen(argv[1], "w");
    unsigned translated = 0, compiled = 0, ran = 0;
    static struct mf_air_constants ones;
    for (unsigned k = 0; k < MF_AIR_MAX_FUNCTION_CONSTANTS; k++) { const uint8_t one = 1; mf_air_constant_set(&ones, k, &one, 1); }
    for (int d = 2; d < argc; d++) {
        DIR *dir = opendir(argv[d]);
        if (!dir) { perror(argv[d]); return 1; }
        char *names[1024];
        unsigned n = 0;
        struct dirent *e;
        while ((e = readdir(dir)) && n < 1024) {
            size_t l = strlen(e->d_name);
            if (l > 3 && !strcmp(e->d_name + l - 3, ".bc")) names[n++] = strndup(e->d_name, l - 3);
        }
        closedir(dir);
        qsort(names, n, sizeof(names[0]), cmp_name);
        for (unsigned i = 0; i < n; i++) {
            char path[2048];
            snprintf(path, sizeof(path), "%s/%s.bc", argv[d], names[i]);
            size_t size;
            void *bc = read_file(path, &size);
            for (int variant = 0; bc && variant < 2; variant++) {
                struct mf_air_varyings v = {0};
                struct mf_air_info info;
                char err[512] = "";
                nir_shader *s = mf_air_to_nir(NULL, bc, size, names[i], variant ? &ones : NULL, &v, &info, err, sizeof(err));
                if (!s) continue;
                translated++;
                mfcpu_prepare(s);
                struct mfcpu_prog *p = mfcpu_compile(s, err, sizeof(err));
                ralloc_free(s);
                if (!p) { fprintf(out, "COMPILE %-44s v%d %s\n", names[i], variant, err); continue; }
                compiled++;
                const unsigned lanes = 16;
                struct mfcpu_env env = {.lanes = lanes, .err = err, .err_size = sizeof(err)};
                uint32_t *vals = calloc((size_t)p->slots + 1, lanes * 4);
                uint8_t active[16];
                memset(active, 1, sizeof(active));
                uint8_t *scratch = calloc(lanes, p->scratch_bytes + 1);
                static uint8_t shared[65536];
                env.vals = vals;
                env.active = active;
                env.scratch = scratch;
                env.shared = shared;
                env.shared_size = sizeof(shared);
                err[0] = 0;
                if (mfcpu_run(p, &env)) {
                    ran++;
                    fprintf(out, "OK      %-44s v%d %u instructions, %u slots\n", names[i], variant, p->count, p->slots);
                } else {
                    fprintf(out, "RUN     %-44s v%d %s\n", names[i], variant, err);
                }
                free(vals);
                free(scratch);
                mfcpu_prog_free(p);
            }
            free(bc);
            free(names[i]);
        }
    }
    mfcpu_alu_census(census_line, out);
    fclose(out);
    printf("translated %u, compiled %u, ran %u\n", translated, compiled, ran);
    glsl_type_singleton_decref();
    return 0;
}
