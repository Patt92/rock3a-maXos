// Root-only driver for MalumRock3aMali (malum-kext/rock3a/gpu_mali_client_rk3568.cpp).
// Usage: rock3a-mali status | step | slow | dump | run [N] | m3 FILE | m4 FILE | m10 FILE. Prints before each call so
// a reset still shows the stage.
// `run N` repeats all five stages N times (default 1) and stops at the first failure.
// `m3 FILE` uploads an image (malum-metal/rock3a/mali/mali_image.h) to the AS0 pool, runs it, compares.
// `m4 FILE [HEXOFF HEXLEN]` puts the image into an IOSurface of this process, imports it into AS1, relocates, runs,
// prints every job's header status, optionally dumps HEXLEN bytes at image offset HEXOFF, and compares.
// `m10 FILE [HEXOFF HEXLEN]` does the same with anonymous memory of this process (import selector 10) and light
// chains (selector 11): this tool cleans and invalidates the CPU caches itself, as the Metal plug-in will.
#include "rock3a-darwin.h"

extern int open(const char *, int, ...);
extern long read(int, void *, unsigned long);
extern int close(int);
extern void *mmap(void *, size_t, int, int, int, long long);
extern int munmap(void *, size_t);

/* Clean and invalidate [p, p + bytes) to the point of coherency from EL0 (SCTLR_EL1.UCI). macOS's
 * sys_dcache_flush is not enough here: with it the 3-page m3 image ended in DATA_INVALID (descriptors
 * still only in the CPU cache), with this loop it passes 20 of 20 runs. */
static void dcache_clean_inv(const void *p, size_t bytes) {
    uintptr_t a = (uintptr_t)p & ~(uintptr_t)63;
    const uintptr_t end = (uintptr_t)p + bytes;
    __asm__ volatile("dsb sy" ::: "memory");
    for (; a < end; a += 64) __asm__ volatile("dc civac, %0" ::"r"(a) : "memory");
    __asm__ volatile("dsb sy" ::: "memory");
}

static const char *const kOutcome[] = {"ok", "slot busy", "AS stuck", "timeout", "job error", "wrong value", "MMU fault"};
static const char *const kStage[] = {"-", "allocate pages + build", "map AS0", "submit job", "unmap AS0", "free pages"};

static int call(io_connect_t c, uint32_t selector, uint64_t *out, uint32_t count) {
    uint32_t n = count;
    const kern_return_t rc = IOConnectCallScalarMethod(c, selector, 0, 0, out, &n);
    if (rc != KERN_SUCCESS || n != count) {
        fprintf(stderr, "FAIL selector %u: 0x%08x (%u values)\n", selector, (unsigned)rc, n);
        return 1;
    }
    return 0;
}

static unsigned divider_of(uint64_t clksel6) {
    return (unsigned)(clksel6 & 0xfu) + 1u;
}

static int step(io_connect_t c) {
    uint64_t v[11] = {0};
    if (call(c, 1, v, 11)) return 1;
    printf("GPU: stage %llu %s, pages=0x%llx\n", v[0], v[1] ? "ok" : "FAILED", v[2]);
    if (v[0] == 3)
        printf("GPU: job %s value=0x%08llx exception=0x%08llx JS_STATUS=0x%llx JOB_RAWSTAT=0x%llx "
               "MMU_RAWSTAT=0x%llx AS0 fault=0x%llx at 0x%llx\n",
               v[3] < 7 ? kOutcome[v[3]] : "?", v[4], v[5], v[6], v[7], v[8], v[9], v[10]);
    return !v[1];
}

static int status(io_connect_t c, uint64_t *next) {
    uint64_t v[4] = {0};
    if (call(c, 0, v, 4)) return 1;
    printf("GPU: powered=%llu GPU_ID=0x%08llx CLKSEL_CON6=0x%08llx (parent %llu, divider %u) next stage %llu (%s)\n",
           v[0], v[1], v[2], (v[2] >> 6) & 3u, divider_of(v[2]), v[3], v[3] < 6 ? kStage[v[3]] : "?");
    *next = v[3];
    return 0;
}

