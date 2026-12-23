/* mfmali_pipe.c - see mfmali_pipe.h. */
#include "mfmali_frag.h"
#include "mfmali_pipe.h"

#include "compiler/glsl_types.h"
#include "compiler/nir/nir_builder.h"
#include "compiler/pan_nir.h"
#include "model/pan_model.h"
#include "mfcpu.h"
#include "mfcpu_render.h"
#include "mfmali_cache.h"
#include "mfmali_desc.h"
#include "mfmali_dev.h"
#include "mfmali_nir.h"

#include <pthread.h>
#include <setjmp.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

enum { kArch = 7 };

static void lower_builder_io(nir_shader *s);

static unsigned type_size_vec4(const struct glsl_type *type, bool bindless) {
    (void)bindless;
    return glsl_count_attribute_slots(type, false);
}

/* textureSize / levels queries from the push uniforms (mfmali_pipe.h): Bifrost v7 lowers only sampling
 * texture ops; panfrost answers queries from driver sysvals. Only 2D textures reach here (from_air). */
static bool lower_tex_query(nir_builder *b, nir_instr *instr, void *data) {
    (void)data;
    if (instr->type != nir_instr_type_tex) return false;
    nir_tex_instr *tex = nir_instr_as_tex(instr);
    if (tex->op != nir_texop_txs && tex->op != nir_texop_query_levels) return false;
    b->cursor = nir_before_instr(instr);
    nir_def *v;
    const unsigned at = MFMALI_PUSH_TEX_INFO + 16u * tex->texture_index;
    if (tex->op == nir_texop_query_levels) {
        v = nir_load_push_constant(b, 1, 32, nir_imm_int(b, at + 12u));
    } else {
        const unsigned comps = tex->sampler_dim == GLSL_SAMPLER_DIM_3D ? 3 : 2;
        if ((tex->sampler_dim != GLSL_SAMPLER_DIM_2D && comps != 3) || tex->is_array ||
            tex->def.num_components != comps)
            return false; /* left for the compiler */
        v = nir_load_push_constant(b, comps, 32, nir_imm_int(b, at));
        const int lod = nir_tex_instr_src_index(tex, nir_tex_src_lod);
        if (lod >= 0) v = nir_umax(b, nir_ushr(b, v, tex->src[lod].src.ssa), nir_imm_int(b, 1));
    }
    nir_def_replace(&tex->def, v);
    return true;
}

/* [[color(n)]] inputs (framebuffer fetch): air2nir reads the tile buffer with V3D's load_tlb_color_brcm, one
 * 32-bit component each; on Bifrost that is LD_TILE (nir_load_tile_pan) with the conversion of the
 * pipeline's attachment format, as Mesa's blend shaders read the destination. */
struct fetch_state {
    const struct mfrp_pipeline_desc *d;
    bool failed;
};

static bool lower_fetch(nir_builder *b, nir_intrinsic_instr *intr, void *data) {
    struct fetch_state *fs = data;
    if (intr->intrinsic != nir_intrinsic_load_tlb_color_brcm) return false;
    b->cursor = nir_before_instr(&intr->instr);
    const unsigned rt = nir_src_is_const(intr->src[0]) ? nir_src_as_uint(intr->src[0]) : MFRP_MAX_RTS;
    const unsigned format = rt < MFRP_MAX_RTS ? mfmali_pixel_format(fs->d->color[rt].pixel_format) : 0;
    if (!format) {
        fs->failed = true;
        return false;
    }
    nir_def *texel = nir_load_tile_pan(b, 4, 32, pan_nir_tile_rt_sample(b, nir_imm_int(b, rt), nir_imm_int(b, 0)),
                                       pan_nir_tile_default_coverage(b),
                                       nir_imm_int(b, (int)mfmali_tile_conversion(format, rt)),
                                       .dest_type = nir_type_float32,
                                       .io_semantics.location = FRAG_RESULT_DATA0 + rt,
                                       .io_semantics.num_slots = 1);
    nir_def_replace(&intr->def, nir_channel(b, texel, nir_intrinsic_component(intr)));
    return true;
}

/* air2nir -> NIR with IO intrinsics: [[attribute(n)]] at base n, other inputs and outputs numbered in order
 * (the varying layout remaps the vertex outputs, the fragment inputs keep their own order). */
/* [[point_coord]] and the fragment [[position]] arrive as inputs at VARYING_SLOT_PNTC and VARYING_SLOT_POS
 * (air2nir.c, as V3D reads them). On v7 neither is a vertex output: pan_varying_collect_formats reaches
 * UNREACHABLE on PNTC, and POS became an LD_VAR of a varying no buffer backs, so the function saw position 0
 * (RenderBox's plane functions test it against their bounds and drew nothing). panfrost reads both as system
 * values (frag coord: pixel + 0.5 and LD_VAR_SPECIAL for z and 1/w; bifrost_postprocess_nir). Metal leaves the
 * point coordinate undefined outside point draws, which QuartzCore's fixed_frag_lph_cpf variants are compiled
 * with but drawn without. */
