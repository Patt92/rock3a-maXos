/* mfmali_cache.c - see mfmali_cache.h. */
#include "mfmali_cache.h"

#include "compiler/nir/nir.h"
#include "compiler/nir/nir_serialize.h"
#include "mfmali_pipe.h"
#include "util/blob.h"
#include "util/mesa-blake3.h"

#include <dlfcn.h>
#include <errno.h>
#ifdef __APPLE__
#include <mach-o/loader.h>
#endif
#include <limits.h>
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

static const char kMagic[8] = {'M', 'F', 'M', 'C', '0', '0', '0', '1'};
static const char kUserMagic[8] = {'M', 'F', 'M', 'C', '0', '0', '0', '2'};
static const char kVersion[] = "mfmali-cache 1 mesa-26.3.2 bifrost-v7";
enum { kMaxCode = 4u << 20 };

/* Everything the key covers, in one stream: hashed for the key, written out by mfmali_cache_dump_material. */
static bool key_material(nir_shader *s, const struct pan_compile_inputs *in, uint32_t noperspective, struct blob *b) {
    const uint64_t gpu = MFMALI_GPU_ID;
    const uint32_t words[5] = {(uint32_t)sizeof(struct pan_shader_info), in->arch, in->no_idvs, in->fau.reserved,
                               noperspective};
    blob_write_bytes(b, kVersion, sizeof(kVersion));
    blob_write_bytes(b, &gpu, sizeof(gpu));
    blob_write_bytes(b, words, sizeof(words));
    if (in->varying_layout) blob_write_bytes(b, in->varying_layout, sizeof(*in->varying_layout));
    blob_write_uint32(b, 0x4e495221u); /* "!RIN": the serialized NIR follows */
    nir_serialize(b, s, false);
    return !b->out_of_memory;
}

void mfmali_cache_key(nir_shader *s, const struct pan_compile_inputs *in, uint32_t noperspective,
                      uint8_t key[MFMALI_CACHE_KEY_BYTES]) {
    struct blob b;
    blob_init(&b);
    if (key_material(s, in, noperspective, &b))
        _mesa_blake3_compute(b.data, b.size, key);
    else
        memset(key, 0, MFMALI_CACHE_KEY_BYTES); /* an all-zero key is never stored */
    blob_finish(&b);
}

void mfmali_cache_dump_material(nir_shader *s, const struct pan_compile_inputs *in, uint32_t noperspective,
                                const char *path) {
    struct blob b;
    blob_init(&b);
    FILE *f = key_material(s, in, noperspective, &b) ? fopen(path, "wb") : NULL;
    if (f) {
        fwrite(b.data, b.size, 1, f);
        fclose(f);
    }
    blob_finish(&b);
}

static void digest(const uint32_t sizes[2], const struct pan_shader_info *info, const void *code,
                   uint8_t out[BLAKE3_OUT_LEN]) {
    struct mesa_blake3 ctx;
    _mesa_blake3_init(&ctx);
    _mesa_blake3_update(&ctx, sizes, 2 * sizeof(sizes[0]));
    _mesa_blake3_update(&ctx, info, sizeof(*info));
    _mesa_blake3_update(&ctx, code, sizes[1]);
    _mesa_blake3_final(&ctx, out);
}

static bool zero_key(const uint8_t key[MFMALI_CACHE_KEY_BYTES]) {
    for (unsigned i = 0; i < MFMALI_CACHE_KEY_BYTES; ++i)
        if (key[i]) return false;
    return true;
}

/* The bundle's Contents/Resources/mali-cache, found from this code's own image path. */
static char cache_dir[PATH_MAX];
static void find_cache_dir(void) {
#ifdef MFMALI_SURVEY
    const char *env = getenv("MFMALI_CACHE_DIR");
    if (env) snprintf(cache_dir, sizeof(cache_dir), "%s", env);
#else
    Dl_info info;
    if (!dladdr((const void *)&mfmali_cache_load, &info) || !info.dli_fname) return;
    char path[PATH_MAX];
    snprintf(path, sizeof(path), "%s", info.dli_fname);
    char *slash = strrchr(path, '/'); /* .../Contents/MacOS/<binary> */
    if (slash) *slash = 0;
    slash = strrchr(path, '/');
    if (!slash || strcmp(slash, "/MacOS")) return;
    *slash = 0;
    snprintf(cache_dir, sizeof(cache_dir), "%s/Resources/mali-cache", path);
#endif
}

