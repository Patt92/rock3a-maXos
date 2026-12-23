/* mfmali_desc.c - see mfmali_desc.h. Compiled with PAN_ARCH 7. */
#define PAN_ARCH 7
#include "genxml/gen_macros.h"

#include "compiler/pan_compiler.h"
#include "lib/pan_blend.h"
#include "lib/pan_format.h"
#include "lib/pan_util.h"
#include "mfmali_desc.h"
#include "util/format/u_format.h"

#include <stdio.h>
#include <string.h>

_Static_assert(pan_size(TEXTURE) == MFMALI_TEXTURE_BYTES, "texture size");
_Static_assert(pan_size(SURFACE_WITH_STRIDE) == MFMALI_SURFACE_BYTES, "surface size");
_Static_assert(pan_size(SAMPLER) == MFMALI_SAMPLER_BYTES, "sampler size");
_Static_assert(pan_size(BLEND) == MFMALI_BLEND_BYTES, "blend size");

unsigned mfmali_vertex_format(uint8_t mtl) {
    /* MTLVertexFormat 1..53 (54, 55: packed floats, not handled) */
    static const enum pipe_format formats[54] = {
        [1] = PIPE_FORMAT_R8G8_UINT,          [2] = PIPE_FORMAT_R8G8B8_UINT,
        [3] = PIPE_FORMAT_R8G8B8A8_UINT,      [4] = PIPE_FORMAT_R8G8_SINT,
        [5] = PIPE_FORMAT_R8G8B8_SINT,        [6] = PIPE_FORMAT_R8G8B8A8_SINT,
        [7] = PIPE_FORMAT_R8G8_UNORM,         [8] = PIPE_FORMAT_R8G8B8_UNORM,
        [9] = PIPE_FORMAT_R8G8B8A8_UNORM,     [10] = PIPE_FORMAT_R8G8_SNORM,
        [11] = PIPE_FORMAT_R8G8B8_SNORM,      [12] = PIPE_FORMAT_R8G8B8A8_SNORM,
        [13] = PIPE_FORMAT_R16G16_UINT,       [14] = PIPE_FORMAT_R16G16B16_UINT,
        [15] = PIPE_FORMAT_R16G16B16A16_UINT, [16] = PIPE_FORMAT_R16G16_SINT,
        [17] = PIPE_FORMAT_R16G16B16_SINT,    [18] = PIPE_FORMAT_R16G16B16A16_SINT,
        [19] = PIPE_FORMAT_R16G16_UNORM,      [20] = PIPE_FORMAT_R16G16B16_UNORM,
        [21] = PIPE_FORMAT_R16G16B16A16_UNORM, [22] = PIPE_FORMAT_R16G16_SNORM,
        [23] = PIPE_FORMAT_R16G16B16_SNORM,   [24] = PIPE_FORMAT_R16G16B16A16_SNORM,
        [25] = PIPE_FORMAT_R16G16_FLOAT,      [26] = PIPE_FORMAT_R16G16B16_FLOAT,
        [27] = PIPE_FORMAT_R16G16B16A16_FLOAT, [28] = PIPE_FORMAT_R32_FLOAT,
        [29] = PIPE_FORMAT_R32G32_FLOAT,      [30] = PIPE_FORMAT_R32G32B32_FLOAT,
        [31] = PIPE_FORMAT_R32G32B32A32_FLOAT, [32] = PIPE_FORMAT_R32_SINT,
        [33] = PIPE_FORMAT_R32G32_SINT,       [34] = PIPE_FORMAT_R32G32B32_SINT,
        [35] = PIPE_FORMAT_R32G32B32A32_SINT, [36] = PIPE_FORMAT_R32_UINT,
        [37] = PIPE_FORMAT_R32G32_UINT,       [38] = PIPE_FORMAT_R32G32B32_UINT,
        [39] = PIPE_FORMAT_R32G32B32A32_UINT, [40] = PIPE_FORMAT_R10G10B10A2_SNORM,
        [41] = PIPE_FORMAT_R10G10B10A2_UNORM, [42] = PIPE_FORMAT_B8G8R8A8_UNORM,
        [45] = PIPE_FORMAT_R8_UINT,           [46] = PIPE_FORMAT_R8_SINT,
        [47] = PIPE_FORMAT_R8_UNORM,          [48] = PIPE_FORMAT_R8_SNORM,
        [49] = PIPE_FORMAT_R16_UINT,          [50] = PIPE_FORMAT_R16_SINT,
        [51] = PIPE_FORMAT_R16_UNORM,         [52] = PIPE_FORMAT_R16_SNORM,
        [53] = PIPE_FORMAT_R16_FLOAT,
    };
    const enum pipe_format f = mtl < 54 ? formats[mtl] : PIPE_FORMAT_NONE;
    return f && GENX(pan_format_from_pipe_format)(f)->hw ? f : PIPE_FORMAT_NONE;
}

