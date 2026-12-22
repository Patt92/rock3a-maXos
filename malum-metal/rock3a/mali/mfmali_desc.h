/* mfmali_desc.h - Metal state as Mali-G52 (Bifrost v7) descriptors: vertex and pixel formats, textures,
 * samplers, blending. Linear textures follow pan_mod.c's v7 rule (base and row stride 64-byte aligned);
 * blending is fixed function only (pan_blend_can_fixed_function), without blend constants. Every refusal
 * comes with a reason so the pass can be drawn on the CPU. */
#ifndef MFMALI_DESC_H
#define MFMALI_DESC_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "mfcs.h"

#define MFMALI_TEXTURE_BYTES 32u
#define MFMALI_SURFACE_BYTES 16u
#define MFMALI_SAMPLER_BYTES 32u
#define MFMALI_BLEND_BYTES 16u

/* enum pipe_format of a MTLVertexFormat / MTLPixelFormat; 0 (PIPE_FORMAT_NONE) when not supported. */
unsigned mfmali_vertex_format(uint8_t mtl);
unsigned mfmali_pixel_format(uint32_t mtl);
/* The hardware format word of a pipe format (pan_format_from_pipe_format). */
uint32_t mfmali_hw_format(unsigned pipe_format);
/* The hardware format word of a varying of nir_alu_type `type` with `comps` components. */
uint32_t mfmali_varying_format(unsigned type, unsigned comps);
uint32_t mfmali_special_format(bool psiz); /* position (SNAP_4) or point size (R16F) varying */

/* A 2D texture whose level l is at level_va[l]: the TEXTURE descriptor at `tex` and its levels' surfaces at
 * `surfaces` (MFMALI_SURFACE_BYTES each, GPU address surfaces_va). */
bool mfmali_pack_texture(void *tex, void *surfaces, uint64_t surfaces_va, const struct mfcs_texture *t,
                         const uint64_t *level_va, char *err, size_t err_size);
void mfmali_pack_sampler(void *desc, const struct mfcs_sampler *s);
struct pan_blend_equation;
/* How a render target in `rt_format` is written: 0 in the blend descriptor (opaque or fixed function), 1 by
 * a blend shader (mfmali_blend.c), -1 not at all (err). *eq: the Gallium equation. */
int mfmali_blend_mode(const struct mfrp_color_desc *c, unsigned rt_format, struct pan_blend_equation *eq,
                      char *err, size_t err_size);
/* The BLEND descriptor of render target `rt` for a fragment output of nir_alu_type `out_type`; mode 1 needs
 * the blend shader's address and return address (the fragment shader's code + its return offset, or 0).
 * *reads_dest tells whether the tile buffer is read (no forward pixel kill then). */
bool mfmali_pack_blend(void *desc, const struct mfrp_color_desc *c, unsigned rt, unsigned rt_format,
                       unsigned out_type, uint64_t shader_pc, uint64_t shader_return, bool *reads_dest, char *err,
                       size_t err_size);
/* The BLEND descriptor of a render target a draw leaves alone (no attachment, write mask 0 or no fragment
 * output for it), as panfrost_emit_blend disables unbacked targets. */
void mfmali_pack_blend_off(void *desc);
/* The conversion word LD_TILE needs to read render target `rt` of `rt_format` as 32-bit values (the upper
 * half of pan_blend_get_internal_desc, as Mesa's blend shaders load the destination). */
uint32_t mfmali_tile_conversion(unsigned rt_format, unsigned rt);
/* Tile-buffer clear words of a colour (pan_pack_color). */
void mfmali_clear_words(unsigned rt_format, const double rgba[4], uint32_t out[4]);

#endif