static void file_name(char *out, size_t size, const char *dir, const uint8_t key[MFMALI_CACHE_KEY_BYTES],
                      const char *suffix) {
    char hex[2 * MFMALI_CACHE_KEY_BYTES + 1];
    for (unsigned i = 0; i < MFMALI_CACHE_KEY_BYTES; ++i)
        snprintf(hex + 2 * i, 3, "%02x", key[i]);
    snprintf(out, size, "%s/%s.%s", dir, hex, suffix);
}

/* The user's own cache, <DARWIN_USER_CACHE_DIR>/malum-mali: programs compiled on the board, kept over
 * restarts. confstr's directory belongs to the user (mode 0700) and is the one WindowServer's sandbox lets it
 * write. The survey uses MFMALI_USER_CACHE instead (tests). */
static char user_dir[PATH_MAX];
static void find_user_dir(void) {
    char base[PATH_MAX - 16] = "";
#ifdef MFMALI_SURVEY
    const char *env = getenv("MFMALI_USER_CACHE"); /* stands for DARWIN_USER_CACHE_DIR; files go to its malum-mali */
    if (env) snprintf(base, sizeof(base), "%s", env);
#elif defined(__APPLE__)
    const size_t n = confstr(_CS_DARWIN_USER_CACHE_DIR, base, sizeof(base));
    if (n > sizeof(base)) base[0] = 0;
#endif
    if (!base[0]) return;
    char dir[PATH_MAX];
    snprintf(dir, sizeof(dir), "%s/malum-mali", base);
    struct stat st;
    /* a program file is trusted like code of this process, so nobody else may be able to write it */
    if ((mkdir(dir, 0700) && errno != EEXIST) || lstat(dir, &st) || !S_ISDIR(st.st_mode) || st.st_uid != geteuid() ||
        (st.st_mode & 022))
        return;
    memcpy(user_dir, dir, sizeof(user_dir));
}
static bool have_user_dir(void) {
    static pthread_once_t once = PTHREAD_ONCE_INIT;
    pthread_once(&once, find_user_dir);
    return user_dir[0] != 0;
}

/* Reads one program file; `checked` files carry a BLAKE3 of everything after it, because a board that loses
 * power can leave a file of the right size with unwritten pages. */
static bool read_program(const char *path, bool checked, struct pan_shader_info *info, struct util_dynarray *bin) {
    FILE *f = fopen(path, "rb");
    if (!f) return false;
    char magic[8];
    uint8_t want[BLAKE3_OUT_LEN], have[BLAKE3_OUT_LEN];
    uint32_t sizes[2];
    struct pan_shader_info loaded;
    bool ok = fread(magic, sizeof(magic), 1, f) == 1 && !memcmp(magic, checked ? kUserMagic : kMagic, sizeof(magic)) &&
              (!checked || fread(want, sizeof(want), 1, f) == 1) && fread(sizes, sizeof(sizes), 1, f) == 1 &&
              sizes[0] == sizeof(loaded) && sizes[1] && sizes[1] <= kMaxCode &&
              fread(&loaded, sizeof(loaded), 1, f) == 1;
    void *code = ok ? util_dynarray_grow_bytes(bin, 1, sizes[1]) : NULL;
    ok = code && fread(code, sizes[1], 1, f) == 1 && fgetc(f) == EOF;
    fclose(f);
    if (ok && checked) {
        digest(sizes, &loaded, code, have);
        ok = !memcmp(want, have, sizeof(want));
    }
    if (!ok || loaded.stage > MESA_SHADER_FRAGMENT) {
        util_dynarray_clear(bin);
        return false;
    }
    *info = loaded;
    return true;
}

bool mfmali_cache_load(const uint8_t key[MFMALI_CACHE_KEY_BYTES], struct pan_shader_info *info,
                       struct util_dynarray *bin) {
    static pthread_once_t once = PTHREAD_ONCE_INIT;
    pthread_once(&once, find_cache_dir);
    if (zero_key(key)) return false;
    char path[PATH_MAX];
    if (cache_dir[0]) {
        file_name(path, sizeof(path), cache_dir, key, "bin");
        if (read_program(path, false, info, bin)) return true;
    }
    if (!have_user_dir()) return false;
    file_name(path, sizeof(path), user_dir, key, "bin");
    if (read_program(path, true, info, bin)) return true;
    unlink(path); /* damaged or from another layout of pan_shader_info: compiled and written again */
    return false;
}

/* Files are written under a private name first: another process of the user may read or write the same one. */
static void temporary_name(char *out, size_t size) {
    static uint32_t serial;
    snprintf(out, size, "%s/tmp-%d-%u", user_dir, (int)getpid(), __atomic_fetch_add(&serial, 1, __ATOMIC_RELAXED));
}