unsigned mfmali_pixel_format(uint32_t mtl) {
    enum pipe_format f;
    switch (mtl) {
    case 1: f = PIPE_FORMAT_A8_UNORM; break;
    case 10: f = PIPE_FORMAT_R8_UNORM; break;
    case 20: f = PIPE_FORMAT_R16_UNORM; break; /* luma of a 10-bit desktop picture (3840x2160) */
    case 25: f = PIPE_FORMAT_R16_FLOAT; break;
    case 30: f = PIPE_FORMAT_R8G8_UNORM; break;
    case 55: f = PIPE_FORMAT_R32_FLOAT; break;
    case 60: f = PIPE_FORMAT_R16G16_UNORM; break;
    case 65: f = PIPE_FORMAT_R16G16_FLOAT; break;
    case 70: f = PIPE_FORMAT_R8G8B8A8_UNORM; break;
    case 71: f = PIPE_FORMAT_R8G8B8A8_SRGB; break;
    case 80: f = PIPE_FORMAT_B8G8R8A8_UNORM; break;
    case 81: f = PIPE_FORMAT_B8G8R8A8_SRGB; break;
    case 90: f = PIPE_FORMAT_R10G10B10A2_UNORM; break; /* red in the low bits (mfcpu_tex.c PF_RGB10A2) */
    case 94: f = PIPE_FORMAT_B10G10R10A2_UNORM; break; /* blue in the low bits: WindowServer's clock digits */
    case 110: f = PIPE_FORMAT_R16G16B16A16_UNORM; break;
    case 115: f = PIPE_FORMAT_R16G16B16A16_FLOAT; break;
    case 125: f = PIPE_FORMAT_R32G32B32A32_FLOAT; break;
    /* integer formats (WindowServer's jump-flood passes render RG16Uint) */
    case 13: f = PIPE_FORMAT_R8_UINT; break;
    case 14: f = PIPE_FORMAT_R8_SINT; break;
    case 23: f = PIPE_FORMAT_R16_UINT; break;
    case 24: f = PIPE_FORMAT_R16_SINT; break;
    case 33: f = PIPE_FORMAT_R8G8_UINT; break;
    case 34: f = PIPE_FORMAT_R8G8_SINT; break;
    case 53: f = PIPE_FORMAT_R32_UINT; break;
    case 54: f = PIPE_FORMAT_R32_SINT; break;
    case 63: f = PIPE_FORMAT_R16G16_UINT; break;
    case 64: f = PIPE_FORMAT_R16G16_SINT; break;
    case 73: f = PIPE_FORMAT_R8G8B8A8_UINT; break;
    case 74: f = PIPE_FORMAT_R8G8B8A8_SINT; break;
    case 103: f = PIPE_FORMAT_R32G32_UINT; break;
    case 104: f = PIPE_FORMAT_R32G32_SINT; break;
    case 113: f = PIPE_FORMAT_R16G16B16A16_UINT; break;
    case 114: f = PIPE_FORMAT_R16G16B16A16_SINT; break;
    case 123: f = PIPE_FORMAT_R32G32B32A32_UINT; break;
    case 124: f = PIPE_FORMAT_R32G32B32A32_SINT; break;
    default: return PIPE_FORMAT_NONE;
    }
    return GENX(pan_format_from_pipe_format)(f)->hw ? f : PIPE_FORMAT_NONE;
}

