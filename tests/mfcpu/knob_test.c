/* mfmali_knob.c reads /private/tmp/malum_mali_knobs at most once a second (it opened the file on every call,
 * several times per draw: about a sixth of WindowServer's busy samples on 2026-12-24). open() is replaced
 * here: the knob file is a temporary file the test writes, and its opens are counted. */
#include "mfmali_dev.h"

#include <fcntl.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

static char path[64];
static int opens, logs;
static char last_log[128];

int open(const char *file, int flags, ...) {
    if (strcmp(file, "/private/tmp/malum_mali_knobs")) {
        fprintf(stderr, "unexpected open of %s\n", file);
        abort();
    }
    opens++;
    (void)flags;
    return openat(AT_FDCWD, path, O_RDONLY);
}

void mfcpu_log(const char *fmt, ...) {
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(last_log, sizeof(last_log), fmt, ap);
    va_end(ap);
    logs++;
}

static void set_knobs(const char *letters) {
    FILE *f = fopen(path, "w");
    if (!f) abort();
    fputs(letters, f);
    fclose(f);
}

static int failures;
#define CHECK(c)                                                                                            \
    do {                                                                                                    \
        if (!(c)) {                                                                                         \
            printf("FAIL line %d: %s\n", __LINE__, #c);                                                     \
            failures++;                                                                                     \
        }                                                                                                   \
    } while (0)

int main(void) {
    snprintf(path, sizeof(path), "/tmp/knob_test.%d", (int)getpid());
    set_knobs("F");
    CHECK(!strcmp(mfmali_knobs_init(), "F"));
    CHECK(opens == 1);

    for (int i = 0; i < 100000; i++) {
        CHECK(mfmali_knob('F'));
        CHECK(!mfmali_knob('C'));
    }
    CHECK(opens == 1); /* within the second: no open at all */
    CHECK(logs == 0);

    set_knobs("C");
    usleep(1100 * 1000);
    CHECK(mfmali_knob('C')); /* the change applies after a second */
    CHECK(!mfmali_knob('F'));
    CHECK(opens == 2);
    CHECK(logs == 1 && !strcmp(last_log, "GPU: diagnostic knobs 'C'"));

    unlink(path); /* no file: no letters */
    usleep(1100 * 1000);
    CHECK(!mfmali_knob('C'));
    CHECK(opens == 3);
    CHECK(logs == 2 && !strcmp(last_log, "GPU: diagnostic knobs ''"));

    if (failures) return 1;
    printf("ALL PASS\n");
    return 0;
}