enum { kPage = 4096, kPoolPages = 16, kImagePages = 64, kMaxRelocs = 48 };
struct MaliImage { /* malum-metal/rock3a/mali/mali_image.h, format 7 */
    char magic[8];
    uint64_t base_va;
    uint32_t pages, zero_pages, head_offset, head2_offset, out_offset, out_bytes, relocs;
    uint32_t reloc[kMaxRelocs];
};
static uint8_t image_pages[kImagePages][kPage], expected[kImagePages * kPage], result[kPoolPages * kPage];

static int read_all(int fd, void *buf, unsigned long len) {
    for (uint8_t *p = buf; len;) {
        const long n = read(fd, p, len);
        if (n <= 0) return 1;
        p += n;
        len -= (unsigned long)n;
    }
    return 0;
}

static int load_image(const char *path, struct MaliImage *f) {
    const int fd = open(path, 0 /* O_RDONLY */);
    int bad = fd < 0 || read_all(fd, f, sizeof(*f)) || memcmp(f->magic, "MALIIM\0\7", 8) || f->zero_pages > 4096u || !f->pages ||
              f->pages > kImagePages || f->head_offset > f->pages * kPage - 32u || (f->head_offset & 63u) ||
              f->head2_offset > f->pages * kPage - 32u || (f->head2_offset & 63u) ||
              !f->out_bytes || f->out_offset > f->pages * kPage || f->out_bytes > f->pages * kPage - f->out_offset ||
              f->relocs > kMaxRelocs || read_all(fd, image_pages, (unsigned long)f->pages * kPage) ||
              read_all(fd, expected, f->out_bytes);
    for (uint32_t i = 0; !bad && i < f->relocs; ++i) bad = (f->reloc[i] & 7u) || f->reloc[i] > f->pages * kPage - 8u;
    if (fd >= 0) close(fd);
    if (bad) fprintf(stderr, "FAIL: %s is not a valid image (format 7)\n", path);
    return bad;
}

/* Bytes of `out` that differ from the expected output; prints the first few. */
static unsigned compare(const uint8_t *out, const struct MaliImage *f) {
    unsigned wrong = 0;
    for (uint32_t i = 0; i < f->out_bytes; ++i)
        if (out[i] != expected[i] && wrong++ < 6)
            printf("GPU: byte +0x%x = 0x%02x, expected 0x%02x\n", f->out_offset + i, out[i], expected[i]);
    return wrong;
}

static void print_chain(const uint64_t *v, const char *as) {
    printf("GPU: chain %s exception=0x%08llx JS_STATUS=0x%llx JOB_RAWSTAT=0x%llx MMU_RAWSTAT=0x%llx %s fault=0x%llx "
           "at 0x%llx\n", v[3] < 7 ? kOutcome[v[3]] : "?", v[5], v[6], v[7], v[8], as, v[9], v[10]);
}

static int m3(io_connect_t c, uint64_t next, const char *path) {
    struct MaliImage f;
    if (load_image(path, &f)) return 1;
    if (f.base_va != 0x01000000ull || f.pages + f.zero_pages > kPoolPages) {
        fprintf(stderr, "FAIL: image not linked for the AS0 pool or larger than its %u pages\n", kPoolPages);
        return 1;
    }
    if (next == 1) {
        printf("GPU: allocating the pool (stage 1) ...\n");
        if (step(c)) return 1;
    } else if (next != 2) {
        fprintf(stderr, "FAIL: pool busy (next stage %llu); finish the M2 sequence with step\n", next);
        return 1;
    }
    for (uint32_t p = 0; p < f.pages; ++p) {
        const uint64_t page = p;
        if (IOConnectCallMethod(c, 4, &page, 1, image_pages[p], kPage, 0, 0, 0, 0) != KERN_SUCCESS) {
            fprintf(stderr, "FAIL: upload page %u\n", p);
            return 1;
        }
    }
    printf("GPU: %u pages uploaded\n", f.pages);
    uint64_t v[11] = {0};
    const uint32_t heads[2] = {f.head_offset, f.head2_offset};
    for (unsigned i = 0; i < 2 && (i == 0 || heads[i]); ++i) {
        uint32_t n = 11;
        const uint64_t head = heads[i];
        const kern_return_t rc = IOConnectCallMethod(c, 5, &head, 1, 0, 0, v, &n, 0, 0);
        if (rc != KERN_SUCCESS || n != 11) {
            fprintf(stderr, "FAIL chain +0x%x: 0x%08x\n", heads[i], (unsigned)rc);
            return 1;
        }
        print_chain(v, "AS0");
        if (!v[1]) break;
    }
    for (uint32_t p = f.out_offset / kPage; p * kPage < f.out_offset + f.out_bytes; ++p) {
        const uint64_t page = p;
        size_t len = kPage;
        if (IOConnectCallMethod(c, 6, &page, 1, 0, 0, 0, 0, result + p * kPage, &len) != KERN_SUCCESS || len != kPage) {
            fprintf(stderr, "FAIL: read page %u\n", p);
            return 1;
        }
    }
    const unsigned wrong = compare(result + f.out_offset, &f);
    printf("GPU: M3 %s: %u of %u bytes as expected\n", !wrong && v[1] ? "ok" : "FAILED", f.out_bytes - wrong,
           f.out_bytes);
    return wrong || !v[1];
}

