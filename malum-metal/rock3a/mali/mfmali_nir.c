/* mfmali_nir.c - lower air2nir's Metal buffer access for the Mali Bifrost back end (see mfmali_nir.h). */
#include "mfmali_nir.h"

#include "compiler/nir/nir_builder.h"

#include <stdio.h>

struct lower_state {
    uint32_t used;          /* buffer slots the shader reads or writes */
    char *err;
    size_t err_size;
    int failed;
};

static nir_def *slot_address(nir_builder *b, unsigned slot, nir_def *offset) {
    nir_def *base = nir_load_push_constant(b, 1, 64, nir_imm_int(b, slot * 8u));
    return nir_iadd(b, base, nir_u2u64(b, offset));
}

static int const_slot(nir_intrinsic_instr *intr, unsigned src, struct lower_state *st, unsigned *slot) {
    if (!nir_src_is_const(intr->src[src])) {
        snprintf(st->err, st->err_size, "GPU: dynamic buffer index in %s", nir_intrinsic_infos[intr->intrinsic].name);
        st->failed = 1;
        return 0;
    }
    *slot = nir_src_as_uint(intr->src[src]);
    if (*slot >= MFMALI_MAX_BUFFERS) {
        snprintf(st->err, st->err_size, "GPU: buffer slot %u (at most %u)", *slot, MFMALI_MAX_BUFFERS - 1u);
        st->failed = 1;
        return 0;
    }
    st->used |= 1u << *slot;
    return 1;
}

static bool lower_buffer(nir_builder *b, nir_intrinsic_instr *intr, void *data) {
    struct lower_state *st = data;
    unsigned slot;
    nir_def *def = NULL;
    b->cursor = nir_before_instr(&intr->instr);
    switch (intr->intrinsic) {
    case nir_intrinsic_load_ubo:
    case nir_intrinsic_load_ssbo:
        if (!const_slot(intr, 0, st, &slot)) return false;
        def = nir_load_global(b, intr->def.num_components, intr->def.bit_size,
                              slot_address(b, slot, intr->src[1].ssa), .align_mul = nir_intrinsic_align_mul(intr),
                              .align_offset = nir_intrinsic_align_offset(intr));
        break;
    case nir_intrinsic_store_ssbo:
        if (!const_slot(intr, 1, st, &slot)) return false;
        nir_store_global(b, intr->src[0].ssa, slot_address(b, slot, intr->src[2].ssa),
                         .write_mask = nir_intrinsic_write_mask(intr), .align_mul = nir_intrinsic_align_mul(intr),
                         .align_offset = nir_intrinsic_align_offset(intr));
        break;
    case nir_intrinsic_ssbo_atomic:
        if (!const_slot(intr, 0, st, &slot)) return false;
        def = nir_global_atomic(b, intr->def.bit_size, slot_address(b, slot, intr->src[1].ssa), intr->src[2].ssa,
                                .atomic_op = nir_intrinsic_atomic_op(intr));
        break;
    case nir_intrinsic_ssbo_atomic_swap:
        if (!const_slot(intr, 0, st, &slot)) return false;
        def = nir_global_atomic_swap(b, intr->def.bit_size, slot_address(b, slot, intr->src[1].ssa),
                                     intr->src[2].ssa, intr->src[3].ssa, .atomic_op = nir_intrinsic_atomic_op(intr));
        break;
    case nir_intrinsic_get_ssbo_size:
        snprintf(st->err, st->err_size, "GPU: get_ssbo_size is not supported yet");
        st->failed = 1;
        return false;
    default:
        return false;
    }
    if (def) nir_def_rewrite_uses(&intr->def, def);
    nir_instr_remove(&intr->instr);
    return true;
}

int mfmali_lower_buffers(nir_shader *s, uint32_t *used_slots, char *err, size_t err_size) {
    struct lower_state st = {.err = err, .err_size = err_size};
    nir_shader_intrinsics_pass(s, lower_buffer, nir_metadata_control_flow, &st);
    if (st.failed) return 0;
    *used_slots = st.used;
    return 1;
}
