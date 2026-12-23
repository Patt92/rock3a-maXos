/* mfmali_dev.c - see mfmali_dev.h. */
#include "mfmali_dev.h"

#include "mfcpu_mem.h"
#include "mfcpu_render.h"

#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef int kern_return_t;
typedef uint32_t mach_port_t;
extern mach_port_t mach_task_self_;
extern void *IOServiceNameMatching(const char *name);
extern mach_port_t IOServiceGetMatchingService(mach_port_t main_port, void *matching);
extern kern_return_t IOServiceOpen(mach_port_t service, mach_port_t task, uint32_t type, mach_port_t *connect);
extern kern_return_t IOConnectCallMethod(mach_port_t conn, uint32_t sel, const uint64_t *in, uint32_t in_count,
                                         const void *in_struct, size_t in_struct_bytes, uint64_t *out,
                                         uint32_t *out_count, void *out_struct, size_t *out_struct_bytes);
extern kern_return_t IOConnectCallScalarMethod(mach_port_t conn, uint32_t sel, const uint64_t *in, uint32_t in_count,
                                               uint64_t *out, uint32_t *out_count);
extern kern_return_t IOObjectRelease(mach_port_t object);
extern void *mmap(void *addr, size_t len, int prot, int flags, int fd, long long offset);
extern int access(const char *path, int mode);
extern int open(const char *path, int flags, ...);
extern long read(int fd, void *buf, unsigned long n);
extern int close(int fd);

enum {
    kSelImport = 10,
    kSelRelease = 8,
    kSelRun = 11,
    kGpuPage = 4096,
    kMaxImports = 192,               /* the kernel holds 256 buffers per system */
    kMaxImportBytes = 64u << 20,     /* the kernel's limit per buffer */
    kShaderBytes = 4u << 20,
    kPassBytes = 8u << 20,
    kHeapBytes = 4u << 20,           /* the tiler needs at least 2 MiB (M7) */
    kStackBytes = MFMALI_STACK_THREADS * MFMALI_STACK_MAX_PER_THREAD,
};

struct import {
    uint32_t object; /* mfcpu_mem handle, 0 = free */
    const uint8_t *host;
    uint64_t bytes, va;
    uint32_t handle, serial;
};

static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;
static pthread_once_t once = PTHREAD_ONCE_INIT;
static mach_port_t conn;
static bool ready;
static char knobs[16]; /* the letters of /private/tmp/malum_mali_knobs, see read_knobs */
static bool read_knobs(bool first);
static struct mfmali_region shaders, pass, heap, stack;
static struct import imports[kMaxImports];
/* Objects the kernel refused with every other import evicted: not tried again (each try would evict
 * everything once more) until the object is forgotten. */
static struct {
    uint32_t object;
    const uint8_t *host;
    uint64_t bytes;
} refused[16];
static unsigned refused_next;

void mfmali_lock(void) {
    pthread_mutex_lock(&lock);
}
void mfmali_unlock(void) {
    pthread_mutex_unlock(&lock);
}

void mfmali_cache_flush(const void *p, size_t bytes) {
    uintptr_t a = (uintptr_t)p & ~(uintptr_t)63;
    const uintptr_t end = (uintptr_t)p + bytes;
    __asm__ volatile("dsb sy" ::: "memory");
    for (; a < end; a += 64) __asm__ volatile("dc civac, %0" ::"r"(a) : "memory");
    __asm__ volatile("dsb sy" ::: "memory");
}

/* Writable for the GPU if the kernel can wire the memory for writing, else read-only: a no-copy buffer may
 * sit on memory this process cannot write (WindowServer's wallpaper). A target on such memory faults in
 * the GPU and its pass fails like any other. */
static bool import_range(const void *host, uint64_t bytes, uint64_t *va, uint32_t *handle) {
    for (uint64_t writable = 1;; writable = 0) {
        const uint64_t in[3] = {(uint64_t)(uintptr_t)host, bytes, writable};
        uint64_t out[3] = {0};
        uint32_t n = 3;
        if (IOConnectCallMethod(conn, kSelImport, in, 3, NULL, 0, out, &n, NULL, NULL) == 0 && n == 3) {
            *handle = (uint32_t)out[0];
            *va = out[1];
            return true;
        }
        if (!writable) return false;
    }
}

static void release(uint32_t handle) {
    const uint64_t in = handle;
    if (IOConnectCallScalarMethod(conn, kSelRelease, &in, 1, NULL, NULL) != 0)
        mfcpu_log("GPU: releasing buffer %u failed", handle);
}