uint32_t mfmali_hw_format(unsigned pipe_format) {
    return GENX(pan_format_from_pipe_format)((enum pipe_format)pipe_format)->hw;
}

uint32_t mfmali_varying_format(unsigned type, unsigned comps) {
    return mfmali_hw_format(pan_varying_format((nir_alu_type)type, comps));
}

uint32_t mfmali_special_format(bool psiz) {
    return (psiz ? MALI_R16F : MALI_SNAP_4) << 12;
}

bool mfmali_pack_texture(void *tex, void *surfaces, uint64_t surfaces_va, const struct mfcs_texture *t,
                         const uint64_t *level_va, char *err, size_t err_size) {
    const enum pipe_format format = mfmali_pixel_format(t->pixel_format);
    const unsigned levels = t->levels > 1 ? t->levels : 1;
    const bool is3d = t->kind == MFCS_TEX_3D;
    if (!format || (t->kind != MFCS_TEX_2D && !is3d) || (!is3d && t->layers > 1) || !t->width || !t->height ||
        levels > MFCS_MAX_LEVELS) {
        snprintf(err, err_size, "GPU: texture format %u kind %u %ux%u (%u layers, %u levels) not supported",
                 t->pixel_format, t->kind, t->width, t->height, t->layers, levels);
        return false;
    }
    /* MTLTextureSwizzle 0 zero, 1 one, 2..5 red..alpha; 0 = identity */
    const uint32_t sw = t->swizzle ? t->swizzle : MFCS_SWIZZLE_IDENTITY;
    unsigned char swizzle[4];
    for (unsigned c = 0; c < 4; ++c) {
        const unsigned v = sw >> (8 * c) & 0xffu;
        swizzle[c] = v == 0 ? PIPE_SWIZZLE_0 : v == 1 ? PIPE_SWIZZLE_1 : v <= 5 ? PIPE_SWIZZLE_X + (v - 2) : 0xff;
        if (swizzle[c] == 0xff) {
            snprintf(err, err_size, "GPU: texture swizzle 0x%08x", sw);
            return false;
        }
    }
    for (unsigned l = 0; l < levels; ++l) {
        const uint32_t pitch = l ? t->level_pitch[l] : t->pitch;
        const uint32_t h = MAX2(t->height >> l, 1u);
        if ((level_va[l] & 63u) || (pitch & 63u)) {
            snprintf(err, err_size, "GPU: texture level %u at 0x%llx pitch %u is not 64-byte aligned", l,
                     (unsigned long long)level_va[l], pitch);
            return false;
        }
        /* 3D: the slices of a level follow each other (mfcs.h), surface_stride is the slice stride */
        pan_cast_and_pack((uint8_t *)surfaces + l * MFMALI_SURFACE_BYTES, SURFACE_WITH_STRIDE, cfg) {
            cfg.pointer = level_va[l];
            cfg.row_stride = pitch;
            cfg.surface_stride = (uint64_t)pitch * h;
        }
    }
    pan_cast_and_pack(tex, TEXTURE, cfg) {
        cfg.dimension = is3d ? MALI_TEXTURE_DIMENSION_3D : MALI_TEXTURE_DIMENSION_2D;
        cfg.depth = is3d && t->layers ? t->layers : 1;
        cfg.format = mfmali_hw_format(format);
        cfg.width = t->width;
        cfg.height = t->height;
        cfg.sample_count = 1;
        cfg.swizzle = pan_translate_swizzle_4(swizzle);
        cfg.texel_ordering = MALI_TEXTURE_LAYOUT_LINEAR;
        cfg.levels = levels;
        cfg.minimum_lod = 0;
        cfg.maximum_lod = levels - 1;
        cfg.array_size = 1;
        cfg.surfaces = surfaces_va;
    }
    return true;
}

