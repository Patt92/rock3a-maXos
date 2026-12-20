/* mfcpu_prog.c - NIR from air2nir -> the lane bytecode mfcpu_run interprets (see mfcpu.h). */
#include "mfcpu.h"

#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "compiler/glsl_types.h"
#include "compiler/nir/nir.h"
#include "compiler/nir/nir_builder.h"

static unsigned type_size_vec4(const struct glsl_type *type, bool bindless) {
    (void)bindless;
    return glsl_count_attribute_slots(type, false);
}

static void optimize(nir_shader *s) {
    bool progress;
    unsigned rounds = 0;
    do {
        progress = false;
        NIR_PASS(progress, s, nir_opt_copy_prop);
        NIR_PASS(progress, s, nir_opt_remove_phis);
        NIR_PASS(progress, s, nir_opt_dce);
        NIR_PASS(progress, s, nir_opt_dead_cf);
        NIR_PASS(progress, s, nir_opt_cse);
        NIR_PASS(progress, s, nir_opt_algebraic);
        NIR_PASS(progress, s, nir_opt_constant_folding);
        NIR_PASS(progress, s, nir_opt_undef);
        NIR_PASS(progress, s, nir_lower_alu_to_scalar, NULL, NULL);
        NIR_PASS(progress, s, nir_lower_phis_to_scalar, NULL, NULL);
    } while (progress && ++rounds < 16);
}

/* Inputs and outputs are addressed by their NIR location: VERT_ATTRIB_GENERIC0 + n for
 * [[attribute(n)]], VARYING_SLOT_POS / VAR0 + i (air2nir's shared varying table) between the
 * stages, FRAG_RESULT_DATA0 + n for [[color(n)]]. */
static void locations_as_driver_locations(nir_shader *s) {
    nir_foreach_variable_with_modes(var, s, nir_var_shader_in | nir_var_shader_out)
        var->data.driver_location = var->data.location;
}

void mfcpu_prepare(nir_shader *s) {
    NIR_PASS(_, s, nir_lower_variable_initializers, nir_var_function_temp | nir_var_shader_out);
    NIR_PASS(_, s, nir_lower_returns);
    NIR_PASS(_, s, nir_lower_global_vars_to_local);
    NIR_PASS(_, s, nir_split_var_copies);
    NIR_PASS(_, s, nir_lower_var_copies);
    /* arrays a shader indexes dynamically live in per-lane scratch memory */
    NIR_PASS(_, s, nir_lower_vars_to_scratch, 0, glsl_get_natural_size_align_bytes,
             glsl_get_natural_size_align_bytes);
    NIR_PASS(_, s, nir_lower_vars_to_ssa);
    NIR_PASS(_, s, nir_lower_system_values);
    NIR_PASS(_, s, nir_lower_io_array_vars_to_elements_no_indirects, false);
    NIR_PASS(_, s, nir_remove_dead_variables, nir_var_function_temp, NULL);
    locations_as_driver_locations(s);
    /* fragment inputs keep their interpolation (load_interpolated_input + barycentric mode);
     * plain load_input would be flat */
    NIR_PASS(_, s, nir_lower_io, nir_var_shader_in | nir_var_shader_out, type_size_vec4,
             s->info.stage == MESA_SHADER_FRAGMENT ? nir_lower_io_use_interpolated_input_intrinsics : 0);
    NIR_PASS(_, s, nir_lower_alu_to_scalar, NULL, NULL);
    NIR_PASS(_, s, nir_lower_io_to_scalar,
             nir_var_shader_in | nir_var_shader_out | nir_var_mem_ubo | nir_var_mem_ssbo | nir_var_mem_shared |
                 nir_var_mem_global,
             NULL, NULL);
    NIR_PASS(_, s, nir_lower_load_const_to_scalar);
    optimize(s);
    NIR_PASS(_, s, nir_lower_int64);
    NIR_PASS(_, s, nir_lower_continue_constructs);
    optimize(s);
    nir_shader_gather_info(s, nir_shader_get_entrypoint(s));
    /* Values live across a loop exit go through phis there, so lanes that left the loop keep
     * them while the others iterate on; every phi web becomes a register written under the mask. */
    NIR_PASS(_, s, nir_convert_to_lcssa, false, false);
    NIR_PASS(_, s, nir_convert_from_ssa, true, false);
}