/* After a run: every job of the chain at `head` (offsets in the image, links are GPU VAs), as the GPU left
 * its header: type, exception status, first incomplete task, fault pointer. */
static void print_jobs(const uint8_t *img, uint32_t bytes, uint64_t va, uint32_t head) {
    for (unsigned n = 0; n < 16 && head <= bytes - 32u; ++n) {
        uint32_t w[8];
        memcpy(w, img + head, sizeof(w));
        const uint64_t fault = w[2] | (uint64_t)w[3] << 32, next = w[6] | (uint64_t)w[7] << 32;
        printf("GPU: job +0x%x type %u index %u: exception 0x%08x first incomplete task %u fault 0x%llx\n", head,
               (w[4] >> 1) & 0x7fu, w[4] >> 16, w[0], w[1], fault);
        if (!next || next < va || next - va > bytes - 32u) break;
        head = (uint32_t)(next - va);
    }
}

static void dump(const uint8_t *img, uint32_t bytes, uint32_t off, uint32_t len) {
    for (uint32_t i = 0; i < len && off + i < bytes; i += 16) {
        printf("GPU: +0x%05x:", off + i);
        for (uint32_t j = 0; j < 16 && i + j < len && off + i + j < bytes; j += 4) {
            uint32_t v;
            memcpy(&v, img + off + i + j, 4);
            printf(" %08x", v);
        }
        printf("\n");
    }
}

/* A plain memory surface: rows of one page (1024 BGRA pixels), `bytes` a multiple of the page size. */
static IOSurfaceRef make_buffer(uint32_t bytes) {
    const int32_t values[] = {kPage / 4, (int32_t)(bytes / kPage), 4, kPage, 0x42475241 /* BGRA */, (int32_t)bytes};
    const CFStringRef keys[] = {kIOSurfaceWidth,       kIOSurfaceHeight,      kIOSurfaceBytesPerElement,
                                kIOSurfaceBytesPerRow, kIOSurfacePixelFormat, kIOSurfaceAllocSize};
    CFMutableDictionaryRef props = CFDictionaryCreateMutable(0, 6, &kCFTypeDictionaryKeyCallBacks,
                                                             &kCFTypeDictionaryValueCallBacks);
    for (unsigned i = 0; props && i < 6; ++i) {
        CFNumberRef n = CFNumberCreate(0, kCFNumberSInt32Type, &values[i]);
        CFDictionarySetValue(props, keys[i], n);
        CFRelease(n);
    }
    IOSurfaceRef s = props ? IOSurfaceCreate(props) : 0;
    if (props) CFRelease(props);
    return s;
}

/* GPU-visible memory of this process: an IOSurface (M4) or anonymous pages (M10). */
struct Buffer {
    IOSurfaceRef surface;
    uint8_t *host;
    uint32_t bytes;
    uint64_t handle, va;
};

