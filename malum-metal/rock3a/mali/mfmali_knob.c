/* Diagnostic switches: the letters of /private/tmp/malum_mali_knobs (mfmali_dev.h).
 *
 * mfmali_knob is asked several times per draw. Opening the file on every call showed up in WindowServer
 * profiles (2026-12-24, about 100 of 643 busy samples in open), so the file is read at most once a second:
 * a change takes up to a second to apply. */
#include "mfmali_dev.h"

#include "mfcpu_render.h"

#include <fcntl.h>
#include <stdint.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

#define KNOB_FILE "/private/tmp/malum_mali_knobs"
#define KNOB_RECHECK_NS 1000000000ull

static char knobs[16];      /* the letters read last */
static uint64_t next_check; /* monotonic ns; the thread that moves it reads the file */

static uint64_t now_ns(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint64_t)ts.tv_sec * 1000000000ull + (uint64_t)ts.tv_nsec;
}

/* The file's letters into `knobs`, true when they differ from what was read before (always on `first`).
 * The GPU's threads read `knobs` while one writes it; a letter is a single character, so a reader sees a
 * letter either before or after the change. */
static bool read_knobs(bool first) {
    char next[sizeof(knobs)];
    const int kfd = open(KNOB_FILE, O_RDONLY);
    const long n = kfd >= 0 ? read(kfd, next, sizeof(next) - 1) : -1;
    if (kfd >= 0) close(kfd);
    next[n > 0 ? n : 0] = 0;
    if (!first && !strcmp(next, knobs)) return false;
    memcpy(knobs, next, sizeof(knobs));
    return true;
}

const char *mfmali_knobs_init(void) {
    __atomic_store_n(&next_check, now_ns() + KNOB_RECHECK_NS, __ATOMIC_RELAXED);
    read_knobs(true);
    return knobs;
}

bool mfmali_knob(char c) {
    const uint64_t now = now_ns();
    uint64_t due = __atomic_load_n(&next_check, __ATOMIC_RELAXED);
    if (now >= due &&
        __atomic_compare_exchange_n(&next_check, &due, now + KNOB_RECHECK_NS, false, __ATOMIC_RELAXED,
                                    __ATOMIC_RELAXED) &&
        read_knobs(false))
        mfcpu_log("GPU: diagnostic knobs '%s'", knobs);
    return strchr(knobs, c) != NULL;
}