/* ---- compilation ----------------------------------------------------------- */

struct comp {
    struct mfcpu_prog *p;
    uint32_t *base; /* slot of SSA def index i */
    uint32_t defs;
    uint32_t cap, tex_cap, const_cap;
    char *err;
    size_t err_size;
    bool failed;
};

static void fail(struct comp *c, const char *fmt, ...) {
    if (c->failed) return;
    c->failed = true;
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(c->err, c->err_size, fmt, ap);
    va_end(ap);
}

static struct mfcpu_ins *emit(struct comp *c, unsigned op) {
    struct mfcpu_prog *p = c->p;
    if (p->count == c->cap) {
        c->cap = c->cap ? c->cap * 2 : 256;
        p->code = realloc(p->code, c->cap * sizeof(*p->code));
    }
    struct mfcpu_ins *i = &p->code[p->count++];
    memset(i, 0, sizeof(*i));
    i->op = op;
    for (unsigned k = 0; k < 6; k++)
        i->src[k] = ~0u;
    return i;
}

static uint32_t slot_of(struct comp *c, const nir_def *d) {
    if (d->index >= c->defs || c->base[d->index] == ~0u) {
        fail(c, "CPU: value %%%u used before it is defined", d->index);
        return 0;
    }
    return c->base[d->index];
}

static uint32_t def_slots(struct comp *c, const nir_def *d) {
    if (d->bit_size == 64) fail(c, "CPU: 64-bit value %%%u", d->index);
    c->base[d->index] = c->p->slots;
    c->p->slots += d->num_components;
    return c->base[d->index];
}

static uint32_t src_slot(struct comp *c, nir_src s, unsigned comp) {
    return slot_of(c, s.ssa) + comp;
}

static void add_const(struct comp *c, uint32_t slot, uint32_t value) {
    struct mfcpu_prog *p = c->p;
    if (p->consts == c->const_cap) {
        c->const_cap = c->const_cap ? c->const_cap * 2 : 64;
        p->const_slot = realloc(p->const_slot, c->const_cap * 4);
        p->const_value = realloc(p->const_value, c->const_cap * 4);
    }
    p->const_slot[p->consts] = slot;
    p->const_value[p->consts++] = value;
}

static uint32_t const_bits(nir_const_value v, unsigned bits) {
    switch (bits) {
    case 1: return v.b ? 1u : 0u;
    case 8: return v.u8;
    case 16: return v.u16;
    default: return v.u32;
    }
}

static void compile_alu(struct comp *c, nir_alu_instr *a) {
    const nir_op_info *info = &nir_op_infos[a->op];
    if (info->num_inputs > 4) {
        fail(c, "CPU: ALU %s has %u sources", info->name, info->num_inputs);
        return;
    }
    if (nir_op_is_vec(a->op)) {
        const uint32_t dst = def_slots(c, &a->def);
        for (unsigned k = 0; k < info->num_inputs; k++) {
            struct mfcpu_ins *i = emit(c, MFCPU_OP_ALU);
            i->sub = nir_op_mov;
            i->bits = i->sbits[0] = a->def.bit_size;
            i->comps = 1;
            i->dst = dst + k;
            i->src[0] = src_slot(c, a->src[k].src, a->src[k].swizzle[0]);
        }
        return;
    }
    if (a->def.num_components != 1 && info->output_size == 0) {
        fail(c, "CPU: vector ALU %s left after scalarisation", info->name);
        return;
    }
    /* A source wider than one component (fdot4, ball_iequal, pack_*): its swizzled components
     * are copied into consecutive slots, which the operation then reads. */
    uint32_t srcs[4];
    for (unsigned k = 0; k < info->num_inputs; k++) {
        const unsigned n = nir_ssa_alu_instr_src_components(a, k);
        if (n == 1) {
            srcs[k] = src_slot(c, a->src[k].src, a->src[k].swizzle[0]);
            continue;
        }
        srcs[k] = c->p->slots;
        c->p->slots += n;
        for (unsigned m = 0; m < n; m++) {
            struct mfcpu_ins *mv = emit(c, MFCPU_OP_ALU);
            mv->sub = nir_op_mov;
            mv->bits = mv->sbits[0] = a->src[k].src.ssa->bit_size;
            mv->comps = 1;
            mv->dst = srcs[k] + m;
            mv->src[0] = src_slot(c, a->src[k].src, a->src[k].swizzle[m]);
        }
    }
    /* A fixed-size vector result (unpack_*) is written whole by one instruction. */
    struct mfcpu_ins *i = emit(c, MFCPU_OP_ALU);
    i->sub = a->op;
    i->bits = a->def.bit_size;
    i->comps = a->def.num_components;
    i->dst = def_slots(c, &a->def);
    for (unsigned k = 0; k < info->num_inputs; k++) {
        i->src[k] = srcs[k];
        i->sbits[k] = a->src[k].src.ssa->bit_size;
        i->imm[1 + k] = nir_ssa_alu_instr_src_components(a, k);
    }
}