static enum mali_wrap_mode wrap(uint8_t mode) {
    switch (mode) {
    case MFCS_ADDR_REPEAT: return MALI_WRAP_MODE_REPEAT;
    case MFCS_ADDR_MIRROR_REPEAT: return MALI_WRAP_MODE_MIRRORED_REPEAT;
    case MFCS_ADDR_MIRROR_CLAMP_EDGE: return MALI_WRAP_MODE_MIRRORED_CLAMP_TO_EDGE;
    case MFCS_ADDR_CLAMP_ZERO:
    case MFCS_ADDR_CLAMP_BORDER: return MALI_WRAP_MODE_CLAMP_TO_BORDER;
    default: return MALI_WRAP_MODE_CLAMP_TO_EDGE;
    }
}

void mfmali_pack_sampler(void *desc, const struct mfcs_sampler *s) {
    /* clamp-to-zero is transparent black; other border colours: MFCS_BORDER_* */
    const float border_rgb = s->addr_s == MFCS_ADDR_CLAMP_ZERO || s->border != MFCS_BORDER_OPAQUE_WHITE ? 0.0f : 1.0f;
    const float border_a = s->addr_s != MFCS_ADDR_CLAMP_ZERO && s->border != MFCS_BORDER_TRANSPARENT_BLACK ? 1.0f : 0.0f;
    pan_cast_and_pack(desc, SAMPLER, cfg) {
        cfg.magnify_nearest = !s->mag_linear;
        cfg.minify_nearest = !s->min_linear;
        cfg.round_to_nearest_even = s->mag_linear || s->min_linear;
        cfg.normalized_coordinates = s->normalized;
        cfg.wrap_mode_s = wrap(s->addr_s);
        cfg.wrap_mode_t = wrap(s->addr_t);
        cfg.wrap_mode_r = wrap(s->addr_r);
        cfg.mipmap_mode = s->mip == 2 ? MALI_MIPMAP_MODE_TRILINEAR
                          : s->mip == 1 ? MALI_MIPMAP_MODE_NEAREST : MALI_MIPMAP_MODE_NONE;
        cfg.minimum_lod = s->mip && s->lod_clamp ? s->lod_min : 0.0f;
        cfg.maximum_lod = !s->mip ? 0.0f : s->lod_clamp ? MIN2(s->lod_max, 15.0f) : 15.0f;
        cfg.border_color_r = fui(border_rgb);
        cfg.border_color_g = fui(border_rgb);
        cfg.border_color_b = fui(border_rgb);
        cfg.border_color_a = fui(border_a);
    }
}

/* MTLBlendFactor 0..14 / MTLBlendOperation 0..4 as Gallium's */
static bool blend_factor(uint8_t f, enum pipe_blendfactor *out) {
    static const enum pipe_blendfactor map[15] = {
        PIPE_BLENDFACTOR_ZERO,          PIPE_BLENDFACTOR_ONE,        PIPE_BLENDFACTOR_SRC_COLOR,
        PIPE_BLENDFACTOR_INV_SRC_COLOR, PIPE_BLENDFACTOR_SRC_ALPHA,  PIPE_BLENDFACTOR_INV_SRC_ALPHA,
        PIPE_BLENDFACTOR_DST_COLOR,     PIPE_BLENDFACTOR_INV_DST_COLOR, PIPE_BLENDFACTOR_DST_ALPHA,
        PIPE_BLENDFACTOR_INV_DST_ALPHA, PIPE_BLENDFACTOR_SRC_ALPHA_SATURATE, PIPE_BLENDFACTOR_CONST_COLOR,
        PIPE_BLENDFACTOR_INV_CONST_COLOR, PIPE_BLENDFACTOR_CONST_ALPHA, PIPE_BLENDFACTOR_INV_CONST_ALPHA};
    if (f >= 15 || (f >= 11 && f <= 14)) return false; /* dual source; constants are not passed yet */
    *out = map[f];
    return true;
}