static int buffer_open(io_connect_t c, struct Buffer *b, uint32_t bytes, int plain) {
    uint64_t v[3] = {0};
    uint32_t n = 3;
    kern_return_t rc;
    b->bytes = bytes;
    if (plain) {
        b->host = mmap(0, bytes, 3 /* read+write */, 0x1002 /* private, anonymous */, -1, 0);
        if (b->host == (uint8_t *)-1) b->host = 0;
        if (!b->host) {
            fprintf(stderr, "FAIL: mmap of %u bytes\n", bytes);
            return 1;
        }
        const uint64_t in[3] = {(uint64_t)(uintptr_t)b->host, bytes, 1};
        rc = IOConnectCallMethod(c, 10, in, 3, 0, 0, v, &n, 0, 0);
    } else {
        b->surface = make_buffer(bytes);
        if (!b->surface || IOSurfaceGetAllocSize(b->surface) < bytes) {
            fprintf(stderr, "FAIL: IOSurface of %u bytes\n", bytes);
            return 1;
        }
        const uint64_t in[2] = {IOSurfaceGetID(b->surface), 1};
        rc = IOConnectCallMethod(c, 7, in, 2, 0, 0, v, &n, 0, 0);
    }
    if (rc != KERN_SUCCESS || n != 3) {
        fprintf(stderr, "FAIL import: 0x%08x\n", (unsigned)rc);
        return 1;
    }
    b->handle = v[0];
    b->va = v[1];
    printf("GPU: %s imported as handle %llu at GPU VA 0x%llx (%llu bytes)\n", plain ? "memory" : "surface", b->handle,
           b->va, v[2]);
    return 0;
}

static uint8_t *buffer_begin(struct Buffer *b, int read_only) {
    if (!b->surface) return b->host;
    IOSurfaceLock(b->surface, read_only ? 1u : 0u, 0);
    return (uint8_t *)IOSurfaceGetBaseAddress(b->surface);
}

static void buffer_end(struct Buffer *b, int read_only) {
    if (b->surface) IOSurfaceUnlock(b->surface, read_only ? 1u : 0u, 0);
}

static int buffer_close(io_connect_t c, struct Buffer *b) {
    int err = 0;
    if (b->handle && IOConnectCallScalarMethod(c, 8, &b->handle, 1, 0, 0) != KERN_SUCCESS) {
        fprintf(stderr, "FAIL release handle %llu\n", b->handle);
        err = 1;
    }
    if (b->surface) CFRelease(b->surface);
    if (b->host) munmap(b->host, b->bytes);
    return err;
}

static int m4(io_connect_t c, const char *path, uint32_t dump_off, uint32_t dump_len, int plain) {
    struct MaliImage f;
    if (load_image(path, &f)) return 1;
    const uint32_t bytes = f.pages * kPage, total = (f.pages + f.zero_pages) * kPage;
    struct Buffer buf = {0};
    int err = buffer_open(c, &buf, total, plain);
    for (uint32_t i = 0; !err && i < f.relocs; ++i) {
        uint64_t p;
        memcpy(&p, &image_pages[0][0] + f.reloc[i], 8);
        p = p - f.base_va + buf.va;
        memcpy(&image_pages[0][0] + f.reloc[i], &p, 8);
    }
    if (!err) {
        uint8_t *host = buffer_begin(&buf, 0);
        memcpy(host, image_pages, bytes);
        memset(host + bytes, 0, total - bytes);
        buffer_end(&buf, 0);
    }
    uint64_t v[15] = {0};
    const uint32_t heads[2] = {f.head_offset, f.head2_offset};
    for (unsigned i = 0; !err && i < 2 && (i == 0 || heads[i]); ++i) {
        const uint64_t head = buf.va + heads[i];
        uint32_t n = plain ? 15 : 11; /* selector 11 adds the GPU fault registers */
        if (plain) dcache_clean_inv(buf.host, total); /* clean: the GPU reads DRAM */
        const kern_return_t rc = IOConnectCallMethod(c, plain ? 11 : 9, &head, 1, 0, 0, v, &n, 0, 0);
        if (plain) dcache_clean_inv(buf.host, total); /* invalidate: drop lines older than the GPU's writes */
        err = rc != KERN_SUCCESS || n != (plain ? 15u : 11u);
        if (err) fprintf(stderr, "FAIL run +0x%x: 0x%08x\n", heads[i], (unsigned)rc);
        else print_chain(v, "AS1");
        if (!err && !v[1]) break;
    }
    if (!err) {
        const uint8_t *img = buffer_begin(&buf, 1);
        for (unsigned i = 0; i < 2; ++i)
            if (i == 0 || heads[i]) print_jobs(img, bytes, buf.va, heads[i]);
        if (dump_len) dump(img, bytes, dump_off, dump_len);
        const unsigned wrong = compare(img + f.out_offset, &f);
        buffer_end(&buf, 1);
        printf("GPU: %s %s: %u of %u bytes as expected\n", plain ? "M10" : "M4", !wrong && v[1] ? "ok" : "FAILED",
               f.out_bytes - wrong, f.out_bytes);
        err = wrong || !v[1];
    }
    return buffer_close(c, &buf) || err;
}

