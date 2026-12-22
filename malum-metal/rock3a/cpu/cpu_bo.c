/* cpu_bo.c - V3D user-client buffer requests in user space for the ROCK 3A CPU renderer (see
 * cpu_bo.h). Built into MalumRock3aMetal.bundle (freestanding, like the rest of the plug-in). */
#include <stddef.h>
#include <stdint.h>

#include "cpu_bo.h"
#include "mfcpu_mem.h"
#include "../../../malum-kext/v3d_jobs.h"

/* cpu_bo.h renames the plug-in's calls; here the names are IOKit's own again. */
#undef IOConnectCallScalarMethod
#undef IOConnectCallMethod
#undef IOConnectCallStructMethod
#undef IOConnectMapMemory64
#undef IOConnectUnmapMemory64

typedef int kern_return_t;
typedef uint32_t mach_port_t;
typedef uint64_t mach_vm_address_t;
typedef uint64_t mach_vm_size_t;

extern kern_return_t IOConnectCallMethod(mach_port_t conn, uint32_t sel, const uint64_t *in, uint32_t inCnt,
                                         const void *inStruct, size_t inStructCnt, uint64_t *out,
                                         uint32_t *outCnt, void *outStruct, size_t *outStructCnt);
extern kern_return_t IOConnectCallStructMethod(mach_port_t conn, uint32_t sel, const void *inStruct,
                                               size_t inStructCnt, void *outStruct, size_t *outStructCnt);
extern kern_return_t IOConnectCallScalarMethod(mach_port_t conn, uint32_t sel, const uint64_t *in,
                                               uint32_t inCnt, uint64_t *out, uint32_t *outCnt);
extern kern_return_t IOConnectMapMemory64(mach_port_t conn, uint32_t memType, mach_port_t task,
                                          mach_vm_address_t *addr, mach_vm_size_t *sz, uint32_t opts);
extern kern_return_t IOConnectUnmapMemory64(mach_port_t conn, uint32_t memType, mach_port_t intoTask,
                                            mach_vm_address_t atAddress);
extern void *IOSurfaceLookup(uint32_t surfaceID);
extern void *IOSurfaceGetBaseAddress(void *surface);
extern size_t IOSurfaceGetAllocSize(void *surface);
extern void CFRelease(void *cf);
extern void *mmap(void *addr, size_t len, int prot, int flags, int fd, long long offset);
extern int munmap(void *addr, size_t len);
extern void *realloc(void *p, size_t n);
extern void *memset(void *dst, int c, size_t n);
extern void os_unfair_lock_lock(void *lock);
extern void os_unfair_lock_unlock(void *lock);
extern void mfws_log(const char *fmt, ...);

kern_return_t rock3a_bo_call_method(mach_port_t conn, uint32_t sel, const uint64_t *in, uint32_t inCnt,
                                    const void *inStruct, size_t inStructCnt, uint64_t *out, uint32_t *outCnt,
                                    void *outStruct, size_t *outStructCnt);
kern_return_t rock3a_bo_call_struct(mach_port_t conn, uint32_t sel, const void *inStruct, size_t inStructCnt,
                                    void *outStruct, size_t *outStructCnt);
kern_return_t rock3a_bo_call_scalar(mach_port_t conn, uint32_t sel, const uint64_t *in, uint32_t inCnt,
                                    uint64_t *out, uint32_t *outCnt);
kern_return_t rock3a_bo_map(mach_port_t conn, uint32_t memType, mach_port_t task, mach_vm_address_t *addr,
                            mach_vm_size_t *sz, uint32_t opts);
kern_return_t rock3a_bo_unmap(mach_port_t conn, uint32_t memType, mach_port_t intoTask,
                              mach_vm_address_t atAddress);

enum {
    kSuccess = 0,
    kNoMemory = (int)0xe00002bd,
    kBadArgument = (int)0xe00002c2,
    kUnsupported = (int)0xe00002c7,
    kProtReadWrite = 3,
    kMapPrivateAnon = 0x0002 | 0x1000,
    kPage = 16384,
};
#define MAX_BYTES (1ull << 31) /* the registry's limit per object */

/* What a handle stands for: memory this file mapped, an imported IOSurface it holds, or a no-copy buffer's
 * memory it only registered (adopted). */