static bool write_program(const char *path, bool checked, const struct pan_shader_info *info, const void *code,
                          uint32_t code_bytes) {
    const uint32_t sizes[2] = {(uint32_t)sizeof(*info), code_bytes};
    uint8_t sum[BLAKE3_OUT_LEN];
    digest(sizes, info, code, sum);
    FILE *f = fopen(path, "wbx");
    if (!f) return false;
    bool ok = fwrite(checked ? kUserMagic : kMagic, sizeof(kMagic), 1, f) == 1 &&
              (!checked || fwrite(sum, sizeof(sum), 1, f) == 1) && fwrite(sizes, sizeof(sizes), 1, f) == 1 &&
              fwrite(info, sizeof(*info), 1, f) == 1 && fwrite(code, code_bytes, 1, f) == 1;
    return fclose(f) == 0 && ok;
}

void mfmali_cache_store(const uint8_t key[MFMALI_CACHE_KEY_BYTES], const struct pan_shader_info *info,
                        const void *code, uint32_t code_bytes) {
    if (zero_key(key) || !code_bytes || code_bytes > kMaxCode) return;
    char path[PATH_MAX];
#ifdef MFMALI_SURVEY
    const char *out = getenv("MFMALI_CACHE_OUT");
    if (out) {
        file_name(path, sizeof(path), out, key, "bin");
        unlink(path);
        if (write_program(path, false, info, code, code_bytes)) printf("cache: %s (%u bytes)\n", path, code_bytes);
    }
#endif
    if (!have_user_dir()) return;
    char tmp[PATH_MAX];
    file_name(path, sizeof(path), user_dir, key, "bin");
    temporary_name(tmp, sizeof(tmp));
    if (!write_program(tmp, true, info, code, code_bytes) || rename(tmp, path)) unlink(tmp);
}

/* ---- whole pipelines --------------------------------------------------------- */

static const char kProgramMagic[8] = {'M', 'F', 'M', 'P', '0', '0', '0', '1'};

/* What identifies the code that translates AIR here: the LC_UUID of the image this function is in. */
static uint8_t build_id[16];
static bool have_build_id;
static void find_build_id(void) {
#ifdef MFMALI_SURVEY
    const char *env = getenv("MFMALI_BUILD_ID"); /* tests: stands for the binary */
    snprintf((char *)build_id, sizeof(build_id), "%s", env ? env : "survey");
    have_build_id = true;
#elif defined(__APPLE__)
    Dl_info info;
    if (!dladdr((const void *)&mfmali_cache_load, &info) || !info.dli_fbase) return;
    const struct mach_header_64 *h = info.dli_fbase;
    if (h->magic != MH_MAGIC_64) return;
    const uint8_t *p = (const uint8_t *)(h + 1);
    for (uint32_t i = 0; i < h->ncmds; ++i) {
        const struct load_command *c = (const void *)p;
        if (c->cmd == LC_UUID) {
            memcpy(build_id, ((const struct uuid_command *)c)->uuid, sizeof(build_id));
            have_build_id = true;
            return;
        }
        p += c->cmdsize;
    }
#endif
}

static void hash_bytes(struct mesa_blake3 *h, const void *p, size_t size) {
    const uint64_t n = p ? size : UINT64_MAX; /* absent is not empty */
    _mesa_blake3_update(h, &n, sizeof(n));
    if (p && size) _mesa_blake3_update(h, p, size);
}
static void hash_name(struct mesa_blake3 *h, const char *s) {
    hash_bytes(h, s, s ? strlen(s) : 0);
}