static void compile_tex(struct comp *c, nir_tex_instr *t) {
    struct mfcpu_prog *p = c->p;
    if (p->tex_count == c->tex_cap) {
        c->tex_cap = c->tex_cap ? c->tex_cap * 2 : 16;
        p->tex = realloc(p->tex, c->tex_cap * sizeof(*p->tex));
    }
    struct mfcpu_tex_desc *d = &p->tex[p->tex_count];
    memset(d, 0, sizeof(*d));
    d->coord = d->lod = d->bias = d->comparator = d->offset = d->ddx = d->ddy = d->ms_index = d->array = ~0u;
    d->dim = t->sampler_dim;
    d->is_array = t->is_array;
    d->is_shadow = t->is_shadow;
    d->coord_comps = t->coord_components;
    d->dest_type = t->dest_type;
    d->texture = t->texture_index;
    d->sampler = t->sampler_index;
    d->gather_comp = t->component;
    for (unsigned k = 0; k < t->num_srcs; k++) {
        const uint32_t s = slot_of(c, t->src[k].src.ssa);
        switch (t->src[k].src_type) {
        case nir_tex_src_coord: d->coord = s; break;
        case nir_tex_src_lod: d->lod = s; break;
        case nir_tex_src_bias: d->bias = s; break;
        case nir_tex_src_comparator: d->comparator = s; break;
        case nir_tex_src_offset:
            d->offset = s;
            d->offset_comps = t->src[k].src.ssa->num_components;
            break;
        case nir_tex_src_ddx:
            d->ddx = s;
            d->ddx_comps = t->src[k].src.ssa->num_components;
            break;
        case nir_tex_src_ddy: d->ddy = s; break;
        case nir_tex_src_ms_index: d->ms_index = s; break;
        case nir_tex_src_texture_offset:
        case nir_tex_src_sampler_offset:
            fail(c, "CPU: dynamically indexed texture or sampler");
            return;
        default:
            fail(c, "CPU: texture source type %u", t->src[k].src_type);
            return;
        }
    }
    switch (t->op) {
    case nir_texop_tex:
    case nir_texop_txb:
    case nir_texop_txl:
    case nir_texop_txd:
    case nir_texop_txf:
    case nir_texop_txf_ms:
    case nir_texop_txs:
    case nir_texop_tg4:
    case nir_texop_query_levels:
    case nir_texop_texture_samples:
    case nir_texop_lod:
        break;
    default:
        fail(c, "CPU: texture operation %u", t->op);
        return;
    }
    if (t->op == nir_texop_tex || t->op == nir_texop_txb || t->op == nir_texop_lod) p->uses_derivatives = true;
    struct mfcpu_ins *i = emit(c, MFCPU_OP_TEX);
    i->sub = t->op;
    i->bits = t->def.bit_size;
    i->comps = t->def.num_components;
    i->dst = def_slots(c, &t->def);
    i->imm[0] = p->tex_count++;
}