struct slot {
    uint8_t *host;
    uint64_t length;
    void *surface;
    int adopted;
};
static struct slot *slots;
static uint32_t slot_cap;
static uint32_t lock; /* os_unfair_lock */
static uint32_t unsupported_logged;

static int keep(uint32_t handle, struct slot s) { /* locked */
    if (handle >= slot_cap) {
        uint32_t cap = slot_cap ? slot_cap : 1024;
        while (cap <= handle) cap *= 2;
        struct slot *n = realloc(slots, (size_t)cap * sizeof(*n));
        if (!n) return 0;
        memset(n + slot_cap, 0, (size_t)(cap - slot_cap) * sizeof(*n));
        slots = n;
        slot_cap = cap;
    }
    slots[handle] = s;
    return 1;
}

static struct slot find(uint32_t handle) {
    struct slot s = {0};
    os_unfair_lock_lock(&lock);
    if (handle && handle < slot_cap) s = slots[handle];
    os_unfair_lock_unlock(&lock);
    return s;
}

static void reply(uint64_t *out, uint32_t *outCnt, uint32_t handle, uint32_t va, uint64_t length) {
    const uint64_t values[3] = {handle, va, length};
    if (!out || !outCnt) return;
    const uint32_t n = *outCnt < 3 ? *outCnt : 3;
    for (uint32_t i = 0; i < n; ++i) out[i] = values[i];
    *outCnt = n;
}

/* Register 'host' and remember it; 0 when the registry or the table is full. */
static uint32_t publish(struct slot s, uint32_t *va) {
    const uint32_t handle = mfcpu_mem_register(s.host, s.length, va);
    if (!handle) return 0;
    os_unfair_lock_lock(&lock);
    const int kept = keep(handle, s);
    os_unfair_lock_unlock(&lock);
    if (!kept) mfcpu_mem_unregister(handle);
    return kept ? handle : 0;
}

static kern_return_t create(uint64_t bytes, uint64_t *out, uint32_t *outCnt) {
    if (!bytes || bytes > MAX_BYTES) return kBadArgument;
    const uint64_t length = (bytes + kPage - 1) & ~(uint64_t)(kPage - 1);
    /* zero-filled like the kernel's buffers; pages arrive on first touch */
    uint8_t *host = mmap(NULL, (size_t)length, kProtReadWrite, kMapPrivateAnon, -1, 0);
    if (host == (uint8_t *)-1 || !host) return kNoMemory;
    uint32_t va = 0;
    const uint32_t handle = publish((struct slot){host, length, NULL, 0}, &va);
    if (!handle) {
        munmap(host, (size_t)length);
        return kNoMemory;
    }
    reply(out, outCnt, handle, va, length);
    return kSuccess;
}

static kern_return_t import(uint64_t surface_id, uint64_t *out, uint32_t *outCnt) {
    if (!surface_id || surface_id > UINT32_MAX) return kBadArgument;
    void *surface = IOSurfaceLookup((uint32_t)surface_id); /* +1, held until RELEASE_BUFFER */
    if (!surface) return kBadArgument;
    uint8_t *host = IOSurfaceGetBaseAddress(surface);
    const uint64_t length = IOSurfaceGetAllocSize(surface);
    uint32_t va = 0, handle = 0;
    if (host && length && length <= MAX_BYTES) handle = publish((struct slot){host, length, surface, 0}, &va);
    if (!handle) {
        CFRelease(surface);
        return kNoMemory;
    }
    reply(out, outCnt, handle, va, length);
    return kSuccess;
}

static kern_return_t release(uint64_t handle) {
    if (!handle || handle > UINT32_MAX) return kBadArgument;
    struct slot s = {0};
    os_unfair_lock_lock(&lock);
    if (handle < slot_cap) {
        s = slots[handle];
        slots[handle] = (struct slot){0};
    }
    os_unfair_lock_unlock(&lock);
    if (!s.host) return kBadArgument;
    mfcpu_mem_unregister((uint32_t)handle);
    if (s.surface)
        CFRelease(s.surface);
    else if (!s.adopted)
        munmap(s.host, (size_t)s.length);
    return kSuccess;
}

