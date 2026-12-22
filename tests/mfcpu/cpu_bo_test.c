/* Host test of malum-metal/rock3a/cpu/cpu_bo.c: the V3D user client's buffer requests answered in
 * user space for the ROCK 3A CPU renderer. IOKit, IOSurface and the Darwin mmap flags are stubbed
 * here; the memory registry is the real mfcpu_mem.c. Prints "ALL PASS" when every check holds. */
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "cpu_bo.h"
#include "mfcpu_mem.h"
#include "../../malum-kext/v3d_jobs.h"

#undef IOConnectCallScalarMethod
#undef IOConnectCallMethod
#undef IOConnectCallStructMethod
#undef IOConnectMapMemory64
#undef IOConnectUnmapMemory64

typedef int kern_return_t;
typedef uint32_t mach_port_t;
kern_return_t rock3a_bo_call_scalar(mach_port_t, uint32_t, const uint64_t *, uint32_t, uint64_t *, uint32_t *);
kern_return_t rock3a_bo_call_method(mach_port_t, uint32_t, const uint64_t *, uint32_t, const void *, size_t,
                                    uint64_t *, uint32_t *, void *, size_t *);
kern_return_t rock3a_bo_call_struct(mach_port_t, uint32_t, const void *, size_t, void *, size_t *);
kern_return_t rock3a_bo_map(mach_port_t, uint32_t, mach_port_t, uint64_t *, uint64_t *, uint32_t);
kern_return_t rock3a_bo_unmap(mach_port_t, uint32_t, mach_port_t, uint64_t);