static void compile_intrinsic(struct comp *c, nir_intrinsic_instr *in) {
    struct mfcpu_prog *p = c->p;
    const nir_intrinsic_info *info = &nir_intrinsic_infos[in->intrinsic];
    switch (in->intrinsic) {
    case nir_intrinsic_decl_reg:
        if (nir_intrinsic_num_array_elems(in)) {
            fail(c, "CPU: register array");
            return;
        }
        def_slots(c, &in->def);
        c->p->slots += nir_intrinsic_num_components(in) - in->def.num_components;
        return;
    case nir_intrinsic_load_reg: {
        const uint32_t reg = src_slot(c, in->src[0], 0), dst = def_slots(c, &in->def);
        for (unsigned k = 0; k < in->def.num_components; k++) {
            struct mfcpu_ins *i = emit(c, MFCPU_OP_ALU);
            i->sub = nir_op_mov;
            i->bits = i->sbits[0] = in->def.bit_size;
            i->comps = 1;
            i->dst = dst + k;
            i->src[0] = reg + k;
        }
        return;
    }
    case nir_intrinsic_store_reg: {
        const uint32_t reg = src_slot(c, in->src[1], 0);
        const unsigned mask = nir_intrinsic_write_mask(in);
        for (unsigned k = 0; k < in->src[0].ssa->num_components; k++) {
            if (!(mask & (1u << k))) continue;
            struct mfcpu_ins *i = emit(c, MFCPU_OP_MOVM);
            i->dst = reg + k;
            i->src[0] = src_slot(c, in->src[0], k);
            i->bits = in->src[0].ssa->bit_size;
        }
        return;
    }
    case nir_intrinsic_load_reg_indirect:
    case nir_intrinsic_store_reg_indirect:
        fail(c, "CPU: indirect register access");
        return;
    default:
        break;
    }
    struct mfcpu_ins *i = emit(c, MFCPU_OP_INTR);
    i->sub = in->intrinsic;
    for (unsigned k = 0; k < info->num_srcs && k < 6; k++) {
        i->src[k] = src_slot(c, in->src[k], 0);
        i->sbits[k] = in->src[k].ssa->bit_size;
    }
    if (info->num_srcs > 6) fail(c, "CPU: intrinsic %s has %u sources", info->name, info->num_srcs);
    if (info->has_dest) {
        i->bits = in->def.bit_size;
        i->comps = in->def.num_components;
        i->dst = def_slots(c, &in->def);
    } else if (info->num_srcs) {
        i->comps = in->num_components ? in->num_components : in->src[0].ssa->num_components;
        i->bits = in->src[0].ssa->bit_size;
    }
    if (nir_intrinsic_has_base(in)) i->imm[0] = nir_intrinsic_base(in);
    if (nir_intrinsic_has_component(in)) i->imm[1] = nir_intrinsic_component(in);
    if (nir_intrinsic_has_write_mask(in)) i->imm[2] = nir_intrinsic_write_mask(in);
    if (nir_intrinsic_has_atomic_op(in)) i->imm[3] = nir_intrinsic_atomic_op(in);
    if (nir_intrinsic_has_image_dim(in)) i->imm[4] = nir_intrinsic_image_dim(in) | nir_intrinsic_image_array(in) << 8;
    if (nir_intrinsic_has_range_base(in)) i->imm[5] = nir_intrinsic_range_base(in);

    switch (in->intrinsic) {
    case nir_intrinsic_load_input:
    case nir_intrinsic_load_interpolated_input: {
        const nir_io_semantics sem = nir_intrinsic_io_semantics(in);
        const unsigned loc = sem.location;
        if (!nir_src_is_const(in->src[in->intrinsic == nir_intrinsic_load_input ? 0 : 1]) || loc >= MFCPU_MAX_IO) {
            fail(c, "CPU: indirect or out-of-range input %u", loc);
            return;
        }
        i->imm[0] = loc + nir_src_as_uint(in->src[in->intrinsic == nir_intrinsic_load_input ? 0 : 1]);
        p->inputs_read |= 1ull << i->imm[0];
        const unsigned last = nir_intrinsic_component(in) + in->def.num_components;
        if (p->input_comps[i->imm[0]] < last) p->input_comps[i->imm[0]] = last;
        i->imm[3] = nir_intrinsic_dest_type(in);
        if (in->intrinsic == nir_intrinsic_load_interpolated_input) {
            nir_intrinsic_instr *bary = nir_src_as_intrinsic(in->src[0]);
            p->input_interp[i->imm[0]] = bary ? nir_intrinsic_interp_mode(bary) : INTERP_MODE_SMOOTH;
            i->src[0] = ~0u;
        } else {
            p->input_interp[i->imm[0]] = INTERP_MODE_FLAT;
        }
        break;
    }
    case nir_intrinsic_store_output: {
        const nir_io_semantics sem = nir_intrinsic_io_semantics(in);
        if (!nir_src_is_const(in->src[1]) || sem.location >= MFCPU_MAX_IO) {
            fail(c, "CPU: indirect or out-of-range output %u", sem.location);
            return;
        }
        i->imm[0] = sem.location + nir_src_as_uint(in->src[1]);
        p->outputs_written |= 1ull << i->imm[0];
        const unsigned last = nir_intrinsic_component(in) + in->src[0].ssa->num_components;
        if (p->output_comps[i->imm[0]] < last) p->output_comps[i->imm[0]] = last;
        p->output_bits[i->imm[0]] = in->src[0].ssa->bit_size;
        i->imm[3] = nir_intrinsic_src_type(in);
        if (sem.location == FRAG_RESULT_DEPTH && p->stage == MESA_SHADER_FRAGMENT) p->writes_depth = true;
        if (sem.location == FRAG_RESULT_SAMPLE_MASK && p->stage == MESA_SHADER_FRAGMENT)
            p->writes_sample_mask = true;
        break;
    }
    case nir_intrinsic_load_barycentric_pixel:
    case nir_intrinsic_load_barycentric_centroid:
    case nir_intrinsic_load_barycentric_sample:
    case nir_intrinsic_load_barycentric_at_offset:
    case nir_intrinsic_load_barycentric_at_sample:
        /* the rasteriser interpolates every input at the pixel centre before the run */
        p->count--;
        def_slots(c, &in->def);
        return;
    case nir_intrinsic_barrier:
        p->uses_barrier = true;
        break;
    case nir_intrinsic_demote:
    case nir_intrinsic_demote_if:
    case nir_intrinsic_terminate:
    case nir_intrinsic_terminate_if:
        p->uses_demote = true;
        break;
    case nir_intrinsic_ddx:
    case nir_intrinsic_ddy:
    case nir_intrinsic_ddx_fine:
    case nir_intrinsic_ddy_fine:
    case nir_intrinsic_ddx_coarse:
    case nir_intrinsic_ddy_coarse:
        p->uses_derivatives = true;
        break;
    case nir_intrinsic_load_frag_coord:
    case nir_intrinsic_load_pixel_coord:
        p->reads_frag_coord = true;
        break;
    case nir_intrinsic_load_front_face:
        p->reads_front_face = true;
        break;
    case nir_intrinsic_load_tlb_color_brcm:
        p->reads_fb = true;
        break;
    default:
        break;
    }
}

