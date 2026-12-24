/* Which processes get the CPU Metal device, and on how many threads (CpuDevice.m). Kept apart from the
 * device so that the host tests (tests/mfcpu/process_policy_test.c) can check it.
 *
 * iconservicesagent builds the icon cache after the first login through RenderBox. On all four cores that
 * held the board for over 20 minutes (load ~340 on 27.3), so it got no Metal device (e51ab73). Without one
 * CoreImage has no renderer there ("No Metal renderer available") and every icon drawn from an SF Symbol
 * (ISGraphicIconConfiguration with ISSymbolName: most of System Settings' sidebar) came out empty
 * (27.3.1, 2026-12-24). It now gets the device on one thread. */
#ifndef ROCK3A_PROCESS_POLICY_H
#define ROCK3A_PROCESS_POLICY_H

#include <stdbool.h>
#include <string.h>

enum rock3a_metal_policy {
    ROCK3A_NO_METAL,         /* MALUM_NO_METAL_APP: the frameworks use Apple's CPU renderers */
    ROCK3A_METAL,            /* the device, shaders on every core (MFCPU_THREADS) */
    ROCK3A_METAL_ONE_THREAD, /* the device, shaders on one thread unless MFCPU_THREADS says otherwise */
};

/* `prog` is getprogname() (may be NULL), `no_metal_env` whether MALUM_NO_METAL_APP is set. WindowServer's
 * own opt-in is checked by the caller. */
static inline enum rock3a_metal_policy rock3a_metal_policy(const char *prog, bool no_metal_env) {
    static const char *const one_thread[] = {"iconservicesagent"};
    if (no_metal_env) return ROCK3A_NO_METAL;
    for (unsigned i = 0; prog && i < sizeof one_thread / sizeof one_thread[0]; ++i)
        if (!strcmp(prog, one_thread[i])) return ROCK3A_METAL_ONE_THREAD;
    return ROCK3A_METAL;
}

#endif