static bool blend_func(uint8_t op, enum pipe_blend_func *out) {
    static const enum pipe_blend_func map[5] = {PIPE_BLEND_ADD, PIPE_BLEND_SUBTRACT, PIPE_BLEND_REVERSE_SUBTRACT,
                                                PIPE_BLEND_MIN, PIPE_BLEND_MAX};
    if (op >= 5) return false;
    *out = map[op];
    return true;
}

/* The Gallium blend equation of a Metal colour attachment; false if it has no Gallium form here. */
static bool equation(const struct mfrp_color_desc *c, enum pipe_format format, struct pan_blend_equation *eq) {
    /* MTLColorWriteMask: 8 red, 4 green, 2 blue, 1 alpha -> Gallium's RGBA bits */
    const unsigned mask = (c->write_mask >> 3 & 1) | (c->write_mask >> 1 & 2) | (c->write_mask << 1 & 4) |
                          (c->write_mask << 3 & 8);
    memset(eq, 0, sizeof(*eq)); /* padding too: mfmali_blend.c compares equations bytewise */
    /* Metal does not blend integer targets */
    eq->blend_enable = c->blend != 0 && !util_format_is_pure_integer(format);
    eq->color_mask = mask;
    enum pipe_blend_func rgb_func = PIPE_BLEND_ADD, alpha_func = PIPE_BLEND_ADD;
    enum pipe_blendfactor rgb_src = PIPE_BLENDFACTOR_ONE, rgb_dst = PIPE_BLENDFACTOR_ZERO;
    enum pipe_blendfactor alpha_src = PIPE_BLENDFACTOR_ONE, alpha_dst = PIPE_BLENDFACTOR_ZERO;
    const bool ok = !c->blend || (blend_func(c->op_rgb, &rgb_func) && blend_func(c->op_a, &alpha_func) &&
                                  blend_factor(c->src_rgb, &rgb_src) && blend_factor(c->dst_rgb, &rgb_dst) &&
                                  blend_factor(c->src_a, &alpha_src) && blend_factor(c->dst_a, &alpha_dst));
    eq->rgb_func = rgb_func;
    eq->alpha_func = alpha_func;
    eq->rgb_src_factor = rgb_src;
    eq->rgb_dst_factor = rgb_dst;
    eq->alpha_src_factor = alpha_src;
    eq->alpha_dst_factor = alpha_dst;
    eq->is_float = util_format_is_float(format);
    return ok;
}

int mfmali_blend_mode(const struct mfrp_color_desc *c, unsigned rt_format, struct pan_blend_equation *out,
                      char *err, size_t err_size) {
    const enum pipe_format format = (enum pipe_format)rt_format;
    if (!equation(c, format, out)) {
        snprintf(err, err_size, "GPU: blend %u/%u op %u, alpha %u/%u op %u (dual source, constants or min/max)",
                 c->src_rgb, c->dst_rgb, c->op_rgb, c->src_a, c->dst_a, c->op_a);
        return -1;
    }
    /* Bifrost writes any format opaquely through the blend descriptor's conversion (pan_context.c
     * panfrost_get_blend); blending needs a blendable format and a fixed-function equation, else a shader. */
    if (pan_blend_is_opaque(*out)) return 0;
    const struct pan_blendable_format *bf = GENX(pan_blendable_format_from_pipe_format)(format);
    if (bf && bf->internal && pan_blend_can_fixed_function(PAN_ARCH, *out, true)) return 0;
    return 1;
}

void mfmali_pack_blend_off(void *desc) {
    pan_cast_and_pack(desc, BLEND, cfg) {
        cfg.enable = false;
        cfg.internal.mode = MALI_BLEND_MODE_OFF;
    }
}