static void compile_block(struct comp *c, nir_block *block) {
    nir_foreach_instr(instr, block) {
        if (c->failed) return;
        switch (instr->type) {
        case nir_instr_type_alu:
            compile_alu(c, nir_instr_as_alu(instr));
            break;
        case nir_instr_type_load_const: {
            nir_load_const_instr *lc = nir_instr_as_load_const(instr);
            const uint32_t s = def_slots(c, &lc->def);
            for (unsigned k = 0; k < lc->def.num_components; k++)
                add_const(c, s + k, const_bits(lc->value[k], lc->def.bit_size));
            break;
        }
        case nir_instr_type_undef: {
            nir_undef_instr *u = nir_instr_as_undef(instr);
            const uint32_t s = def_slots(c, &u->def);
            for (unsigned k = 0; k < u->def.num_components; k++)
                add_const(c, s + k, 0);
            break;
        }
        case nir_instr_type_intrinsic:
            compile_intrinsic(c, nir_instr_as_intrinsic(instr));
            break;
        case nir_instr_type_tex:
            compile_tex(c, nir_instr_as_tex(instr));
            break;
        case nir_instr_type_jump: {
            const nir_jump_type j = nir_instr_as_jump(instr)->type;
            if (j == nir_jump_break)
                emit(c, MFCPU_OP_BREAK);
            else if (j == nir_jump_continue)
                emit(c, MFCPU_OP_CONTINUE);
            else if (j == nir_jump_halt)
                emit(c, MFCPU_OP_HALT);
            else
                fail(c, "CPU: jump type %u", j);
            break;
        }
        case nir_instr_type_deref:
            fail(c, "CPU: variable access left after lowering");
            break;
        case nir_instr_type_phi:
            fail(c, "CPU: phi left after leaving SSA");
            break;
        default:
            fail(c, "CPU: instruction type %u", instr->type);
            break;
        }
    }
}