static bool lower_special_input(nir_builder *b, nir_intrinsic_instr *intr, void *data) {
    (void)data;
    if (intr->intrinsic != nir_intrinsic_load_deref) return false;
    nir_variable *var = nir_intrinsic_get_var(intr, 0);
    if (!var || var->data.mode != nir_var_shader_in ||
        (var->data.location != VARYING_SLOT_PNTC && var->data.location != VARYING_SLOT_POS))
        return false;
    b->cursor = nir_before_instr(&intr->instr);
    /* Bifrost turns load_frag_coord into the integer pixel coordinate (nir_lower_frag_coord_to_pixel_coord
     * expects the centre already applied, as panvk's nir_lower_wpos_center does). Metal's [[position]] is
     * the pixel centre; the GPU path is single-sampled, so the centre is +0.5. */
    nir_def *v = var->data.location == VARYING_SLOT_PNTC
                     ? nir_load_point_coord(b)
                     : nir_fadd(b, nir_load_frag_coord(b), nir_imm_vec4(b, 0.5f, 0.5f, 0.0f, 0.0f));
    nir_def_replace(&intr->def, nir_trim_vector(b, v, intr->def.num_components));
    return true;
}

/* Metal's [[instance_id]] and [[base_instance]]: an instanced draw runs once per instance with the instance
 * in the push uniforms (mfmali_draw.c), so the hardware's instance id stays 0; draws with a base instance are
 * left to the CPU, so that is 0 here. */
static bool lower_instance(nir_builder *b, nir_intrinsic_instr *intr, void *data) {
    (void)data;
    if (intr->intrinsic != nir_intrinsic_load_instance_id && intr->intrinsic != nir_intrinsic_load_base_instance)
        return false;
    b->cursor = nir_before_instr(&intr->instr);
    nir_def *v = intr->intrinsic == nir_intrinsic_load_instance_id
                     ? nir_load_push_constant(b, 1, 32, nir_imm_int(b, MFMALI_PUSH_INSTANCE))
                     : nir_imm_int(b, 0);
    nir_def_replace(&intr->def, v);
    return true;
}

static bool remove_special_var(nir_variable *var, void *data) {
    (void)data;
    return var->data.location == VARYING_SLOT_PNTC || var->data.location == VARYING_SLOT_POS;
}

