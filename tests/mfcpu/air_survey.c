/* AIR -> NIR coverage survey for the ROCK 3A CPU shader back end (mfcpu), host build.
 *
 * usage: air_survey OUT.txt DIR...   (DIR holds <function>.bc from metallib.py extract-all)
 * Translates every function twice (no function constants; every constant = 1) and records which
 * fail and why, plus how often each NIR ALU op, intrinsic, texture op and deref mode occurs in the
 * functions that translate. The interpreter must implement every entry of those tables. */
#include <dirent.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "air2nir.h"
#include "compiler/nir/nir.h"

#define MAX_KEYS 2048
static struct { char key[96]; unsigned count; } table[MAX_KEYS];
static unsigned keys;

static void bump(const char *kind, const char *name) {
    char key[96];
    snprintf(key, sizeof(key), "%s %s", kind, name);
    for (unsigned i = 0; i < keys; i++)
        if (!strcmp(table[i].key, key)) { table[i].count++; return; }
    if (keys < MAX_KEYS) { snprintf(table[keys].key, sizeof(table[keys].key), "%s", key); table[keys++].count = 1; }
}

static void count(nir_shader *s) {
    nir_foreach_function_impl(impl, s) {
        nir_foreach_block(block, impl) {
            nir_foreach_instr(instr, block) {
                switch (instr->type) {
                case nir_instr_type_alu: {
                    nir_alu_instr *a = nir_instr_as_alu(instr);
                    char n[64];
                    snprintf(n, sizeof(n), "%s.%u", nir_op_infos[a->op].name, a->def.bit_size);
                    bump("alu", n);
                    break;
                }
                case nir_instr_type_intrinsic:
                    bump("intr", nir_intrinsic_infos[nir_instr_as_intrinsic(instr)->intrinsic].name);
                    break;
                case nir_instr_type_tex: {
                    nir_tex_instr *t = nir_instr_as_tex(instr);
                    char n[64];
                    snprintf(n, sizeof(n), "%u.dim%u%s", t->op, t->sampler_dim, t->is_array ? ".array" : "");
                    bump("tex", n);
                    break;
                }
                case nir_instr_type_deref: {
                    char n[32];
                    snprintf(n, sizeof(n), "mode0x%x", nir_instr_as_deref(instr)->modes);
                    bump("deref", n);
                    break;
                }
                case nir_instr_type_jump:
                    bump("jump", "any");
                    break;
                case nir_instr_type_phi:
                    bump("phi", "any");
                    break;
                default:
                    bump("instr", "other");
                }
            }
        }
        nir_foreach_function_temp_variable(var, impl) bump("var", "function_temp");
    }
    nir_foreach_variable_in_shader(var, s) {
        char n[32];
        snprintf(n, sizeof(n), "mode0x%x", var->data.mode);
        bump("var", n);
    }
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
static int cmp_count(const void *a, const void *b) {
    const unsigned ca = ((const unsigned *)((const char *)a + 96))[0], cb = ((const unsigned *)((const char *)b + 96))[0];
    return ca < cb ? 1 : ca > cb ? -1 : strcmp(a, b);
}

int main(int argc, char **argv) {
    if (argc < 3) { fprintf(stderr, "usage: %s OUT.txt DIR...\n", argv[0]); return 2; }
    glsl_type_singleton_init_or_ref();
    FILE *out = fopen(argv[1], "w");
    if (!out) { perror(argv[1]); return 1; }
    static struct mf_air_constants ones;
    for (unsigned k = 0; k < MF_AIR_MAX_FUNCTION_CONSTANTS; k++) { const uint8_t one = 1; mf_air_constant_set(&ones, k, &one, 1); }
    unsigned total = 0, ok = 0, ok1 = 0;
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
        unsigned dok = 0;
        for (unsigned i = 0; i < n; i++) {
            char path[2048];
            snprintf(path, sizeof(path), "%s/%s.bc", argv[d], names[i]);
            size_t size;
            void *bc = read_file(path, &size);
            if (!bc) { fprintf(out, "FAIL  %s/%s unreadable\n", argv[d], names[i]); continue; }
            for (int variant = 0; variant < 2; variant++) {
                struct mf_air_varyings v = {0};
                struct mf_air_info info;
                char err[512] = "";
                nir_shader *s = mf_air_to_nir(NULL, bc, size, names[i], variant ? &ones : NULL, &v, &info, err, sizeof(err));
                if (s) {
                    count(s);
                    ralloc_free(s);
                }
                if (!variant) {
                    total++;
                    ok += !!s, dok += !!s;
                    fprintf(out, "%s %-48s %s\n", s ? "OK  " : "FAIL", names[i], s ? "" : err);
                } else {
                    ok1 += !!s;
                    if (!s) fprintf(out, "FAIL1 %-47s %s\n", names[i], err);
                }
            }
            free(bc);
            free(names[i]);
        }
        printf("%s: %u / %u translate\n", argv[d], dok, n);
    }
    qsort(table, keys, sizeof(table[0]), cmp_count);
    fprintf(out, "\n== NIR usage (both variants) ==\n");
    for (unsigned i = 0; i < keys; i++) fprintf(out, "%8u %s\n", table[i].count, table[i].key);
    fclose(out);
    printf("total: %u / %u translate, %u with all constants = 1; %u distinct NIR entries\n", ok, total, ok1, keys);
    glsl_type_singleton_decref();
    return 0;
}