static bool region_init(struct mfmali_region *r, uint32_t bytes) {
    void *host = mmap(NULL, bytes, 3 /* read+write */, 0x1002 /* private, anonymous */, -1, 0);
    if (host == (void *)-1 || !host) return false;
    memset(host, 0, bytes);
    mfmali_cache_flush(host, bytes); /* the zeroes are in DRAM before the GPU reads the region */
    r->host = host;
    r->bytes = bytes;
    return import_range(host, bytes, &r->va, &r->handle);
}

static void open_device(void) {
    /* Experimental: on only for MALUM_MALI=1 or while /private/tmp/malum_mali_on exists (/private/tmp is
     * emptied at boot, so a GPU problem cannot outlive a reboot); /private/var/db/malum_mali_off wins. */
    const char *env = getenv("MALUM_MALI");
    const bool on = (env && env[0] == '1') || (!env && access("/private/tmp/malum_mali_on", 0) == 0);
    if (!on || access("/private/var/db/malum_mali_off", 0) == 0) {
        mfcpu_log("CPU: Mali GPU path off (MALUM_MALI=1 or /private/tmp/malum_mali_on turns it on)");
        return;
    }
    const mach_port_t service = IOServiceGetMatchingService(0, IOServiceNameMatching("MalumRock3aMali"));
    if (!service) {
        mfcpu_log("CPU: no MalumRock3aMali service (boot argument rock3a_mali=1?), drawing on the CPU");
        return;
    }
    const kern_return_t rc = IOServiceOpen(service, mach_task_self_, 0, &conn);
    IOObjectRelease(service);
    if (rc != 0) {
        mfcpu_log("CPU: MalumRock3aMali refused this process (0x%08x), drawing on the CPU", (unsigned)rc);
        conn = 0;
        return;
    }
    /* diagnostics only: letters in /private/tmp/malum_mali_knobs (mfmali_dev.h), re-read when it changes */
    if (read_knobs(true)) mfcpu_log("GPU: diagnostic knobs '%s'", knobs);
    /* before the first compile: Mesa reads BIFROST_MESA_DEBUG once */
    if (strchr(knobs, 'M')) setenv("BIFROST_MESA_DEBUG", "nopreload", 1);
    ready = region_init(&shaders, kShaderBytes) && region_init(&pass, kPassBytes) && region_init(&heap, kHeapBytes) &&
            region_init(&stack, kStackBytes);
    mfcpu_log("%s", ready ? "GPU: Mali-G52 render path ready" : "CPU: Mali regions could not be imported");
}

/* The letters of /private/tmp/malum_mali_knobs into `knobs`, true when they differ from what was read before.
 * The GPU's threads read `knobs`; the diagnostic ones write it; a letter is a character. */
static bool read_knobs(bool first) {
    char next[sizeof(knobs)];
    const int kfd = open("/private/tmp/malum_mali_knobs", 0);
    const long n = kfd >= 0 ? read(kfd, next, sizeof(next) - 1) : -1;
    if (kfd >= 0) close(kfd);
    next[n > 0 ? n : 0] = 0;
    if (!first && !strcmp(next, knobs)) return false;
    memcpy(knobs, next, sizeof(knobs));
    return true;
}

bool mfmali_knob(char c) {
    if (read_knobs(false)) mfcpu_log("GPU: diagnostic knobs '%s'", knobs);
    return strchr(knobs, c) != NULL;
}

bool mfmali_dev_ready(void) {
    pthread_once(&once, open_device);
    return ready;
}

struct mfmali_region *mfmali_shader_region(void) {
    return &shaders;
}
struct mfmali_region *mfmali_pass_region(void) {
    return &pass;
}
uint64_t mfmali_heap_va(uint32_t *bytes) {
    *bytes = heap.bytes;
    return heap.va;
}
uint64_t mfmali_stack_va(void) {
    return stack.va;
}

void *mfmali_region_alloc(struct mfmali_region *r, uint32_t bytes, uint32_t align, uint64_t *va) {
    const uint32_t at = (r->used + align - 1u) & ~(align - 1u);
    if (at > r->bytes || bytes > r->bytes - at) return NULL;
    r->used = at + bytes;
    *va = r->va + at;
    return r->host + at;
}

static void drop(struct import *im) {
    release(im->handle);
    memset(im, 0, sizeof(*im));
}