bool mfmali_cache_program_key(const struct mfrp_pipeline_desc *d, const struct mf_air_constants *vs_fc,
                              const struct mf_air_constants *fs_fc, uint8_t key[MFMALI_CACHE_KEY_BYTES]) {
    static pthread_once_t once = PTHREAD_ONCE_INIT;
    pthread_once(&once, find_build_id);
    if (!have_build_id || !have_user_dir()) return false;
    struct mesa_blake3 h;
    _mesa_blake3_init(&h);
    _mesa_blake3_update(&h, kVersion, sizeof(kVersion));
    _mesa_blake3_update(&h, build_id, sizeof(build_id));
    /* everything mfmali_program_build reads of the description; blending is per draw (mfmali_draw.c) */
    uint32_t words[8 + MFRP_MAX_RTS] = {(uint32_t)sizeof(struct mfmali_program), d->sample_count, d->alpha_to_coverage,
                                        d->alpha_to_one, d->rasterization_enabled, d->depth_format, d->vs_linked_count,
                                        d->fs_linked_count};
    for (unsigned i = 0; i < MFRP_MAX_RTS; ++i)
        words[8 + i] = d->color[i].pixel_format;
    _mesa_blake3_update(&h, words, sizeof(words));
    hash_name(&h, d->vs_name);
    hash_bytes(&h, d->vs_bitcode, d->vs_size);
    hash_bytes(&h, vs_fc, sizeof(*vs_fc));
    hash_name(&h, d->fs_name);
    hash_bytes(&h, d->fs_bitcode, d->fs_size);
    hash_bytes(&h, fs_fc, sizeof(*fs_fc));
    for (unsigned k = 0; k < 2; ++k)
        for (unsigned i = 0; i < (k ? d->fs_linked_count : d->vs_linked_count); ++i) {
            const struct mfrp_linked_function *f = &(k ? d->fs_linked : d->vs_linked)[i];
            hash_name(&h, f->name);
            hash_bytes(&h, f->bitcode, f->size);
        }
    _mesa_blake3_final(&h, key);
    return true;
}

static void program_digest(const struct mfmali_program *p, const void *vs, const void *fs, uint8_t out[BLAKE3_OUT_LEN]) {
    struct mesa_blake3 h;
    _mesa_blake3_init(&h);
    _mesa_blake3_update(&h, p, sizeof(*p));
    _mesa_blake3_update(&h, vs, p->vs.code_bytes);
    _mesa_blake3_update(&h, fs, p->fs.code_bytes);
    _mesa_blake3_final(&h, out);
}

struct mfmali_program *mfmali_cache_load_program(const uint8_t key[MFMALI_CACHE_KEY_BYTES]) {
    char path[PATH_MAX];
    file_name(path, sizeof(path), user_dir, key, "prog");
    FILE *f = fopen(path, "rb");
    if (!f) return NULL;
    char magic[8];
    uint8_t want[BLAKE3_OUT_LEN], have[BLAKE3_OUT_LEN];
    struct mfmali_program *p = malloc(sizeof(*p));
    uint8_t *vs = NULL, *fs = NULL;
    bool ok = p && fread(magic, sizeof(magic), 1, f) == 1 && !memcmp(magic, kProgramMagic, sizeof(magic)) &&
              fread(want, sizeof(want), 1, f) == 1 && fread(p, sizeof(*p), 1, f) == 1 && p->vs.code_bytes &&
              p->vs.code_bytes <= kMaxCode && p->fs.code_bytes && p->fs.code_bytes <= kMaxCode;
    if (ok) {
        vs = malloc(p->vs.code_bytes);
        fs = malloc(p->fs.code_bytes);
        ok = vs && fs && fread(vs, p->vs.code_bytes, 1, f) == 1 && fread(fs, p->fs.code_bytes, 1, f) == 1 &&
             fgetc(f) == EOF;
    }
    fclose(f);
    if (ok) {
        program_digest(p, vs, fs, have);
        ok = !memcmp(want, have, sizeof(want));
    }
    if (!ok) {
        free(vs);
        free(fs);
        free(p);
        unlink(path); /* damaged: built and written again */
        return NULL;
    }
    p->vs.code = vs;
    p->fs.code = fs;
    return p;
}

void mfmali_cache_store_program(const uint8_t key[MFMALI_CACHE_KEY_BYTES], const struct mfmali_program *p) {
    struct mfmali_program *c = malloc(sizeof(*c));
    if (!c) return;
    memcpy(c, p, sizeof(*c));
    c->vs.code = c->fs.code = NULL; /* addresses of this process */
    c->vs.code_va = c->fs.code_va = 0;
    uint8_t sum[BLAKE3_OUT_LEN];
    program_digest(c, p->vs.code, p->fs.code, sum);
    char path[PATH_MAX], tmp[PATH_MAX];
    file_name(path, sizeof(path), user_dir, key, "prog");
    temporary_name(tmp, sizeof(tmp));
    FILE *f = fopen(tmp, "wbx");
    if (f) {
        bool ok = fwrite(kProgramMagic, sizeof(kProgramMagic), 1, f) == 1 && fwrite(sum, sizeof(sum), 1, f) == 1 &&
                  fwrite(c, sizeof(*c), 1, f) == 1 && fwrite(p->vs.code, p->vs.code_bytes, 1, f) == 1 &&
                  fwrite(p->fs.code, p->fs.code_bytes, 1, f) == 1;
        ok = fclose(f) == 0 && ok;
        if (!ok || rename(tmp, path)) unlink(tmp);
    }
    free(c);
}