bool mfmali_pack_blend(void *desc, const struct mfrp_color_desc *c, unsigned rt, unsigned rt_format,
                       unsigned out_type, uint64_t shader_pc, uint64_t shader_return, bool *reads_dest, char *err,
                       size_t err_size) {
    const enum pipe_format format = (enum pipe_format)rt_format;
    struct pan_blend_equation eq;
    const int mode = mfmali_blend_mode(c, rt_format, &eq, err, err_size);
    if (mode < 0) return false;
    if (mode == 1 && !shader_pc) {
        snprintf(err, err_size, "GPU: blend %u/%u op %u needs a blend shader", c->src_rgb, c->dst_rgb, c->op_rgb);
        return false;
    }
    /* the register format of the fragment output, as pan_blend.c get_register_format */
    enum mali_register_file_format reg;
    switch (out_type) {
    case nir_type_float16: reg = MALI_REGISTER_FILE_FORMAT_F16; break;
    case nir_type_float32: reg = MALI_REGISTER_FILE_FORMAT_F32; break;
    case nir_type_uint8:
    case nir_type_uint16: reg = MALI_REGISTER_FILE_FORMAT_U16; break;
    case nir_type_uint32: reg = MALI_REGISTER_FILE_FORMAT_U32; break;
    case nir_type_int8:
    case nir_type_int16: reg = MALI_REGISTER_FILE_FORMAT_I16; break;
    case nir_type_int32: reg = MALI_REGISTER_FILE_FORMAT_I32; break;
    default:
        snprintf(err, err_size, "GPU: fragment output type 0x%x", out_type);
        return false;
    }
    const nir_alu_type base = nir_alu_type_get_base_type((nir_alu_type)out_type);
    const bool int_out = base == nir_type_int || base == nir_type_uint;
    if (int_out != (bool)util_format_is_pure_integer(format)) {
        snprintf(err, err_size, "GPU: fragment output type 0x%x for target format %u", out_type, rt_format);
        return false;
    }
    const bool opaque = pan_blend_is_opaque(eq);
    *reads_dest = !opaque;
    pan_cast_and_pack(desc, BLEND, cfg) {
        cfg.load_destination = !opaque;
        cfg.round_to_fb_precision = true;
        cfg.srgb = util_format_is_srgb(format);
        if (mode == 1) {
            cfg.internal.mode = MALI_BLEND_MODE_SHADER;
            cfg.internal.shader.pc = (uint32_t)shader_pc;
            cfg.internal.shader.return_value = shader_return;
        } else {
            pan_blend_to_fixed_function_equation(eq, &cfg.equation);
            cfg.internal.mode = opaque ? MALI_BLEND_MODE_OPAQUE : MALI_BLEND_MODE_FIXED_FUNCTION;
            /* 4 whatever the format has, as panfrost_emit_blend ("if we want the conversion to work properly") */
            cfg.internal.fixed_function.num_comps = 4;
            cfg.internal.fixed_function.conversion.memory_format =
                GENX(pan_dithered_format_from_pipe_format)(format, false);
            cfg.internal.fixed_function.conversion.register_format = reg;
            cfg.internal.fixed_function.rt = rt;
        }
    }
    return true;
}

void mfmali_clear_words(unsigned rt_format, const double rgba[4], uint32_t out[4]) {
    const enum pipe_format format = (enum pipe_format)rt_format;
    memset(out, 0, 4 * sizeof(*out));
    if (util_format_is_pure_integer(format)) {
        /* raw in the tile buffer: the packed pixel repeated to fill 128 bits, as pan_clear.c pan_pack_raw */
        uint32_t value[4];
        uint8_t packed[16] = {0};
        for (unsigned c = 0; c < 4; ++c)
            value[c] = util_format_is_pure_sint(format) ? (uint32_t)(int32_t)rgba[c] : (uint32_t)rgba[c];
        util_format_pack_rgba(format, packed, value, 1);
        const unsigned size = util_format_get_blocksize(format);
        for (unsigned at = 0; at < 16; at += size)
            memcpy((uint8_t *)out + at, packed, size);
        return;
    }
    union pipe_color_union color;
    for (unsigned c = 0; c < 4; ++c)
        color.f[c] = (float)rgba[c];
    pan_pack_color(GENX(pan_blendable_formats), out, &color, format, false);
}

uint32_t mfmali_tile_conversion(unsigned rt_format, unsigned rt) {
    return (uint32_t)(GENX(pan_blend_get_internal_desc)((enum pipe_format)rt_format, rt, 32, false) >> 32);
}
