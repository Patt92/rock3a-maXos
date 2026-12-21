/* mfmali_draw.h - an mfcpu render pass on the Mali-G52.
 *
 * At pass end (mfcpu_pass.c) the recorded draws become one job chain on the GPU: per draw a vertex job
 * (the vertex function over the draw's index range into the pass's varying buffers) and a tiler job, each
 * tiler job depending on the previous one so primitives keep their order; then one fragment job renders
 * the tiles into colour attachment 0. Load (and don't care, which the CPU path also keeps) is a first draw
 * that copies the attachment into the tile buffer (mfmali_pipe.c's preload program); clear is the
 * tile-buffer clear. The pass is drawn on the GPU only if every draw is supported; otherwise nothing is
 * written and the caller draws it on the CPU. */
#ifndef MFMALI_DRAW_H
#define MFMALI_DRAW_H

#include <stddef.h>

struct mfrp_pass;

/* 1: drawn on the GPU. 0: not drawn, nothing written; `why` says why (the CPU draws it).
 * -1: the fragment job failed after it may have written tiles; `why` says how and what the pass drew. */
int mfmali_pass_run(struct mfrp_pass *pass, char *why, size_t why_size);

#endif
