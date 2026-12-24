/* rock3a_metal_policy (malum-metal/rock3a/cpu/process_policy.h): iconservicesagent had no Metal device, so
 * CoreImage had no renderer and the System Settings symbol icons came out empty (2026-12-24). It gets the
 * device on one thread; MALUM_NO_METAL_APP still turns Metal off for any process. */
#include "process_policy.h"

#include <stdio.h>

static int failures;
#define CHECK(c)                                                                                            \
    do {                                                                                                    \
        if (!(c)) {                                                                                         \
            printf("FAIL line %d: %s\n", __LINE__, #c);                                                     \
            failures++;                                                                                     \
        }                                                                                                   \
    } while (0)

int main(void) {
    CHECK(rock3a_metal_policy("iconservicesagent", false) == ROCK3A_METAL_ONE_THREAD);
    CHECK(rock3a_metal_policy("iconservicesagent", true) == ROCK3A_NO_METAL);
    CHECK(rock3a_metal_policy("Dock", false) == ROCK3A_METAL);
    CHECK(rock3a_metal_policy("Dock", true) == ROCK3A_NO_METAL);
    CHECK(rock3a_metal_policy("iconservicesd", false) == ROCK3A_METAL); /* whole names only */
    CHECK(rock3a_metal_policy(NULL, false) == ROCK3A_METAL);
    if (failures) return 1;
    printf("ALL PASS\n");
    return 0;
}