static nir_shader *from_air(const struct mfrp_pipeline_desc *d, const void *bitcode, size_t size, const char *name,
                            const struct mf_air_constants *fc, const struct mfrp_linked_function *linked,
                            unsigned linked_count, struct mf_air_varyings *varyings, struct mfmali_stage *st,
                            char *err, size_t err_size) {
    memset(&st->air, 0, sizeof(st->air));
    nir_shader *s = mf_air_to_nir_linked(NULL, bitcode, size, name, fc, (const struct mf_air_linked_function *)linked,
                                         linked_count, varyings, &st->air, err, err_size);
    if (!s) return NULL;
    /* air2nir builds with mfcpu's compiler options; Bifrost's passes must see Bifrost's (with air2nir's,
     * nir_opt_algebraic inside the backend formed fsub, which Bifrost lowers away and cannot emit). */
    s->options = pan_get_nir_shader_compiler_options(kArch, s->info.stage, false);
    NIR_PASS(_, s, nir_lower_variable_initializers, nir_var_function_temp | nir_var_shader_out);
    NIR_PASS(_, s, nir_lower_returns);
    NIR_PASS(_, s, nir_lower_global_vars_to_local);
    NIR_PASS(_, s, nir_split_var_copies);
    NIR_PASS(_, s, nir_lower_var_copies);
    NIR_PASS(_, s, nir_lower_vars_to_ssa);
    NIR_PASS(_, s, nir_lower_system_values);
    NIR_PASS(_, s, nir_lower_io_array_vars_to_elements_no_indirects, false);
    NIR_PASS(_, s, nir_remove_dead_variables, nir_var_function_temp, NULL);
    if (s->info.stage == MESA_SHADER_FRAGMENT) {
        NIR_PASS(_, s, nir_shader_intrinsics_pass, lower_special_input, nir_metadata_control_flow, NULL);
        const nir_remove_dead_variables_options special = {.can_remove_var = remove_special_var};
        NIR_PASS(_, s, nir_remove_dead_variables, nir_var_shader_in, &special);
    }
    unsigned next_in = 0, next_out = 0;
    nir_foreach_variable_with_modes(var, s, nir_var_shader_in | nir_var_shader_out) {
        const bool attr = s->info.stage == MESA_SHADER_VERTEX && var->data.mode == nir_var_shader_in;
        var->data.driver_location = attr ? var->data.location - VERT_ATTRIB_GENERIC0
                                    : var->data.mode == nir_var_shader_in ? next_in++ : next_out++;
    }
    NIR_PASS(_, s, nir_lower_io, nir_var_shader_in | nir_var_shader_out, type_size_vec4,
             s->info.stage == MESA_SHADER_FRAGMENT ? nir_lower_io_use_interpolated_input_intrinsics : 0);
    nir_shader_gather_info(s, nir_shader_get_entrypoint(s));
    const struct mf_air_info *air = &st->air;
    for (unsigned i = 0; i < 16; ++i)
        if ((air->texture_mask >> i & 1) && air->texture_dim[i] != MF_AIR_TEX_2D && air->texture_dim[i] != MF_AIR_TEX_3D) {
            snprintf(err, err_size, "GPU: %s: texture %u is not 2D or 3D (kind %u)", name, i, air->texture_dim[i]);
            ralloc_free(s);
            return NULL;
        }
    if (air->writes_layer || air->reads_layer || air->tg_buffer_mask) {
        snprintf(err, err_size, "GPU: %s uses layers or threadgroup memory", name);
        ralloc_free(s);
        return NULL;
    }
    if (air->fb_fetch_mask) {
        struct fetch_state fetch = {d, false};
        nir_shader_intrinsics_pass(s, lower_fetch, nir_metadata_control_flow, &fetch);
        if (fetch.failed) {
            snprintf(err, err_size, "GPU: %s reads a render target this pipeline has no format for", name);
            ralloc_free(s);
            return NULL;
        }
    }
    /* The renderer state's texture and sampler counts come from these masks; constexpr samplers follow the
     * argument samplers at MF_AIR_INLINE_SAMPLER_BASE (air2nir.h). */
    s->info.num_textures = air->texture_mask ? util_last_bit(air->texture_mask) : 0;
    for (unsigned i = 0; i < 32; ++i) {
        if (air->texture_mask >> i & 1) BITSET_SET(s->info.textures_used, i);
        if (air->sampler_mask >> i & 1) BITSET_SET(s->info.samplers_used, i);
    }
    uint32_t taken = air->sampler_mask & 0xffffu;
    for (unsigned i = 0; i < air->inline_sampler_count; ++i) {
        const unsigned slot = taken == 0xffffu ? 16u : (unsigned)ffs(~taken & 0xffffu) - 1u;
        if (slot >= 16u) {
            snprintf(err, err_size, "GPU: %s uses more than 16 samplers", name);
            ralloc_free(s);
            return NULL;
        }
        taken |= 1u << slot;
        st->inline_slot[i] = (uint8_t)slot;
        BITSET_SET(s->info.samplers_used, slot);
        mfcpu_inline_sampler(air->inline_sampler_bits[i], &st->inline_samplers[i]);
    }
    nir_foreach_function_impl(impl, s) {
        nir_foreach_block(block, impl) {
            nir_foreach_instr(instr, block) {
                if (instr->type != nir_instr_type_tex) continue;
                nir_tex_instr *tex = nir_instr_as_tex(instr);
                const unsigned k = tex->sampler_index - MF_AIR_INLINE_SAMPLER_BASE;
                if (tex->sampler_index >= MF_AIR_INLINE_SAMPLER_BASE && k < air->inline_sampler_count)
                    tex->sampler_index = st->inline_slot[k];
            }
        }
    }
    nir_shader_instructions_pass(s, lower_tex_query, nir_metadata_control_flow, NULL);
    nir_shader_intrinsics_pass(s, lower_instance, nir_metadata_control_flow, NULL);
    if (!mfmali_lower_buffers(s, &st->buffers, err, err_size)) {
        ralloc_free(s);
        return NULL;
    }
    return s;
}

/* Vertex varying stores address the vertex layout by slot index. */
static bool set_varying_bases(nir_shader *s, const struct pan_varying_layout *layout) {
    bool ok = true;
    nir_foreach_function_impl(impl, s) {
        nir_foreach_block(block, impl) {
            nir_foreach_instr(instr, block) {
                if (instr->type != nir_instr_type_intrinsic) continue;
                nir_intrinsic_instr *intr = nir_instr_as_intrinsic(instr);
                if (intr->intrinsic != nir_intrinsic_store_output) continue;
                const unsigned location = nir_intrinsic_io_semantics(intr).location;
                int found = -1;
                for (unsigned i = 0; i < layout->count; ++i)
                    if (pan_varying_layout_slot_at(layout, i) &&
                        pan_varying_layout_slot_at(layout, i)->location == location)
                        found = (int)i;
                if (found < 0) ok = false;
                else nir_intrinsic_set_base(intr, (unsigned)found);
            }
        }
    }
    return ok;
}

