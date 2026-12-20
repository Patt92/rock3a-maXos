/* Freestanding runtime shared by every board entry point (malum_pi5_entry.cpp,
 * malum_rock3a_entry.cpp). Moved unchanged from malum_pi5_entry.cpp. */

#include "mlog_format.hpp"
#include "vma2_kpi.hpp"

/* Set only by malum_rock3a_entry.cpp: the ROCK 3A EL2 stub implements HVC 0x77770009 and copies
 * the text into its RAM boot log (malum-xlate/rock3a_mlog.h). Other EL2 builds do not. */
extern "C" {
volatile uint32_t ravyn_mlog_enabled = 0;
}

extern "C" void ravyn_mlog_klog(const char *fmt, const uint64_t *args, size_t count) {
    if (!ravyn_mlog_enabled) return;
    char line[256];
    const size_t n = ravyn::mlog::format(line, sizeof(line), fmt, args, count);
    for (size_t i = 0; i < n; i += 24u) {
        uint64_t w[3] = {0, 0, 0};
        for (size_t j = 0; j < 24u && i + j < n; ++j)
            w[j / 8u] |= static_cast<uint64_t>(static_cast<uint8_t>(line[i + j])) << (8u * (j % 8u));
        register uint64_t x0 __asm__("x0") = 0x77770009ULL;
        register uint64_t x1 __asm__("x1") = w[0];
        register uint64_t x2 __asm__("x2") = w[1];
        register uint64_t x3 __asm__("x3") = w[2];
        __asm__ volatile("hvc #0" : "+r"(x0) : "r"(x1), "r"(x2), "r"(x3) : "memory");
    }
}

/* -mstrict-align (build_malum_kext.py) makes clang call these for struct copies and initializers it
 * cannot prove aligned. Volatile byte access keeps clang from turning the loops back into calls. */
extern "C" void *memcpy(void *dst, const void *src, size_t n) {
    auto *d = static_cast<volatile uint8_t *>(dst);
    const auto *s = static_cast<const volatile uint8_t *>(src);
    for (size_t i = 0; i < n; ++i)
        d[i] = s[i];
    return dst;
}

extern "C" void *memset(void *dst, int c, size_t n) {
    auto *d = static_cast<volatile uint8_t *>(dst);
    for (size_t i = 0; i < n; ++i)
        d[i] = static_cast<uint8_t>(c);
    return dst;
}

/* Darwin ARM64 variadic ABI trampoline:
 *   x0 = fmt, x1 = const uint64_t *args, x2 = count
 * Places args[0..count-1] sequentially at [sp + 0..], 16-byte aligned, then calls kpi_IOLog. */
__asm__(".text\n"
        ".balign 4\n"
        ".global ravyn_darwin_iolog_tramp\n"
        "ravyn_darwin_iolog_tramp:\n"
        "  stp x29, x30, [sp, #-16]!\n"
        "  mov x29, sp\n"
        "  cbz x2, 2f\n"
        "  lsl x3, x2, #3\n"
        "  add x3, x3, #15\n"
        "  and x3, x3, #~15\n"
        "  sub sp, sp, x3\n"
        "  mov x4, #0\n"
        "1:\n"
        "  ldr x5, [x1, x4, lsl #3]\n"
        "  str x5, [sp, x4, lsl #3]\n"
        "  add x4, x4, #1\n"
        "  cmp x4, x2\n"
        "  b.lo 1b\n"
        "2:\n"
        "  bl kpi_IOLog\n"
        "  mov sp, x29\n"
        "  ldp x29, x30, [sp], #16\n"
        "  ret\n");
