/* mfmali_cache.c - see mfmali_cache.h. */
#include "mfmali_cache.h"

#include "compiler/nir/nir.h"
#include "compiler/nir/nir_serialize.h"
#include "mfmali_pipe.h"
#include "util/blob.h"
#include "util/mesa-blake3.h"

#include <dlfcn.h>
#include <limits.h>
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static const char kMagic[8] = {'M', 'F', 'M', 'C', '0', '0', '0', '1'};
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

static void file_name(char *out, size_t size, const char *dir, const uint8_t key[MFMALI_CACHE_KEY_BYTES]) {
    char hex[2 * MFMALI_CACHE_KEY_BYTES + 1];
    for (unsigned i = 0; i < MFMALI_CACHE_KEY_BYTES; ++i)
        snprintf(hex + 2 * i, 3, "%02x", key[i]);
    snprintf(out, size, "%s/%s.bin", dir, hex);
}

bool mfmali_cache_load(const uint8_t key[MFMALI_CACHE_KEY_BYTES], struct pan_shader_info *info,
                       struct util_dynarray *bin) {
    static pthread_once_t once = PTHREAD_ONCE_INIT;
    pthread_once(&once, find_cache_dir);
    if (!cache_dir[0] || zero_key(key)) return false;
    char path[PATH_MAX];
    file_name(path, sizeof(path), cache_dir, key);
    FILE *f = fopen(path, "rb");
    if (!f) return false;
    char magic[8];
    uint32_t sizes[2];
    struct pan_shader_info loaded;
    bool ok = fread(magic, sizeof(magic), 1, f) == 1 && !memcmp(magic, kMagic, sizeof(magic)) &&
              fread(sizes, sizeof(sizes), 1, f) == 1 && sizes[0] == sizeof(loaded) && sizes[1] &&
              sizes[1] <= kMaxCode && fread(&loaded, sizeof(loaded), 1, f) == 1;
    void *code = ok ? util_dynarray_grow_bytes(bin, 1, sizes[1]) : NULL;
    ok = code && fread(code, sizes[1], 1, f) == 1 && fgetc(f) == EOF && loaded.stage <= MESA_SHADER_FRAGMENT;
    fclose(f);
    if (!ok) {
        util_dynarray_clear(bin);
        return false;
    }
    *info = loaded;
    return true;
}

void mfmali_cache_store(const uint8_t key[MFMALI_CACHE_KEY_BYTES], const struct pan_shader_info *info,
                        const void *code, uint32_t code_bytes) {
#ifdef MFMALI_SURVEY
    const char *dir = getenv("MFMALI_CACHE_OUT");
    if (!dir || zero_key(key) || !code_bytes) return;
    char path[PATH_MAX];
    file_name(path, sizeof(path), dir, key);
    FILE *f = fopen(path, "wb");
    if (!f) return;
    const uint32_t sizes[2] = {(uint32_t)sizeof(*info), code_bytes};
    fwrite(kMagic, sizeof(kMagic), 1, f);
    fwrite(sizes, sizeof(sizes), 1, f);
    fwrite(info, sizeof(*info), 1, f);
    fwrite(code, code_bytes, 1, f);
    fclose(f);
    printf("cache: %s (%u bytes)\n", path, code_bytes);
#else
    (void)key, (void)info, (void)code, (void)code_bytes;
#endif
}
