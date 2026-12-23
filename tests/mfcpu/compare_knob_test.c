/* Host test of the diagnostic comparison in mfcpu_pass.c (knob C): a pass the GPU draws is drawn again on
 * the CPU and compared. Its regression (2026-12-23): with knob C on, WindowServer crashed in the comparison
 * at its first pass with more than four draws. Here knob C is on, the GPU "draws" every pass (stub), and
 * passes with 1 to 9 draws and two colour attachments run through mfrp_pass_end. Built with the address
 * sanitizer by tests/test_rock3a_mfcpu.py; mfcpu_pass.c, mfcpu_draw.c and mfcpu_mem.c are the real ones,
 * the rest of the back end is tests/mfcpu/mfcpu_pass_stubs.c. Prints "ALL PASS" when every check holds. */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "mfcpu.h"
#include "mfcpu_mem.h"
#include "mfcpu_render.h"
#include "mfmali.h"

static int failures;
#define CHECK(c)                                                                                             \
    do {                                                                                                     \
        if (!(c)) {                                                                                          \
            printf("FAIL %s:%d %s\n", __FILE__, __LINE__, #c);                                               \
            ++failures;                                                                                      \
        }                                                                                                    \
    } while (0)

/* mfmali.h: knob C is on, and the GPU draws every pass. */
bool mfmali_dev_ready(void) { return true; }
void mfmali_dev_forget(uint32_t handle) { (void)handle; }
bool mfmali_knob(char knob) { return knob == 'C'; }
int mfmali_pass_run(struct mfrp_pass *pass, char *why, size_t why_size) {
    (void)pass, (void)why, (void)why_size;
    return 1;
}

int main(void) {
    enum { W = 8, H = 8, Pitch = W * 4 };
    static uint8_t target0[H * Pitch], target1[H * Pitch];
    uint32_t va = 0;
    const uint32_t h0 = mfcpu_mem_register(target0, sizeof(target0), &va);
    const uint32_t h1 = mfcpu_mem_register(target1, sizeof(target1), &va);
    CHECK(h0 && h1);
    struct mfrp_pipeline *pipeline = calloc(1, sizeof(*pipeline));
    CHECK(pipeline);
    if (!pipeline) return 1;
    pipeline->refs = 1;
    static const uint8_t bytes[16];
    for (unsigned draws = 1; draws <= 9; draws++) {
        struct mfrp_pass_desc pd;
        memset(&pd, 0, sizeof(pd));
        pd.width = W;
        pd.height = H;
        /* a second colour attachment: the comparison takes the pass (compare_begin) */
        pd.color[0] = (struct mfrp_attachment){.pixel_format = 80, .handle = h0, .width = W, .height = H,
                                               .pitch = Pitch, .load = 1, .store = 1};
        pd.color[1] = (struct mfrp_attachment){.pixel_format = 80, .handle = h1, .width = W, .height = H,
                                               .pitch = Pitch, .load = 1, .store = 1};
        char err[256] = "";
        struct mfrp_pass *pass = mfrp_pass_begin(&pd, err, sizeof(err));
        CHECK(pass);
        if (!pass) continue;
        struct mfrp_draw_state st;
        memset(&st, 0, sizeof(st));
        st.pipeline = pipeline;
        st.vs.buffers[0].bytes = bytes;
        st.vs.buffers[0].bytes_len = sizeof(bytes);
        struct mfrp_draw dr;
        memset(&dr, 0, sizeof(dr));
        dr.primitive = 3; /* triangles (mfcpu_draw.c PRIM_TRIANGLE) */
        dr.vertex_count = 3;
        dr.instance_count = 1;
        for (unsigned i = 0; i < draws; i++) CHECK(mfrp_draw(pass, &st, &dr, err, sizeof(err)) == 1);
        uint64_t us = 0;
        mfrp_pass_end(pass, &us, err, sizeof(err)); /* frees the pass, whatever it returns */
        CHECK(pipeline->refs == 1);                 /* every recorded draw released its reference */
    }
    free(pipeline);
    if (failures) return 1;
    puts("ALL PASS");
    return 0;
}
