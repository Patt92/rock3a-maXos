// Diagnostic for the already installed ROCK 3A run-14 service. No AppKit, Metal or WindowServer.
#include "rock3a-present.h"
#ifdef R3_CROSS
#include "rock3a-darwin.h"
#else
#include <CoreFoundation/CoreFoundation.h>
#include <IOKit/IOKitLib.h>
#include <IOSurface/IOSurface.h>
#include <stdio.h>
#include <unistd.h>
#include <mach/mach_time.h>
#endif
#ifdef R3_METAL
extern bool rock3a_metal_test(IOSurfaceRef surface);
#elif defined(R3_CPU)
#include "rock3a-raster.h"
#endif

static bool checked(const char *step, kern_return_t rc) {
    if (rc == KERN_SUCCESS) return true;
    fprintf(stderr, "FAIL %s: 0x%08x\n", step, (unsigned)rc);
    return false;
}

static IOSurfaceRef make_surface(bool cursor) {
    const int32_t w = cursor ? R3_CURSOR : R3_WIDTH, h = cursor ? R3_CURSOR : R3_HEIGHT;
    const CFStringRef keys[] = {kIOSurfaceWidth,       kIOSurfaceHeight,      kIOSurfaceBytesPerElement,
                                kIOSurfaceBytesPerRow, kIOSurfacePixelFormat, kIOSurfaceAllocSize};
    const int32_t values[] = {w, h, 4, w * 4, R3_BGRA, w * h * 4};
    CFMutableDictionaryRef props =
        CFDictionaryCreateMutable(NULL, 0, &kCFTypeDictionaryKeyCallBacks, &kCFTypeDictionaryValueCallBacks);
    if (!props) return NULL;
    for (unsigned i = 0; i < sizeof(values) / sizeof(values[0]); i++) {
        CFNumberRef v = CFNumberCreate(NULL, kCFNumberSInt32Type, &values[i]);
        if (!v) {
            CFRelease(props);
            return NULL;
        }
        CFDictionarySetValue(props, keys[i], v);
        CFRelease(v);
    }
    IOSurfaceRef s = IOSurfaceCreate(props);
    CFRelease(props);
    if (!s) return NULL;
    if (IOSurfaceGetWidth(s) != (size_t)w || IOSurfaceGetHeight(s) != (size_t)h ||
        IOSurfaceGetPixelFormat(s) != R3_BGRA || IOSurfaceGetPlaneCount(s) ||
        IOSurfaceGetBytesPerElement(s) != 4 || !IOSurfaceGetID(s)) {
        CFRelease(s);
        return NULL;
    }
    return s;
}

static bool paint(IOSurfaceRef surface, bool pointer, unsigned page) {
    if (!checked("IOSurfaceLock", IOSurfaceLock(surface, 0, NULL))) return false;
    bool ok = r3_draw(IOSurfaceGetBaseAddress(surface), IOSurfaceGetBytesPerRow(surface),
                      IOSurfaceGetAllocSize(surface), pointer, page);
    if (!ok) fprintf(stderr, "FAIL invalid surface layout\n");
    return checked("IOSurfaceUnlock", IOSurfaceUnlock(surface, 0, NULL)) && ok;
}

static bool scalar(io_connect_t c, uint32_t selector, const uint64_t *in, uint32_t inputs, uint64_t *out,
                   uint32_t expected) {
    uint32_t count = expected;
    kern_return_t rc = IOConnectCallScalarMethod(c, selector, in, inputs, out, &count);
    if (rc || count != expected) {
        fprintf(stderr, "FAIL selector=%u rc=0x%08x outputs=%u expected=%u\n", selector, (unsigned)rc, count,
                expected);
        return false;
    }
    return true;
}

static bool present(io_connect_t c, unsigned step, uint32_t base, uint32_t pointer) {
    uint64_t ticket = 0;
    R3Record record;
    if (!scalar(c, 4, NULL, 0, &ticket, 1)) return false;
    if (!r3_record(&record, step, ticket, base, pointer)) {
        fprintf(stderr, "FAIL invalid ticket or surface IDs\n");
        return false;
    }
    if (!checked("SwapSubmit",
                 IOConnectCallMethod(c, 5, NULL, 0, &record, sizeof(record), NULL, NULL, NULL, NULL)))
        return false;
    uint64_t wait[] = {ticket, 0x80000000u}, value = 0;
    if (!scalar(c, 6, wait, 2, NULL, 0) || !scalar(c, 91, NULL, 0, &value, 1) || value != ticket)
        return false;
    for (uint64_t layer = 0; layer < 2; layer++) {
        const uint64_t expected = layer ? (step == R3_STEPS ? 0 : pointer) : base;
        if (!scalar(c, 83, &layer, 1, &value, 1) || value != expected) {
            fprintf(stderr, "FAIL displayed ID layer=%u\n", (unsigned)layer);
            return false;
        }
    }
    return true;
}

