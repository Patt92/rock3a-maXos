// Host check of malum-kext/mlog_format.hpp against the C library (run by tests/test_rock3a.py).
#include "mlog_format.hpp"

#include <cinttypes>
#include <cstdio>
#include <cstring>

using ravyn::mlog::format;

static int fails = 0;

template <typename... A> static void same(const char *fmt, A... a) {
    const uint64_t packed[sizeof...(A) + 1] = {static_cast<uint64_t>(a)..., 0};
    char got[256], want[256];
    format(got, sizeof(got), fmt, packed, sizeof...(A));
    std::snprintf(want, sizeof(want), fmt, a...);
    if (std::strcmp(got, want) != 0) {
        std::printf("FAIL fmt=\"%s\" got=\"%s\" want=\"%s\"\n", fmt, got, want);
        ++fails;
    }
}

static void same_s(const char *fmt, const char *s) {
    const uint64_t packed[1] = {reinterpret_cast<uintptr_t>(s)};
    char got[256], want[256];
    format(got, sizeof(got), fmt, packed, 1);
    std::snprintf(want, sizeof(want), fmt, s);
    if (std::strcmp(got, want) != 0) {
        std::printf("FAIL fmt=\"%s\" got=\"%s\" want=\"%s\"\n", fmt, got, want);
        ++fails;
    }
}

int main() {
    same("plain text\n");
    same("%d %i %u", -5, 42, 7u);
    same("%d", static_cast<int>(-2147483647 - 1));
    same("%x %X %#x %08x %-6x|", 0xbeefu, 0xbeefu, 0x1au, 0x1au, 0x1au);
    same("%llx %llu %lld", 0xfffffe0008d9de50ULL, 18446744073709551615ULL, -3LL);
    same("%lx %lu %zu", 0x1234ul, 99ul, static_cast<size_t>(12));
    same("%5d|%-5d|%05d|%+d|% d", 42, 42, -42, 3, 3);
    same("%.3d %.0d|%3.1d", 7, 0, 5);
    same("%hhu %hu %hd", 0x1ffu, 0x1ffffu, 0xffff);
    same("%c%c %3c|%-3c|", 'o', 'k', 'x', 'y');
    same("%o %#o", 8u, 8u);
    same("100%% done %d", 1);
    same("%*d|%-*d|%.*d", 6, 1, 4, 2, 3, 9);
    same_s("[%s]", "abc");
    same_s("[%8s]", "ab");
    same_s("[%-8s]", "ab");
    same_s("[%.2s]", "abcdef");
    same_s("[%s]", nullptr == nullptr ? "(null)" : "");
    {
        char buf[32];
        const uint64_t a[1] = {0xfffffe0008d9de50ULL};
        format(buf, sizeof(buf), "%p", a, 1);
        if (std::strcmp(buf, "0xfffffe0008d9de50") != 0) {
            std::printf("FAIL pointer buf=%s\n", buf);
            ++fails;
        }
    }
    {
        char buf[8];
        const uint64_t a[1] = {123456789};
        const size_t n = format(buf, sizeof(buf), "%d!", a, 1);
        if (n != 7 || std::strcmp(buf, "1234567") != 0) {
            std::printf("FAIL truncation n=%zu buf=%s\n", n, buf);
            ++fails;
        }
        const size_t m = format(buf, sizeof(buf), "%d %d %d", a, 1);
        if (std::strcmp(buf, "1234567") != 0 || m != 7) {
            std::printf("FAIL missing args buf=%s\n", buf);
            ++fails;
        }
        format(buf, sizeof(buf), "a%", a, 0);
        if (std::strcmp(buf, "a%") != 0) {
            std::printf("FAIL trailing percent buf=%s\n", buf);
            ++fails;
        }
        format(buf, sizeof(buf), "%k", a, 0);
        if (std::strcmp(buf, "%k") != 0) {
            std::printf("FAIL unknown conv buf=%s\n", buf);
            ++fails;
        }
    }
    if (fails == 0) std::printf("ok\n");
    return fails ? 1 : 0;
}