static void compile_list(struct comp *c, struct exec_list *list) {
    foreach_list_typed(nir_cf_node, node, node, list) {
        if (c->failed) return;
        switch (node->type) {
        case nir_cf_node_block:
            compile_block(c, nir_cf_node_as_block(node));
            break;
        case nir_cf_node_if: {
            nir_if *nif = nir_cf_node_as_if(node);
            const uint32_t at = c->p->count;
            emit(c, MFCPU_OP_IF)->src[0] = slot_of(c, nif->condition.ssa);
            compile_list(c, &nif->then_list);
            const uint32_t at_else = c->p->count;
            emit(c, MFCPU_OP_ELSE);
            compile_list(c, &nif->else_list);
            const uint32_t at_end = c->p->count;
            emit(c, MFCPU_OP_ENDIF);
            c->p->code[at].imm[0] = at_else;
            c->p->code[at].imm[1] = at_end;
            c->p->code[at_else].imm[1] = at_end;
            break;
        }
        case nir_cf_node_loop: {
            nir_loop *loop = nir_cf_node_as_loop(node);
            if (nir_loop_has_continue_construct(loop)) {
                fail(c, "CPU: loop continue construct");
                return;
            }
            const uint32_t at = c->p->count;
            emit(c, MFCPU_OP_LOOP);
            compile_list(c, &loop->body);
            const uint32_t at_end = c->p->count;
            emit(c, MFCPU_OP_ENDLOOP)->imm[0] = at;
            c->p->code[at].imm[1] = at_end + 1;
            break;
        }
        default:
            fail(c, "CPU: control flow node %u", node->type);
            return;
        }
    }
}

struct mfcpu_prog *mfcpu_compile(nir_shader *s, char *err, size_t err_size) {
    nir_function_impl *impl = nir_shader_get_entrypoint(s);
    if (!impl) {
        snprintf(err, err_size, "CPU: no entry point");
        return NULL;
    }
    nir_index_ssa_defs(impl);
    struct mfcpu_prog *p = calloc(1, sizeof(*p));
    struct comp c = {.p = p, .defs = impl->ssa_alloc, .err = err, .err_size = err_size};
    c.base = malloc((size_t)(impl->ssa_alloc ? impl->ssa_alloc : 1) * sizeof(uint32_t));
    memset(c.base, 0xff, (size_t)(impl->ssa_alloc ? impl->ssa_alloc : 1) * sizeof(uint32_t));
    p->stage = s->info.stage;
    snprintf(p->name, sizeof(p->name), "%s", s->info.name ? s->info.name : "?");
    p->scratch_bytes = s->scratch_size;
    p->shared_bytes = s->info.shared_size;
    compile_list(&c, &impl->body);
    emit(&c, MFCPU_OP_END);
    free(c.base);
    for (uint32_t pc = 0, depth = 0; pc < p->count; pc++) {
        const unsigned op = p->code[pc].op;
        if (op == MFCPU_OP_IF || op == MFCPU_OP_LOOP) {
            if (++depth > p->max_depth) p->max_depth = depth;
        } else if (op == MFCPU_OP_ENDIF || op == MFCPU_OP_ENDLOOP) {
            depth--;
        }
    }
    if (c.failed || p->slots > (1u << 20)) {
        if (!c.failed) snprintf(err, err_size, "CPU: %u value slots", p->slots);
        mfcpu_prog_free(p);
        return NULL;
    }
    return p;
}

void mfcpu_prog_free(struct mfcpu_prog *p) {
    if (!p) return;
    free(p->code);
    free(p->const_slot);
    free(p->const_value);
    free(p->tex);
    free(p);
}