/* Draw sysvals from the push uniforms (mfmali_pipe.h); the noperspective mask is the fragment function's. */
static void lower_sysvals(nir_shader *s, uint32_t noperspective) {
    nir_foreach_function_impl(impl, s) {
        nir_builder b = nir_builder_create(impl);
        nir_foreach_block(block, impl) {
            nir_foreach_instr_safe(instr, block) {
                if (instr->type != nir_instr_type_intrinsic) continue;
                nir_intrinsic_instr *intr = nir_instr_as_intrinsic(instr);
                b.cursor = nir_before_instr(instr);
                nir_def *v;
                if (intr->intrinsic == nir_intrinsic_load_viewport_scale)
                    v = nir_load_push_constant(&b, 3, 32, nir_imm_int(&b, MFMALI_PUSH_VIEWPORT));
                else if (intr->intrinsic == nir_intrinsic_load_viewport_offset)
                    v = nir_load_push_constant(&b, 3, 32, nir_imm_int(&b, MFMALI_PUSH_VIEWPORT + 12u));
                else if (intr->intrinsic == nir_intrinsic_load_raw_vertex_offset)
                    v = nir_load_push_constant(&b, 1, 32, nir_imm_int(&b, MFMALI_PUSH_VERTEX_OFFSET));
                else if (intr->intrinsic == nir_intrinsic_load_noperspective_varyings_pan)
                    v = nir_imm_int(&b, (int)noperspective);
                else
                    continue;
                nir_def_rewrite_uses(&intr->def, v);
                nir_instr_remove(instr);
            }
        }
        nir_progress(true, impl, nir_metadata_control_flow);
    }
}

/* Mesa's compiler ends in UNREACHABLE (a trap on Darwin), assert or a fault on NIR it does not handle; in
 * WindowServer that would end the process. While guarded compiles run, those signals on a compiling thread
 * jump back to its mfmali_guarded and the caller reports the shader unsupported. On any other thread the
 * previous handlers are put back and the faulting instruction runs again, so that crash happens as before.
 * Compiles on several threads may run at once (a long one in the background must not hold up the drawing
 * thread's): the handlers are installed while at least one runs; memory the compiler allocated is lost with
 * the jump. */
static const int kGuarded[] = {SIGTRAP, SIGABRT, SIGILL, SIGSEGV, SIGBUS};
static struct sigaction guard_old[5];
static unsigned guard_users;
static pthread_mutex_t guard_lock = PTHREAD_MUTEX_INITIALIZER;
static __thread sigjmp_buf *guard_jump; /* the compiling thread's jump target, NULL elsewhere */

static void guard_handler(int sig, siginfo_t *info, void *context) {
    (void)info, (void)context;
    sigjmp_buf *jump = guard_jump;
    if (jump) siglongjmp(*jump, sig);
    for (unsigned i = 0; i < 5; ++i)
        if (kGuarded[i] == sig) sigaction(sig, &guard_old[i], NULL);
}

static void guard(bool on) {
    pthread_mutex_lock(&guard_lock);
    if (on && guard_users++ == 0) {
        struct sigaction sa;
        memset(&sa, 0, sizeof(sa));
        sa.sa_sigaction = guard_handler;
        sa.sa_flags = SA_SIGINFO;
        sigemptyset(&sa.sa_mask);
        for (unsigned i = 0; i < 5; ++i)
            sigaction(kGuarded[i], &sa, &guard_old[i]);
    } else if (!on && --guard_users == 0) {
        for (unsigned i = 0; i < 5; ++i)
            sigaction(kGuarded[i], &guard_old[i], NULL);
    }
    pthread_mutex_unlock(&guard_lock);
}

int mfmali_guarded(void (*fn)(void *), void *ctx) {
    sigjmp_buf jump;
    guard(true);
    const int sig = sigsetjmp(jump, 1);
    if (!sig) {
        guard_jump = &jump;
        fn(ctx);
    }
    guard_jump = NULL;
    guard(false);
    return sig;
}

struct stage_compile {
    nir_shader *s;
    struct pan_compile_inputs *in;
    struct mfmali_stage *st;
    uint32_t noperspective;
    struct util_dynarray *bin;
};