/* The least recently used import not used by the current pass. */
static struct import *victim(uint32_t serial) {
    struct import *best = NULL;
    for (unsigned i = 0; i < kMaxImports; ++i)
        if (imports[i].object && imports[i].serial != serial && (!best || imports[i].serial < best->serial))
            best = &imports[i];
    return best;
}

uint64_t mfmali_object_va(uint32_t object, uint64_t offset, uint64_t need, uint32_t serial, char *err,
                          size_t err_size) {
    uint64_t avail = 0;
    const uint8_t *at = mfcpu_mem_host(object, offset, need, &avail);
    const uint8_t *base = at ? at - offset : NULL;
    if (!base) {
        snprintf(err, err_size, "GPU: object %u has no %llu bytes at %llu", object, (unsigned long long)need,
                 (unsigned long long)offset);
        return 0;
    }
    const uint64_t bytes = (offset + avail + kGpuPage - 1u) & ~(uint64_t)(kGpuPage - 1u);
    struct import *slot = NULL;
    for (unsigned i = 0; i < kMaxImports; ++i)
        if (imports[i].object == object && imports[i].host == base && imports[i].bytes == bytes) {
            imports[i].serial = serial;
            return imports[i].va + offset;
        }
    bool known_refused = false;
    for (unsigned i = 0; i < sizeof(refused) / sizeof(refused[0]); ++i)
        known_refused |= refused[i].object == object && refused[i].host == base && refused[i].bytes == bytes;
    if (((uintptr_t)base & (kGpuPage - 1u)) || bytes > kMaxImportBytes || known_refused) {
        snprintf(err, err_size, "GPU: object %u (%llu bytes) cannot be imported", object, (unsigned long long)bytes);
        return 0;
    }
    for (unsigned i = 0; i < kMaxImports && !slot; ++i)
        if (!imports[i].object) slot = &imports[i];
    for (;;) {
        if (slot) {
            uint64_t va = 0;
            uint32_t handle = 0;
            if (import_range(base, bytes, &va, &handle)) {
                *slot = (struct import){object, base, bytes, va, handle, serial};
                return va + offset;
            }
        }
        /* No slot or no GPU address space left: evict and try again. */
        struct import *old = victim(serial);
        if (!old) break;
        drop(old);
        if (!slot) slot = old;
    }
    refused[refused_next].object = object;
    refused[refused_next].host = base;
    refused[refused_next].bytes = bytes;
    refused_next = (refused_next + 1u) % (sizeof(refused) / sizeof(refused[0]));
    snprintf(err, err_size, "GPU: no GPU address space for object %u (%llu bytes)", object, (unsigned long long)bytes);
    return 0;
}

void mfmali_dev_forget(uint32_t object) {
    if (!object || !ready) return;
    pthread_mutex_lock(&lock);
    for (unsigned i = 0; i < kMaxImports; ++i)
        if (imports[i].object == object) drop(&imports[i]);
    for (unsigned i = 0; i < sizeof(refused) / sizeof(refused[0]); ++i)
        if (refused[i].object == object) refused[i].object = 0;
    pthread_mutex_unlock(&lock);
}

bool mfmali_run(uint64_t head_va, uint32_t *exception, uint32_t *fault, uint64_t *fault_va) {
    uint64_t out[15] = {0};
    uint32_t n = 15;
    const kern_return_t rc = IOConnectCallMethod(conn, kSelRun, &head_va, 1, NULL, 0, out, &n, NULL, NULL);
    *exception = (uint32_t)out[5];
    *fault = (uint32_t)out[9];
    *fault_va = out[10];
    const bool ok = rc == 0 && n == 15 && out[1];
    static uint32_t logged;
    if (!ok && logged++ < 16) /* faults that are no MMU page fault: GPU_IRQ_RAWSTAT, GPU_FAULTSTATUS/ADDRESS */
        mfcpu_log("GPU: chain 0x%llx: exception 0x%llx, JS_STATUS 0x%llx, MMU_RAWSTAT 0x%llx, GPU_IRQ_RAWSTAT 0x%llx, "
                  "GPU_FAULTSTATUS 0x%llx at 0x%llx, AS1 FAULTSTATUS 0x%llx", (unsigned long long)head_va,
                  (unsigned long long)out[5], (unsigned long long)out[6], (unsigned long long)out[8],
                  (unsigned long long)out[11], (unsigned long long)out[12], (unsigned long long)out[13],
                  (unsigned long long)out[14]);
    return ok;
}