/* Two clients of one process: `b` runs the image's chain in memory of its own while `a` holds memory at the
 * same GPU address, then a chain whose pointers lie beyond b's memory, where a has memory mapped. Each
 * client has its own GPU address space, so a's bytes must not change and the second chain must fault. */
static int iso(io_connect_t a, io_connect_t b, const char *path) {
    struct MaliImage f;
    if (load_image(path, &f)) return 1;
    const uint32_t bytes = f.pages * kPage, total = (f.pages + f.zero_pages) * kPage;
    struct Buffer am = {0}, bm = {0};
    int err = buffer_open(a, &am, 2 * total, 1) || buffer_open(b, &bm, total, 1);
    if (!err && am.va != bm.va) {
        fprintf(stderr, "FAIL: the two clients got GPU VAs 0x%llx and 0x%llx: they share one address space\n", am.va,
                bm.va);
        err = 1;
    }
    uint64_t v[15] = {0};
    for (unsigned round = 0; !err && round < 2; ++round) {
        /* round 0: pointers into b's own memory; round 1: one buffer length further, mapped only for a */
        const uint64_t target = bm.va + (round ? total : 0u);
        memset(am.host, 0xa5, 2 * total);
        memcpy(bm.host, image_pages, bytes);
        memset(bm.host + bytes, 0, total - bytes);
        for (uint32_t i = 0; i < f.relocs; ++i) {
            uint64_t ptr;
            memcpy(&ptr, &image_pages[0][0] + f.reloc[i], 8);
            ptr = ptr - f.base_va + target;
            memcpy(bm.host + f.reloc[i], &ptr, 8);
        }
        dcache_clean_inv(am.host, 2 * total);
        dcache_clean_inv(bm.host, total);
        const uint64_t head = bm.va + f.head_offset;
        uint32_t n = 15;
        const kern_return_t rc = IOConnectCallMethod(b, 11, &head, 1, 0, 0, v, &n, 0, 0);
        dcache_clean_inv(am.host, 2 * total);
        dcache_clean_inv(bm.host, total);
        if (rc != KERN_SUCCESS || n != 15u) {
            fprintf(stderr, "FAIL run: 0x%08x\n", (unsigned)rc);
            err = 1;
            break;
        }
        print_chain(v, "AS1");
        unsigned touched = 0;
        for (uint32_t i = 0; i < 2 * total; ++i) touched += am.host[i] != 0xa5;
        if (round == 0) {
            const unsigned wrong = compare(bm.host + f.out_offset, &f);
            printf("GPU: isolation, own memory: chain %s, %u of %u output bytes as expected, %u bytes of the other "
                   "client changed\n", v[1] ? "ok" : "failed", f.out_bytes - wrong, f.out_bytes, touched);
            err = !v[1] || wrong || touched;
        } else {
            printf("GPU: isolation, other client's addresses: chain %s (%s), %u bytes of the other client changed\n",
                   v[1] ? "ran" : "refused", v[3] < 7 ? kOutcome[v[3]] : "?", touched);
            err = v[1] || touched;
        }
    }
    printf("GPU: isolation %s\n", err ? "FAILED" : "ok");
    return (buffer_close(a, &am) | buffer_close(b, &bm)) || err;
}

static uint64_t parse_hex(const char *s) {
    uint64_t v = 0;
    for (; *s; ++s) {
        const char ch = *s;
        const int d = ch >= '0' && ch <= '9' ? ch - '0' : ch >= 'a' && ch <= 'f' ? ch - 'a' + 10 : ch >= 'A' && ch <= 'F' ? ch - 'A' + 10 : -1;
        if (d < 0 || v > 0xfffffffull) return 0;
        v = v * 16u + (unsigned)d;
    }
    return v;
}