int rock3a_bo_adopt(void *host, unsigned long length, unsigned *handle, unsigned *va) {
    if (!host || ((uintptr_t)host & (kPage - 1)) || !length || length > MAX_BYTES) return 0;
    uint32_t at = 0;
    const uint32_t h = publish((struct slot){host, length, NULL, 1}, &at);
    if (!h) return 0;
    *handle = h;
    *va = at;
    return 1;
}

void rock3a_bo_disown(unsigned handle, const void *host) {
    const struct slot s = find(handle);
    if (s.adopted && s.host == host) release(handle);
}

static kern_return_t unsupported(uint32_t sel) {
    const uint32_t bit = sel < 32 ? 1u << sel : 1u << 31;
    if (!(__atomic_fetch_or(&unsupported_logged, bit, __ATOMIC_RELAXED) & bit))
        mfws_log("CPU: V3D user-client request %u has no CPU equivalent (ROCK 3A CPU renderer)", sel);
    return kUnsupported;
}

kern_return_t rock3a_bo_call_scalar(mach_port_t conn, uint32_t sel, const uint64_t *in, uint32_t inCnt,
                                    uint64_t *out, uint32_t *outCnt) {
    if (conn != MALUM_ROCK3A_CPU_CONN) return IOConnectCallScalarMethod(conn, sel, in, inCnt, out, outCnt);
    const uint64_t arg = in && inCnt ? in[0] : 0;
    switch (sel) {
    case MALUM_CREATE_BUFFER:
        return create(arg, out, outCnt);
    case MALUM_IMPORT_SURFACE:
        return import(arg, out, outCnt);
    case MALUM_RELEASE_BUFFER:
        return release(arg);
    case MALUM_SYNC_BUFFER: /* the CPU writes and reads the same cache-coherent memory */
        return arg <= UINT32_MAX && find((uint32_t)arg).host ? kSuccess : kBadArgument;
    default:
        if (outCnt) *outCnt = 0;
        return unsupported(sel);
    }
}

kern_return_t rock3a_bo_call_method(mach_port_t conn, uint32_t sel, const uint64_t *in, uint32_t inCnt,
                                    const void *inStruct, size_t inStructCnt, uint64_t *out, uint32_t *outCnt,
                                    void *outStruct, size_t *outStructCnt) {
    if (conn != MALUM_ROCK3A_CPU_CONN)
        return IOConnectCallMethod(conn, sel, in, inCnt, inStruct, inStructCnt, out, outCnt, outStruct,
                                   outStructCnt);
    if (!inStructCnt && !(outStructCnt && *outStructCnt)) return rock3a_bo_call_scalar(conn, sel, in, inCnt, out, outCnt);
    if (outCnt) *outCnt = 0;
    if (outStructCnt) *outStructCnt = 0;
    return unsupported(sel); /* every struct request is a V3D job */
}

kern_return_t rock3a_bo_call_struct(mach_port_t conn, uint32_t sel, const void *inStruct, size_t inStructCnt,
                                    void *outStruct, size_t *outStructCnt) {
    if (conn != MALUM_ROCK3A_CPU_CONN)
        return IOConnectCallStructMethod(conn, sel, inStruct, inStructCnt, outStruct, outStructCnt);
    if (outStructCnt) *outStructCnt = 0;
    return unsupported(sel);
}

kern_return_t rock3a_bo_map(mach_port_t conn, uint32_t memType, mach_port_t task, mach_vm_address_t *addr,
                            mach_vm_size_t *sz, uint32_t opts) {
    if (conn != MALUM_ROCK3A_CPU_CONN) return IOConnectMapMemory64(conn, memType, task, addr, sz, opts);
    /* a buffer's one mapping is its host memory (display planes have no handle here) */
    const struct slot s = find(memType);
    if (!s.host || !addr || !sz) return kBadArgument;
    *addr = (mach_vm_address_t)(uintptr_t)s.host;
    *sz = s.length;
    return kSuccess;
}

kern_return_t rock3a_bo_unmap(mach_port_t conn, uint32_t memType, mach_port_t intoTask,
                              mach_vm_address_t atAddress) {
    if (conn != MALUM_ROCK3A_CPU_CONN) return IOConnectUnmapMemory64(conn, memType, intoTask, atAddress);
    return kSuccess; /* the memory goes with RELEASE_BUFFER */
}