static void compile_stage(void *ctx) {
    struct stage_compile *c = ctx;
#ifdef MFMALI_SURVEY /* host survey only: MFMALI_NIR=FILE appends every stage's NIR before the backend */
    const char *dump = getenv("MFMALI_NIR");
    FILE *f = dump ? fopen(dump, "a") : NULL;
    if (f) {
        nir_print_shader(c->s, f);
        fclose(f);
    }
#endif
    pan_preprocess_nir(c->s, kArch);
    pan_postprocess_nir(c->s, c->in, &c->st->info);
    lower_sysvals(c->s, c->noperspective);
    pan_shader_compile(c->s, c->in, c->bin, &c->st->info);
#ifdef MFMALI_SURVEY /* host survey only: MFMALI_DISASM=FILE appends every stage's Bifrost disassembly */
    const char *dis = getenv("MFMALI_DISASM");
    FILE *df = dis ? fopen(dis, "a") : NULL;
    if (df) {
        fprintf(df, "== %s\n", c->s->info.name ? c->s->info.name : "?");
        pan_disassemble(df, c->bin->data, c->bin->size, MFMALI_GPU_ID, false);
        fclose(df);
    }
#endif
}

/* cache_only: the stage is too large to compile here (mfmali_cache.h); it is used only if the bundle carries
 * its program */
static bool compile(nir_shader *s, struct pan_compile_inputs *in, struct mfmali_stage *st, uint32_t noperspective,
                    bool cache_only, const char *name, char *err, size_t err_size) {
    struct util_dynarray bin = UTIL_DYNARRAY_INIT;
    uint8_t key[MFMALI_CACHE_KEY_BYTES];
    mfmali_cache_key(s, in, noperspective, key);
    if (mfmali_cache_load(key, &st->info, &bin)) {
        mfcpu_log("GPU: %s: precompiled program from the shader cache (%u bytes)", name, bin.size);
    } else if (cache_only) {
        /* diagnostics: what the key was computed from, for the host survey to compare (mfmali_cache.h) */
        char path[96];
#ifdef MFMALI_SURVEY
        const char *dir = getenv("MFMALI_KEY_DUMP");
#else
        const char *dir = "/private/tmp";
#endif
        if (dir) {
            snprintf(path, sizeof(path), "%s/mfmali-key-%02x%02x%02x%02x.bin", dir, key[0], key[1], key[2], key[3]);
            mfmali_cache_dump_material(s, in, noperspective, path);
        }
        snprintf(err, err_size,
                 "GPU: %s is too large to compile on the board and not in the shader cache "
                 "(key %02x%02x%02x%02x%02x%02x%02x%02x)",
                 name, key[0], key[1], key[2], key[3], key[4], key[5], key[6], key[7]);
        return false;
    } else {
        struct stage_compile c = {s, in, st, noperspective, &bin};
        const int sig = mfmali_guarded(compile_stage, &c);
        if (sig) {
            snprintf(err, err_size, "GPU: %s: the Bifrost compiler stopped with signal %d (unsupported NIR)", name,
                     sig);
            util_dynarray_fini(&bin);
            return false;
        }
        mfmali_cache_store(key, &st->info, bin.data, bin.size);
    }
    /* the sampler table must cover every sampler used, not just as many as textures */
    const uint32_t samplers = st->air.sampler_mask & 0xffffu;
    unsigned last = samplers ? (unsigned)util_last_bit(samplers) : 0;
    for (unsigned i = 0; i < st->air.inline_sampler_count; ++i)
        last = MAX2(last, st->inline_slot[i] + 1u);
    st->info.sampler_count = MAX2(st->info.sampler_count, last);
    /* spills go to the device's stack region (mfmali_dev.h), at a power of two per thread */
    const unsigned spill = st->info.tls_size ? util_next_power_of_two(ALIGN_POT(st->info.tls_size, 16)) : 0;
    bool ok = bin.size && spill <= MFMALI_STACK_MAX_PER_THREAD && !st->info.wls_size;
    for (unsigned i = st->info.fau.reserved; ok && i < st->info.fau.count; ++i)
        ok = BITSET_TEST(st->info.fau.is_const, i);
    if (!ok) {
        snprintf(err, err_size, "GPU: %s: %u bytes, TLS %u, WLS %u or pushed UBO ranges are not supported", name,
                 bin.size, st->info.tls_size, st->info.wls_size);
    } else {
        st->code = malloc(bin.size);
        ok = st->code != NULL;
        if (ok) memcpy(st->code, bin.data, bin.size);
        st->code_bytes = bin.size;
        if (!ok) snprintf(err, err_size, "GPU: out of memory");
    }
    util_dynarray_fini(&bin);
    return ok;
}