static unsigned parse_count(const char *s) {
    unsigned n = 0;
    for (; *s; ++s) {
        if (*s < '0' || *s > '9' || n > 100000u) return 0;
        n = n * 10u + (unsigned)(*s - '0');
    }
    return n;
}

int main(int argc, char **argv) {
    setbuf(stdout, 0);
    const char *cmd = argc >= 2 ? argv[1] : "";
    const int run = !strcmp(cmd, "run"), m3cmd = !strcmp(cmd, "m3"), m10cmd = !strcmp(cmd, "m10");
    const int m4cmd = !strcmp(cmd, "m4") || m10cmd, isocmd = !strcmp(cmd, "iso");
    const unsigned rounds = run && argc == 3 ? parse_count(argv[2]) : 1u;
    if (!((argc == 2 && !isocmd) || (run && argc == 3) || ((m3cmd || m4cmd || isocmd) && argc == 3) ||
          (m4cmd && argc == 5)) ||
        !rounds ||
        (strcmp(cmd, "status") && strcmp(cmd, "step") && strcmp(cmd, "slow") && strcmp(cmd, "dump") && !run &&
         !m3cmd && !m4cmd && !isocmd)) {
        fprintf(stderr, "usage: rock3a-mali status|step|slow|dump|run [N]|m3 FILE|m4|m10 FILE [HEXOFF HEXLEN]|iso FILE\n");
        return 2;
    }
    const io_service_t svc = IOServiceGetMatchingService(kIOMainPortDefault, IOServiceNameMatching("MalumRock3aMali"));
    if (svc == IO_OBJECT_NULL) {
        fprintf(stderr, "FAIL: MalumRock3aMali not registered (rock3a_mali=1 and M1 passed?)\n");
        return 1;
    }
    io_connect_t c = 0, second = 0;
    kern_return_t rc = IOServiceOpen(svc, mach_task_self(), 0, &c);
    if (rc == KERN_SUCCESS && isocmd) rc = IOServiceOpen(svc, mach_task_self(), 0, &second);
    IOObjectRelease(svc);
    if (rc != KERN_SUCCESS) {
        fprintf(stderr, "FAIL open: 0x%08x\n", (unsigned)rc);
        return 1;
    }
    uint64_t next = 0;
    int err = status(c, &next);
    if (!err && !strcmp(cmd, "slow")) {
        uint64_t v[1] = {0};
        printf("GPU: lowering clk_gpu_src divider ...\n");
        err = call(c, 2, v, 1);
        if (!err) printf("GPU: CLKSEL_CON6=0x%08llx (divider %u)\n", v[0], divider_of(v[0]));
    } else if (!err && m3cmd) {
        err = m3(c, next, argv[2]);
    } else if (!err && isocmd) {
        err = iso(c, second, argv[2]);
    } else if (!err && m4cmd) {
        err = m4(c, argv[2], argc == 5 ? (uint32_t)parse_hex(argv[3]) : 0u, argc == 5 ? (uint32_t)parse_hex(argv[4]) : 0u,
                 m10cmd);
    } else if (!err && !strcmp(cmd, "dump")) {
        static const char *const names[] = {"L0", "L1", "L2", "L3", "job flags"};
        uint64_t v[11] = {0};
        err = call(c, 3, v, 11);
        for (unsigned i = 0; !err && i < 5; ++i)
            printf("GPU: %-9s cached=0x%016llx dram=0x%016llx%s\n", names[i], v[i], v[5 + i],
                   v[i] == v[5 + i] ? "" : "  DIFFERS");
        if (!err) printf("GPU: AS0 TRANSTAB=0x%016llx\n", v[10]);
    } else if (!err && !strcmp(cmd, "step")) {
        printf("GPU: running stage %llu ...\n", next);
        err = step(c);
    } else if (!err && run) {
        if (next != 1) {
            fprintf(stderr, "FAIL: run needs next stage 1, finish the open sequence with step\n");
            err = 1;
        }
        for (unsigned r = 0; !err && r < rounds; ++r) {
            printf("GPU: round %u\n", r + 1);
            for (unsigned s = 1; !err && s <= 5; ++s) {
                printf("GPU: running stage %u ...\n", s);
                err = step(c);
            }
        }
        if (!err) printf("GPU: %u rounds ok\n", rounds);
    }
    if (second) IOServiceClose(second);
    IOServiceClose(c);
    return err;
}
