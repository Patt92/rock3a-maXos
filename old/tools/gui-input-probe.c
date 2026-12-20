/* Diagnostic use of the installed CoreGraphics public cursor APIs. */
#include <dlfcn.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

int main(int argc, char **argv)
{
    void *cg = dlopen("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics", RTLD_NOW);
    if (!cg) { fprintf(stderr, "%s\n", dlerror()); return 2; }
    uint32_t (*counter)(int32_t, uint32_t) = dlsym(cg, "CGEventSourceCounterForEventType");
    int32_t (*couple)(unsigned char) = dlsym(cg, "CGAssociateMouseAndMouseCursorPosition");
    if (!counter || !couple) { fprintf(stderr, "Missing CoreGraphics symbol\n"); return 2; }
    printf("CG HID counters leftDown=%u moved=%u keyDown=%u\n", counter(1,1),counter(1,5),counter(1,10));
    if (argc == 2 && !strcmp(argv[1], "recouple"))
        printf("CGAssociateMouseAndMouseCursorPosition(true)=%d\n", couple(1));
    return 0;
}