static bool interface_supported(const struct mfmali_program *p, char *err, size_t err_size) {
    for (unsigned i = 0; i < p->layout.count; ++i) {
        const struct pan_varying_slot *slot = pan_varying_layout_slot_at(&p->layout, i);
        if (slot && slot->location != VARYING_SLOT_POS && slot->location != VARYING_SLOT_PSIZ &&
            slot->section != PAN_VARYING_SECTION_GENERIC) {
            snprintf(err, err_size, "GPU: vertex output %u (location %u) is not a generic varying", i, slot->location);
            return false;
        }
    }
    const struct pan_varying_layout *fl = &p->fs.info.varyings.formats;
    for (unsigned i = 0; i < fl->count; ++i) {
        const struct pan_varying_slot *fs_slot = pan_varying_layout_slot_at(fl, i);
        if (!fs_slot) continue;
        const struct pan_varying_slot *vs_slot = pan_varying_layout_find_slot(&p->layout, fs_slot->location);
        if (!vs_slot || vs_slot->section != PAN_VARYING_SECTION_GENERIC) {
            snprintf(err, err_size, "GPU: fragment input location %u has no generic vertex output", fs_slot->location);
            return false;
        }
    }
    return true;
}

static const struct pan_model *gpu_model;
static void look_up_gpu_model(void) {
    gpu_model = pan_get_model(MFMALI_GPU_ID, 0, 1, 0);
}

const struct pan_model *mfmali_gpu_model(void) {
    static pthread_once_t once = PTHREAD_ONCE_INIT;
    pthread_once(&once, look_up_gpu_model); /* compiles run on the drawing and the background thread */
    return gpu_model;
}

/* Lay out the varyings and compile both stages; frees vs and fs. */
static bool link_program(struct mfmali_program *p, nir_shader *vs, nir_shader *fs, bool cache_only,
                         const char *vs_name, const char *fs_name, char *err, size_t err_size) {
    pan_varying_collect_formats(&p->layout, vs, kArch);
    pan_build_varying_layout_compact(&p->layout, vs, kArch);
    bool ok = set_varying_bases(vs, &p->layout);
    if (!ok) snprintf(err, err_size, "GPU: %s writes an output outside its varying layout", vs_name);
    if (ok) {
        const uint32_t noperspective = pan_nir_collect_noperspective_varyings_fs(fs);
        struct pan_compile_inputs fin = {.arch = kArch, .model = mfmali_gpu_model(), .varying_layout = &p->layout,
                                         .fau.reserved = MFMALI_PUSH_RESERVED_WORDS};
        struct pan_compile_inputs vin = {.arch = kArch, .model = mfmali_gpu_model(), .no_idvs = true,
                                         .varying_layout = &p->layout,
                                         .fau.reserved = MFMALI_PUSH_RESERVED_WORDS};
        ok = compile(fs, &fin, &p->fs, 0, cache_only, fs_name, err, err_size) &&
             compile(vs, &vin, &p->vs, noperspective, cache_only, vs_name, err, err_size) &&
             interface_supported(p, err, err_size);
    }
    ralloc_free(vs);
    ralloc_free(fs);
    return ok;
}

enum { kMaxNirInstructions = 10000 };

static unsigned nir_shader_instr_count(nir_shader *s) {
    unsigned n = 0;
    nir_foreach_function_impl(impl, s) {
        nir_foreach_block(block, impl) {
            nir_foreach_instr(instr, block) ++n;
        }
    }
    return n;
}