#ifdef R3_CPU
static bool cpu_test(io_connect_t c, IOSurfaceRef base, IOSurfaceRef pointer) {
    mach_timebase_info_data_t tb;
    if (!checked("timebase", mach_timebase_info(&tb)) || !tb.denom || !tb.numer) return false;
    const double ms = (double)tb.numer / tb.denom / 1e6;
    if (!paint(pointer, true, 0)) return false;
    uint64_t draw = 0, send = 0, verify = 0;
    for (unsigned i = 0; i < R3_FRAMES; ++i) {
        r3_inputs(i);
        if (!checked("lock", IOSurfaceLock(base, 0, NULL))) return false;
        uint8_t *dst = IOSurfaceGetBaseAddress(base);
        const size_t pitch = IOSurfaceGetBytesPerRow(base), length = IOSurfaceGetAllocSize(base);
        const uint64_t begin = mach_absolute_time();
        bool rendered = r3_raster(dst, pitch, length, i);
        const uint64_t drawn = mach_absolute_time();
        const unsigned mismatches = rendered ? r3_diff(dst, pitch, i) : UINT32_MAX;
        const uint64_t compared = mach_absolute_time();
        if (!checked("unlock", IOSurfaceUnlock(base, 0, NULL))) return false;
        if (mismatches) {
            fprintf(stderr, "FAIL CPU frame=%u rendered=%d mismatches=%u\n", i + 1, rendered, mismatches);
            return false;
        }
        draw += drawn - begin;
        verify += compared - drawn;
        const uint64_t start = mach_absolute_time();
        if (c && !present(c, 3 * i, IOSurfaceGetID(base), IOSurfaceGetID(pointer))) return false;
        const uint64_t end = mach_absolute_time();
        if (c) send += end - start;
        printf("CPU %02u pixels=OK draw=%.3f ms verify=%.3f ms submit+ack=%.3f ms\n", i + 1,
               (drawn - begin) * ms, (compared - drawn) * ms, c ? (end - start) * ms : 0.0);
        if (c && usleep(650000)) return false;
    }
    printf("CPU mean n=%u draw=%.3f ms verify=%.3f ms submit+ack=%.3f ms\n", R3_FRAMES, draw * ms / R3_FRAMES,
           verify * ms / R3_FRAMES, send * ms / R3_FRAMES);
    return true;
}
#endif

static bool exercise(io_connect_t c, IOSurfaceRef base, IOSurfaceRef pointer) {
    uint64_t dimensions[2] = {0}, link = 0;
    if (!scalar(c, 8, NULL, 0, dimensions, 2) || !scalar(c, 25, NULL, 0, &link, 1)) return false;
    if (dimensions[0] != R3_WIDTH || dimensions[1] != R3_HEIGHT || link != 1) {
        fprintf(stderr, "FAIL expected 1920x1080 with active HDMI\n");
        return false;
    }
    printf("OPEN 1920x1080 HDMI active\n");
#ifdef R3_METAL
    if (!rock3a_metal_test(base) || !paint(pointer, true, 0) ||
        !present(c, 0, IOSurfaceGetID(base), IOSurfaceGetID(pointer))) return false;
    for (unsigned i = 0; i < 6; ++i) if (usleep(500000)) return false;
    return true;
#elif defined(R3_CPU)
    return cpu_test(c, base, pointer);
#else
    if (!paint(pointer, true, 0)) return false;
    for (unsigned i = 0; i <= R3_STEPS; i++) {
        if (i < R3_STEPS && i % 3 == 0 && !paint(base, false, i / 3)) return false;
        if (!present(c, i, IOSurfaceGetID(base), IOSurfaceGetID(pointer))) {
            fprintf(stderr, "FAIL submission %u/%u\n", i + 1, R3_STEPS + 1);
            return false;
        }
        if (i < R3_STEPS && i % 3 == 0) printf("APP %02u acknowledged\n", i / 3 + 1);
        if (usleep(i == R3_STEPS ? 800000 : 250000)) return false;
    }
    return true;
#endif
}

int main(int argc, char **argv) {
    const bool local = argc == 2 && !strcmp(argv[1], "--local");
    if (!local && (argc != 2 || strcmp(argv[1], "--board"))) {
        fprintf(stderr, "usage: rock3a-present --local | --board\n");
        return 2;
    }
    setbuf(stdout, NULL);
    IOSurfaceRef base = make_surface(false), pointer = make_surface(true);
    bool ok = false;
    if (!base || !pointer)
        fprintf(stderr, "FAIL IOSurface creation/layout\n");
    else if (local) {
#ifdef R3_METAL
        ok = rock3a_metal_test(base);
#elif defined(R3_CPU)
        ok = cpu_test(IO_OBJECT_NULL, base, pointer);
#else
        ok = paint(base, false, 0) && paint(pointer, true, 0) && paint(base, false, 11);
#endif
        if (ok) puts("LOCAL OK: two BGRA IOSurfaces; no board connection tested");
    } else {
        // The driver publishes an IOService with a registry name, not a class of that name.
        CFMutableDictionaryRef match = IOServiceNameMatching("MalumRock3aPresent");
        io_service_t service =
            match ? IOServiceGetMatchingService(kIOMainPortDefault, match) : IO_OBJECT_NULL;
        if (!service)
            fprintf(stderr, "FAIL MalumRock3aPresent not found (run on ROCK 3A, not the Mac)\n");
        else {
            io_connect_t c = IO_OBJECT_NULL;
            kern_return_t rc = IOServiceOpen(service, mach_task_self(), 0, &c);
            IOObjectRelease(service);
            if (checked("IOServiceOpen", rc) && c) {
                ok = exercise(c, base, pointer);
                if (!checked("IOServiceClose", IOServiceClose(c))) ok = false;
#ifdef R3_METAL
                if (ok) puts("BOARD OK: software command buffer presented, not a system Metal device");
#elif defined(R3_CPU)
                if (ok)
                    puts("BOARD CPU OK: 12 full frames verified and acknowledged; inspect HDMI separately");
#else
                if (ok) puts("BOARD OK: 37 submissions acknowledged; check HDMI and console visually");
#endif
            }
        }
    }
    if (pointer) CFRelease(pointer);
    if (base) CFRelease(base);
    return ok ? 0 : 1;
}
