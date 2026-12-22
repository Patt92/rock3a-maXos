/* mfmali_blend.c - see mfmali_blend.h. Compiled with PAN_ARCH 7; follows gallium/drivers/panfrost's
 * pan_blend_get_shader_locked (without blend constants, which mfmali_desc.c refuses). */
#define PAN_ARCH 7
#include "genxml/gen_macros.h"

#include "compiler/pan_compiler.h"
#include "lib/pan_blend.h"
#include "mfmali_blend.h"
#include "mfmali_dev.h"
#include "mfmali_pipe.h"
#include "util/u_dynarray.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

enum { kMaxShaders = 64 };

struct cached {
    unsigned rt;
    enum pipe_format format;
    struct pan_blend_equation eq;
    unsigned src_type;
    uint64_t va;
};
static struct cached cache[kMaxShaders];
static unsigned cached_count;

struct blend_compile {
    nir_shader *nir;
    struct util_dynarray *bin;
};

static void compile_blend(void *ctx) {
    struct blend_compile *c = ctx;
    struct pan_compile_inputs inputs = {.arch = PAN_ARCH, .model = mfmali_gpu_model(), .is_blend = true};
    struct pan_shader_info info;
    memset(&info, 0, sizeof(info));
    pan_preprocess_nir(c->nir, PAN_ARCH);
    pan_postprocess_nir(c->nir, &inputs, &info);
    pan_shader_compile(c->nir, &inputs, c->bin, &info);
}

uint64_t mfmali_blend_shader(unsigned rt, unsigned rt_format, const struct pan_blend_equation *eq, unsigned src_type,
                             char *err, size_t err_size) {
    const enum pipe_format format = (enum pipe_format)rt_format;
    for (unsigned i = 0; i < cached_count; ++i)
        if (cache[i].rt == rt && cache[i].format == format && cache[i].src_type == src_type &&
            !memcmp(&cache[i].eq, eq, sizeof(*eq)))
            return cache[i].va;
    if (rt >= ARRAY_SIZE(((struct pan_blend_state *)0)->rts)) {
        snprintf(err, err_size, "GPU: blend shader for render target %u", rt);
        return 0;
    }
    if (cached_count == kMaxShaders) {
        snprintf(err, err_size, "GPU: more than %u blend shaders", kMaxShaders);
        return 0;
    }
    struct pan_blend_state state;
    memset(&state, 0, sizeof(state));
    /* the shader loads and stores this target only (pan_blend.c reads state->rts[rt]) */
    state.rt_count = rt + 1;
    state.rts[rt].format = format;
    state.rts[rt].nr_samples = 1;
    state.rts[rt].equation = *eq;
    nir_shader *nir = GENX(pan_blend_create_shader)(&state, (nir_alu_type)src_type, nir_type_invalid, rt);
    struct util_dynarray bin = UTIL_DYNARRAY_INIT;
    struct blend_compile c = {nir, &bin};
    const int sig = mfmali_guarded(compile_blend, &c);
    ralloc_free(nir);
    if (sig || !bin.size) {
        snprintf(err, err_size, "GPU: blend shader for format %u: compiler stopped (signal %d) or no code", rt_format,
                 sig);
        return 0;
    }
    uint64_t va = 0;
    void *code = mfmali_region_alloc(mfmali_shader_region(), bin.size, 128, &va);
    if (code) {
        memcpy(code, bin.data, bin.size);
        mfmali_cache_flush(code, bin.size);
        cache[cached_count++] = (struct cached){rt, format, *eq, src_type, va};
    } else {
        snprintf(err, err_size, "GPU: shader region full");
    }
    util_dynarray_fini(&bin);
    return va;
}