static struct mfmali_program *build_program(const struct mfrp_pipeline_desc *d, const struct mf_air_constants *vs_fc,
                                            const struct mf_air_constants *fs_fc, char *err, size_t err_size) {
    if (!d->fs_bitcode || !d->rasterization_enabled || d->sample_count > 1 || d->alpha_to_coverage ||
        d->alpha_to_one || d->depth_format) {
        snprintf(err, err_size,
                 "GPU: pipeline not drawn on the Mali-G52 yet: fragment function %d, rasterization %d, %u samples, "
                 "alpha to coverage %d, alpha to one %d, depth format %u",
                 d->fs_bitcode != NULL, d->rasterization_enabled, d->sample_count, d->alpha_to_coverage,
                 d->alpha_to_one, d->depth_format);
        return NULL;
    }
    struct mfmali_program *p = calloc(1, sizeof(*p));
    struct mf_air_varyings *varyings = calloc(1, sizeof(*varyings));
    bool ok = p && varyings;
    if (!ok) snprintf(err, err_size, "GPU: out of memory");
    nir_shader *vs = ok ? from_air(d, d->vs_bitcode, d->vs_size, d->vs_name, vs_fc, d->vs_linked, d->vs_linked_count,
                                   varyings, &p->vs, err, err_size)
                        : NULL;
    nir_shader *fs = vs ? from_air(d, d->fs_bitcode, d->fs_size, d->fs_name, fs_fc, d->fs_linked, d->fs_linked_count,
                                   varyings, &p->fs, err, err_size)
                        : NULL;
    free(varyings);
#ifndef MFMALI_SURVEY
    /* diagnostics G: glass fragment functions replaced by a constant colour (magenta), to tell a fault in the
     * fragment shader from one in the vertex stage, varyings, tiler or target */
    if (fs && d->fs_name && strstr(d->fs_name, "glass") && mfmali_knob('G')) {
        ralloc_free(fs);
        memset(&p->fs, 0, sizeof(p->fs));
        nir_builder fb = nir_builder_init_simple_shader(
            MESA_SHADER_FRAGMENT, pan_get_nir_shader_compiler_options(kArch, MESA_SHADER_FRAGMENT, false),
            "mfmali_solid_fs");
        nir_variable *color = nir_variable_create(fb.shader, nir_var_shader_out, glsl_vec4_type(), "color");
        color->data.location = FRAG_RESULT_DATA0;
        nir_store_var(&fb, color, nir_imm_vec4(&fb, 1.0f, 0.0f, 1.0f, 1.0f), 0xf);
        lower_builder_io(fb.shader);
        fs = fb.shader;
    }
#endif
    /* QuartzCore's largest fixed_frag_lph_cpf specialisation (about 60 000 NIR instructions) needs minutes and
     * over 500 MB in the Bifrost register allocator on the A55; compiling it in WindowServer froze the board
     * (BOOT mali37/38). Shaders that large are taken only from the shader cache (mfmali_cache.h), otherwise they
     * stay on the CPU; WindowServer's others are a few thousand at most. */
    bool cache_only = false;
    if (vs && fs) {
        const unsigned size = nir_shader_instr_count(vs) + nir_shader_instr_count(fs);
        unsigned limit = kMaxNirInstructions;
#ifdef MFMALI_SURVEY /* host survey only: MFMALI_NIR_LIMIT=N raises the cap to study large shaders */
        if (getenv("MFMALI_NIR_LIMIT")) limit = (unsigned)strtoul(getenv("MFMALI_NIR_LIMIT"), NULL, 10);
#endif
        cache_only = size > limit;
    }
    ok = vs && fs && link_program(p, vs, fs, cache_only, d->vs_name, d->fs_name, err, err_size);
    /* colour attachments 0 .. 3 and no depth: what a pass's tile buffer holds here (mfmali_frag.h) */
    if (ok && (p->fs.info.fs.writes_depth || p->fs.info.fs.writes_stencil ||
               p->fs.info.outputs_written >> (FRAG_RESULT_DATA0 + MFMALI_MAX_TARGETS))) {
        snprintf(err, err_size, "GPU: %s writes depth, stencil or a colour attachment past %u (outputs 0x%llx)",
                 d->fs_name, MFMALI_MAX_TARGETS - 1u, (unsigned long long)p->fs.info.outputs_written);
        ok = false;
        vs = fs = NULL; /* freed by link_program */
    }
    if (!ok) {
        if (vs && !fs) ralloc_free(vs);
        mfmali_program_free(p);
        return NULL;
    }
    return p;
}

/* The user's program cache around build_program. Not with the diagnostic knob G, which replaces functions. */
static bool program_key(const struct mfrp_pipeline_desc *d, const struct mf_air_constants *vs_fc,
                        const struct mf_air_constants *fs_fc, uint8_t key[MFMALI_CACHE_KEY_BYTES]) {
#ifndef MFMALI_SURVEY
    if (mfmali_knob('G')) return false;
#endif
    return mfmali_cache_program_key(d, vs_fc, fs_fc, key);
}

struct mfmali_program *mfmali_program_cached(const struct mfrp_pipeline_desc *d, const struct mf_air_constants *vs_fc,
                                             const struct mf_air_constants *fs_fc) {
    uint8_t key[MFMALI_CACHE_KEY_BYTES];
    return program_key(d, vs_fc, fs_fc, key) ? mfmali_cache_load_program(key) : NULL;
}

struct mfmali_program *mfmali_program_build(const struct mfrp_pipeline_desc *d, const struct mf_air_constants *vs_fc,
                                            const struct mf_air_constants *fs_fc, char *err, size_t err_size) {
    uint8_t key[MFMALI_CACHE_KEY_BYTES];
    const bool keyed = program_key(d, vs_fc, fs_fc, key);
    struct mfmali_program *p = build_program(d, vs_fc, fs_fc, err, err_size);
    if (p && keyed) mfmali_cache_store_program(key, p);
    return p;
}

/* IO intrinsics for a builder shader (one vec4 attribute or output at base 0). */
static void lower_builder_io(nir_shader *s) {
    nir_foreach_variable_with_modes(var, s, nir_var_shader_in | nir_var_shader_out)
        var->data.driver_location = 0;
    NIR_PASS(_, s, nir_lower_io, nir_var_shader_in | nir_var_shader_out, type_size_vec4, 0);
    nir_shader_gather_info(s, nir_shader_get_entrypoint(s));
}

