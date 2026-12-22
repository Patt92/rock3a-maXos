/* mfmali_blend.h - blend shaders for render targets the Mali-G52 cannot blend in fixed function (float
 * formats such as WindowServer's RGBA16F on v7): Mesa's own pan_blend_create_shader, compiled with
 * is_blend, uploaded into the shader region and kept per (render target, format, equation, fragment output
 * type). Callers hold mfmali_lock(). */
#ifndef MFMALI_BLEND_H
#define MFMALI_BLEND_H

#include <stddef.h>
#include <stdint.h>

struct pan_blend_equation;

/* GPU address of the blend shader, or 0 and a reason in err. */
uint64_t mfmali_blend_shader(unsigned rt, unsigned rt_format, const struct pan_blend_equation *eq, unsigned src_type,
                             char *err, size_t err_size);

#endif
