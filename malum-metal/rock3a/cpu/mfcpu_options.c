/* NIR compiler options for the ROCK 3A CPU shader back end (mfcpu).
 *
 * air2nir builds every shader with mf_nir_options(dev). On the Pi that is the V3D 7.1 set
 * (malum-metal/v3d/nir_options.h); mfcpu interprets NIR on the Cortex-A55 instead, so it asks
 * NIR to lower everything a scalar interpreter would otherwise have to implement separately
 * (packing, bitfield helpers, 64-bit integer ops, saturating adds) and drops the V3D-only fast
 * paths (24-bit multiplies, 4x8 dot products). The device argument is unused: there is one CPU. */
#include "compiler/nir/nir.h"

struct mf_device;

static const nir_shader_compiler_options mfcpu_options = {
    .lower_fdiv = true,
    .lower_flrp16 = true,
    .lower_flrp32 = true,
    .lower_flrp64 = true,
    .lower_fpow = true,
    .lower_fmod = true,
    .lower_bitfield_extract = true,
    .lower_bitfield_insert = true,
    .lower_bitfield_reverse = true,
    .lower_bit_count = true,
    .lower_ifind_msb = true,
    .lower_ufind_msb = true,
    .lower_find_lsb = true,
    .lower_uadd_carry = true,
    .lower_usub_borrow = true,
    .lower_mul_high = true,
    .lower_isign = true,
    .lower_fsign = true,
    .lower_ffract = true,
    .lower_pack_half_2x16 = true,
    .lower_pack_unorm_2x16 = true,
    .lower_pack_snorm_2x16 = true,
    .lower_pack_unorm_4x8 = true,
    .lower_pack_snorm_4x8 = true,
    .lower_pack_32_2x16 = true,
    .lower_pack_32_2x16_split = true,
    .lower_unpack_half_2x16 = true,
    .lower_unpack_unorm_2x16 = true,
    .lower_unpack_snorm_2x16 = true,
    .lower_unpack_unorm_4x8 = true,
    .lower_unpack_snorm_4x8 = true,
    .lower_unpack_32_2x16_split = true,
    .lower_extract_byte = true,
    .lower_extract_word = true,
    .lower_insert_byte = true,
    .lower_insert_word = true,
    .vertex_id_zero_based = false,
    .lower_cs_local_id_to_index = true,
    .lower_device_index_to_zero = true,
    .lower_wpos_pntc = false,
    .lower_uadd_sat = true,
    .lower_usub_sat = true,
    .lower_iadd_sat = true,
    .lower_to_scalar = true,
    .lower_interpolate_at = true,
    .lower_mul_2x32_64 = true,
    .has_fsub = true,
    .has_isub = true,
    .max_unroll_iterations = 16,
    .force_indirect_unrolling = (nir_var_shader_in | nir_var_function_temp),
    .lower_int64_options = (nir_lower_int64_options)~0u,
    .divergence_analysis_options = nir_divergence_multiple_workgroup_per_compute_subgroup,
    .lower_fquantize2f16 = true,
    .discard_is_demote = true,
    .scalarize_ddx = true,
};

const nir_shader_compiler_options *mf_nir_options(struct mf_device *dev) {
    (void)dev;
    return &mfcpu_options;
}