/* Copies colour attachment `rt` into the tile buffer: a clip-space triangle from attribute 0, and a fragment
 * function that fetches the texel under the fragment from texture 0 (the attachment itself). */
static struct mfmali_program *build_preload(nir_alu_type type, unsigned rt, char *err, size_t err_size) {
    const struct glsl_type *vec4 = type == nir_type_uint32  ? glsl_uvec4_type()
                                   : type == nir_type_int32 ? glsl_ivec4_type()
                                                            : glsl_vec4_type();
    struct mfmali_program *p = calloc(1, sizeof(*p));
    if (!p) {
        snprintf(err, err_size, "GPU: out of memory");
        return NULL;
    }
    nir_builder vb = nir_builder_init_simple_shader(
        MESA_SHADER_VERTEX, pan_get_nir_shader_compiler_options(kArch, MESA_SHADER_VERTEX, false), "mfmali_preload_vs");
    nir_variable *pos_in = nir_variable_create(vb.shader, nir_var_shader_in, glsl_vec4_type(), "pos");
    pos_in->data.location = VERT_ATTRIB_GENERIC0;
    nir_variable *pos_out = nir_variable_create(vb.shader, nir_var_shader_out, glsl_vec4_type(), "position");
    pos_out->data.location = VARYING_SLOT_POS;
    nir_store_var(&vb, pos_out, nir_load_var(&vb, pos_in), 0xf);
    lower_builder_io(vb.shader);

    nir_builder fb = nir_builder_init_simple_shader(
        MESA_SHADER_FRAGMENT, pan_get_nir_shader_compiler_options(kArch, MESA_SHADER_FRAGMENT, false),
        "mfmali_preload_fs");
    nir_variable *color = nir_variable_create(fb.shader, nir_var_shader_out, vec4, "color");
    color->data.location = FRAG_RESULT_DATA0 + (int)rt;
    nir_def *xy = nir_f2i32(&fb, nir_trim_vector(&fb, nir_load_frag_coord(&fb), 2));
    nir_tex_instr *tex = nir_tex_instr_create(fb.shader, 2);
    tex->op = nir_texop_txf;
    tex->sampler_dim = GLSL_SAMPLER_DIM_2D;
    tex->dest_type = type;
    tex->coord_components = 2;
    tex->texture_index = 0;
    tex->sampler_index = 0;
    tex->src[0] = nir_tex_src_for_ssa(nir_tex_src_coord, xy);
    tex->src[1] = nir_tex_src_for_ssa(nir_tex_src_lod, nir_imm_int(&fb, 0));
    nir_def_init(&tex->instr, &tex->def, 4, 32);
    nir_builder_instr_insert(&fb, &tex->instr);
    nir_store_var(&fb, color, &tex->def, 0xf);
    lower_builder_io(fb.shader);
    fb.shader->info.num_textures = 1;
    BITSET_SET(fb.shader->info.textures_used, 0);
    BITSET_SET(fb.shader->info.samplers_used, 0);
    p->fs.air.texture_mask = p->fs.air.sampler_mask = 1;
    p->vs.air.vertex_input_mask = 1;
    if (!link_program(p, vb.shader, fb.shader, false, "mfmali_preload_vs", "mfmali_preload_fs", err, err_size)) {
        mfmali_program_free(p);
        return NULL;
    }
    return p;
}

static pthread_mutex_t preload_lock = PTHREAD_MUTEX_INITIALIZER;
static struct mfmali_program *preload[3][MFMALI_MAX_TARGETS];
static bool preload_tried[3][MFMALI_MAX_TARGETS];
static char preload_err[3][MFMALI_MAX_TARGETS][256];

struct mfmali_program *mfmali_preload_program(unsigned dest_type, unsigned rt, char *err, size_t err_size) {
    const unsigned k = dest_type == nir_type_uint32 ? 1 : dest_type == nir_type_int32 ? 2 : 0;
    if (rt >= MFMALI_MAX_TARGETS) {
        snprintf(err, err_size, "GPU: load of colour attachment %u", rt);
        return NULL;
    }
    pthread_mutex_lock(&preload_lock);
    if (!preload_tried[k][rt]) {
        preload_tried[k][rt] = true;
        preload[k][rt] = build_preload(k == 1 ? nir_type_uint32 : k == 2 ? nir_type_int32 : nir_type_float32, rt,
                                       preload_err[k][rt], sizeof(preload_err[k][rt]));
    }
    struct mfmali_program *p = preload[k][rt];
    if (!p) snprintf(err, err_size, "%s", preload_err[k][rt]);
    pthread_mutex_unlock(&preload_lock);
    return p;
}

void mfmali_program_free(struct mfmali_program *p) {
    if (!p) return;
    free(p->vs.code);
    free(p->fs.code);
    free(p);
}