static int failures;
#define CHECK(c)                                                                                             \
    do {                                                                                                     \
        if (!(c)) {                                                                                          \
            printf("FAIL %s:%d %s\n", __FILE__, __LINE__, #c);                                               \
            ++failures;                                                                                      \
        }                                                                                                    \
    } while (0)

/* --- stubs: a real connection is forwarded to IOKit --- */
static int forwarded, cf_released, logged, unmapped;
kern_return_t IOConnectCallScalarMethod(mach_port_t c, uint32_t s, const uint64_t *i, uint32_t n, uint64_t *o,
                                        uint32_t *on) {
    (void)c, (void)s, (void)i, (void)n, (void)o, (void)on;
    return ++forwarded, 0x1234;
}
kern_return_t IOConnectCallMethod(mach_port_t c, uint32_t s, const uint64_t *i, uint32_t n, const void *is,
                                  size_t isn, uint64_t *o, uint32_t *on, void *os, size_t *osn) {
    (void)c, (void)s, (void)i, (void)n, (void)is, (void)isn, (void)o, (void)on, (void)os, (void)osn;
    return ++forwarded, 0x1234;
}
kern_return_t IOConnectCallStructMethod(mach_port_t c, uint32_t s, const void *is, size_t isn, void *os,
                                        size_t *osn) {
    (void)c, (void)s, (void)is, (void)isn, (void)os, (void)osn;
    return ++forwarded, 0x1234;
}
kern_return_t IOConnectMapMemory64(mach_port_t c, uint32_t t, mach_port_t task, uint64_t *a, uint64_t *z,
                                   uint32_t o) {
    (void)c, (void)t, (void)task, (void)a, (void)z, (void)o;
    return ++forwarded, 0x1234;
}
kern_return_t IOConnectUnmapMemory64(mach_port_t c, uint32_t t, mach_port_t task, uint64_t a) {
    (void)c, (void)t, (void)task, (void)a;
    return ++forwarded, 0x1234;
}
static uint8_t surface_memory[3 * 4096];
static int surface_object;
void *IOSurfaceLookup(uint32_t id) { return id == 77 ? &surface_object : NULL; }
void *IOSurfaceGetBaseAddress(void *s) { return s == &surface_object ? surface_memory : NULL; }
size_t IOSurfaceGetAllocSize(void *s) { return s == &surface_object ? sizeof surface_memory : 0; }
void CFRelease(void *cf) { cf_released += cf == &surface_object; }
/* Darwin's anonymous private mapping (flags 0x1002) on top of calloc */
void *mmap(void *addr, size_t len, int prot, int flags, int fd, long offset) {
    if (addr || prot != 3 || flags != 0x1002 || fd != -1 || offset) return (void *)-1;
    void *p = calloc(1, len);
    return p ? p : (void *)-1;
}
int munmap(void *addr, size_t len) {
    (void)len;
    free(addr);
    return ++unmapped, 0;
}
void os_unfair_lock_lock(void *lock) { (void)lock; }
void os_unfair_lock_unlock(void *lock) { (void)lock; }
void mfws_log(const char *fmt, ...) {
    char line[256];
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(line, sizeof line, fmt, ap);
    va_end(ap);
    if (strstr(line, "CPU: V3D user-client request")) ++logged;
}

int main(void) {
    const mach_port_t cpu = MALUM_ROCK3A_CPU_CONN;
    uint64_t out[3] = {0}, in = 100000, addr = 0, size = 0;
    uint32_t n = 3;

    /* CREATE_BUFFER: page-rounded, zeroed, registered; the mapping is the registered memory */
    CHECK(rock3a_bo_call_scalar(cpu, MALUM_CREATE_BUFFER, &in, 1, out, &n) == 0);
    const uint32_t handle = (uint32_t)out[0], va = (uint32_t)out[1];
    CHECK(n == 3 && handle && va && out[2] == 114688);
    CHECK(rock3a_bo_map(cpu, handle, 0, &addr, &size, 0x301) == 0 && addr && size == 114688);
    uint8_t *cpu_view = (uint8_t *)(uintptr_t)addr;
    CHECK(cpu_view[0] == 0 && cpu_view[114687] == 0);
    cpu_view[4000] = 0x5a;
    uint64_t avail = 0;
    const uint8_t *backend_view = mfcpu_mem_host(handle, 4000, 1, &avail);
    CHECK(backend_view == cpu_view + 4000 && *backend_view == 0x5a && avail == 114688 - 4000);
    uint64_t h64 = handle;
    CHECK(rock3a_bo_call_scalar(cpu, MALUM_SYNC_BUFFER, &h64, 1, NULL, NULL) == 0);
    CHECK(rock3a_bo_unmap(cpu, handle, 0, addr) == 0 && mfcpu_mem_host(handle, 0, 1, NULL));

    /* IMPORT_SURFACE: the surface's own memory, held until release */
    uint64_t sid = 77;
    n = 3;
    CHECK(rock3a_bo_call_scalar(cpu, MALUM_IMPORT_SURFACE, &sid, 1, out, &n) == 0);
    const uint32_t imported = (uint32_t)out[0];
    CHECK(imported && imported != handle && out[1] && out[1] != va && out[2] == sizeof surface_memory);
    CHECK(mfcpu_mem_host(imported, 8, 4, NULL) == surface_memory + 8);
    sid = 78;
    CHECK(rock3a_bo_call_scalar(cpu, MALUM_IMPORT_SURFACE, &sid, 1, out, &n) != 0);

    /* RELEASE_BUFFER: unregistered and freed (unmapped or released), and only once */
    h64 = handle;
    CHECK(rock3a_bo_call_scalar(cpu, MALUM_RELEASE_BUFFER, &h64, 1, NULL, NULL) == 0);
    CHECK(unmapped == 1 && !mfcpu_mem_host(handle, 0, 1, NULL));
    CHECK(rock3a_bo_call_scalar(cpu, MALUM_RELEASE_BUFFER, &h64, 1, NULL, NULL) != 0);
    CHECK(rock3a_bo_call_scalar(cpu, MALUM_SYNC_BUFFER, &h64, 1, NULL, NULL) != 0);
    CHECK(rock3a_bo_map(cpu, handle, 0, &addr, &size, 0) != 0);
    h64 = imported;
    CHECK(rock3a_bo_call_scalar(cpu, MALUM_RELEASE_BUFFER, &h64, 1, NULL, NULL) == 0);
    CHECK(cf_released == 1 && unmapped == 1 && !mfcpu_mem_host(imported, 0, 1, NULL));

    /* a no-copy buffer's memory: registered in place, never unmapped by us; unaligned memory is refused */
    static _Alignas(16384) uint8_t app_memory[2 * 16384];
    unsigned adopted = 0, adopted_va = 0, other = 0, other_va = 0;
    CHECK(!rock3a_bo_adopt(app_memory + 64, 4096, &adopted, &adopted_va) && !adopted);
    CHECK(!rock3a_bo_adopt(app_memory, 0, &adopted, &adopted_va) && !rock3a_bo_adopt(NULL, 64, &adopted, &adopted_va));
    CHECK(rock3a_bo_adopt(app_memory, 20000, &adopted, &adopted_va) && adopted && adopted_va);
    app_memory[19999] = 0x7e;
    CHECK(mfcpu_mem_host(adopted, 19999, 1, &avail) == app_memory + 19999 && avail == 1);
    CHECK(!mfcpu_mem_host(adopted, 20000, 1, NULL));
    CHECK(rock3a_bo_map(cpu, adopted, 0, &addr, &size, 0) == 0 && addr == (uint64_t)(uintptr_t)app_memory);
    CHECK(rock3a_bo_adopt(app_memory, 20000, &other, &other_va) && other != adopted); /* a second buffer on it */
    const int unmapped_before = unmapped;
    rock3a_bo_disown(adopted, app_memory + 16384); /* not this handle's memory: ignored */
    CHECK(mfcpu_mem_host(adopted, 0, 1, NULL));
    in = 4096;
    n = 3;
    CHECK(rock3a_bo_call_scalar(cpu, MALUM_CREATE_BUFFER, &in, 1, out, &n) == 0);
    rock3a_bo_disown((unsigned)out[0], app_memory); /* a buffer of ours is not an adoption: ignored */
    CHECK(mfcpu_mem_host((uint32_t)out[0], 0, 1, NULL));
    h64 = out[0];
    CHECK(rock3a_bo_call_scalar(cpu, MALUM_RELEASE_BUFFER, &h64, 1, NULL, NULL) == 0);
    rock3a_bo_disown(adopted, app_memory);
    CHECK(!mfcpu_mem_host(adopted, 0, 1, NULL) && mfcpu_mem_host(other, 0, 1, NULL));
    rock3a_bo_disown(adopted, app_memory); /* twice: ignored */
    rock3a_bo_disown(other, app_memory);
    CHECK(unmapped == unmapped_before + 1 && app_memory[19999] == 0x7e); /* only our own buffer was unmapped */

    /* invalid sizes */
    in = 0;
    CHECK(rock3a_bo_call_scalar(cpu, MALUM_CREATE_BUFFER, &in, 1, out, &n) != 0);
    in = 1ull << 32;
    CHECK(rock3a_bo_call_scalar(cpu, MALUM_CREATE_BUFFER, &in, 1, out, &n) != 0);

    /* no CPU equivalent: refused (kIOReturnUnsupported), logged once per request */
    n = 5;
    CHECK(rock3a_bo_call_scalar(cpu, MALUM_FRAMEBUFFER_INFO, NULL, 0, out, &n) == (int)0xe00002c7 && n == 0);
    CHECK(rock3a_bo_call_scalar(cpu, MALUM_FRAMEBUFFER_INFO, NULL, 0, out, &n) == (int)0xe00002c7);
    CHECK(rock3a_bo_map(cpu, MALUM_FB_PRIMARY, 0, &addr, &size, 1) != 0);
    char job[64] = {0};
    size_t none = 0;
    CHECK(rock3a_bo_call_method(cpu, MALUM_SUBMIT_TFU, NULL, 0, job, sizeof job, NULL, NULL, NULL, &none) ==
          (int)0xe00002c7);
    CHECK(rock3a_bo_call_struct(cpu, MALUM_SUBMIT_CL, job, sizeof job, NULL, NULL) == (int)0xe00002c7);
    CHECK(logged == 3);

    /* the scalar form of CallMethod still allocates */
    in = 4096;
    n = 3;
    CHECK(rock3a_bo_call_method(cpu, MALUM_CREATE_BUFFER, &in, 1, NULL, 0, out, &n, NULL, NULL) == 0 && out[0]);

    /* any other connection goes to IOKit */
    CHECK(rock3a_bo_call_scalar(0x1503, MALUM_CREATE_BUFFER, &in, 1, out, &n) == 0x1234);
    CHECK(rock3a_bo_call_method(0x1503, 4, NULL, 0, NULL, 0, NULL, NULL, NULL, NULL) == 0x1234);
    CHECK(rock3a_bo_call_struct(0x1503, 4, NULL, 0, NULL, NULL) == 0x1234);
    CHECK(rock3a_bo_map(0x1503, 1, 0, &addr, &size, 0) == 0x1234);
    CHECK(rock3a_bo_unmap(0x1503, 1, 0, 0) == 0x1234);
    CHECK(forwarded == 5);

    if (failures) return 1;
    printf("ALL PASS\n");
    return 0;
}
