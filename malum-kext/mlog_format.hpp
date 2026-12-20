#pragma once
/* Minimal printf subset for the ROCK 3A RAM boot log (malum-xlate/rock3a_mlog.h).
 *
 * klog() packs every argument as uint64_t (vma2_kpi.hpp). This formatter reads them back for
 * %d %i %u %x %X %o %c %s %p %% with flags '-' '0' ' ' '+' '#', width, precision (also '*') and the
 * length modifiers hh h l ll q z j t. Unknown conversions are copied literally. Output is always
 * NUL-terminated and truncated to cap - 1 bytes. Header-only so tests/ can run it on the host.
 */
#include <stddef.h>
#include <stdint.h>

namespace ravyn::mlog {

struct Out {
    char *buf;
    size_t cap;
    size_t len;
    void put(char c) noexcept {
        if (len + 1u < cap) buf[len++] = c;
    }
    void fill(char c, int n) noexcept {
        for (int i = 0; i < n; ++i)
            put(c);
    }
};

inline size_t format(char *buf, size_t cap, const char *fmt, const uint64_t *args, size_t nargs) noexcept {
    if (!buf || cap == 0u) return 0u;
    Out o{buf, cap, 0u};
    size_t ai = 0;
    auto next = [&]() noexcept -> uint64_t { return ai < nargs ? args[ai++] : 0u; };
    for (const char *p = fmt ? fmt : "(null)"; *p; ++p) {
        if (*p != '%') {
            o.put(*p);
            continue;
        }
        const char *start = p++;
        bool left = false, zero = false, plus = false, space = false, alt = false;
        for (;; ++p) {
            if (*p == '-') left = true;
            else if (*p == '0') zero = true;
            else if (*p == '+') plus = true;
            else if (*p == ' ') space = true;
            else if (*p == '#') alt = true;
            else break;
        }
        int width = 0;
        if (*p == '*') {
            const int w = static_cast<int>(static_cast<int64_t>(next()));
            if (w < 0) {
                left = true;
                width = -w;
            } else {
                width = w;
            }
            ++p;
        } else {
            while (*p >= '0' && *p <= '9')
                width = width * 10 + (*p++ - '0');
        }
        int prec = -1;
        if (*p == '.') {
            ++p;
            prec = 0;
            if (*p == '*') {
                const int v = static_cast<int>(static_cast<int64_t>(next()));
                prec = v < 0 ? -1 : v;
                ++p;
            } else {
                while (*p >= '0' && *p <= '9')
                    prec = prec * 10 + (*p++ - '0');
            }
        }
        if (width > 200) width = 200;
        if (prec > 200) prec = 200;
        int bits = 32;
        if (*p == 'h') {
            bits = 16;
            if (*++p == 'h') {
                bits = 8;
                ++p;
            }
        } else if (*p == 'l') {
            bits = 64;
            if (*++p == 'l') ++p;
        } else if (*p == 'q' || *p == 'z' || *p == 'j' || *p == 't') {
            bits = 64;
            ++p;
        }
        const char conv = *p;
        if (conv == '\0') {
            for (const char *q = start; q < p; ++q)
                o.put(*q);
            break;
        }
        if (conv == '%') {
            o.put('%');
            continue;
        }
        if (conv == 'c') {
            const int pad = width > 1 ? width - 1 : 0;
            if (!left) o.fill(' ', pad);
            o.put(static_cast<char>(next()));
            if (left) o.fill(' ', pad);
            continue;
        }
        if (conv == 's') {
            const char *str = reinterpret_cast<const char *>(static_cast<uintptr_t>(next()));
            if (!str) str = "(null)";
            int n = 0;
            while (str[n] && (prec < 0 || n < prec) && n < 512)
                ++n;
            const int pad = width > n ? width - n : 0;
            if (!left) o.fill(' ', pad);
            for (int i = 0; i < n; ++i)
                o.put(str[i]);
            if (left) o.fill(' ', pad);
            continue;
        }
        unsigned base = 10;
        bool is_signed = false, upper = false;
        uint64_t v = 0;
        switch (conv) {
        case 'd':
        case 'i':
            is_signed = true;
            break;
        case 'u':
            break;
        case 'o':
            base = 8;
            break;
        case 'X':
            upper = true;
            base = 16;
            break;
        case 'x':
            base = 16;
            break;
        case 'p':
            base = 16;
            bits = 64;
            alt = true;
            break;
        default:
            for (const char *q = start; q <= p; ++q)
                o.put(*q);
            continue;
        }
        v = next();
        bool neg = false;
        if (bits < 64) {
            const uint64_t mask = (1ULL << bits) - 1u;
            v &= mask;
            if (is_signed && (v >> (bits - 1)) & 1u) {
                neg = true;
                v = ((~v) & mask) + 1u;
            }
        } else if (is_signed && static_cast<int64_t>(v) < 0) {
            neg = true;
            v = ~v + 1u;
        }
        char digits[24];
        int nd = 0;
        do {
            const unsigned d = static_cast<unsigned>(v % base);
            digits[nd++] = static_cast<char>(d < 10 ? '0' + d : (upper ? 'A' : 'a') + d - 10);
            v /= base;
        } while (v && nd < 24);
        if (prec == 0 && nd == 1 && digits[0] == '0') nd = 0;
        const char sign = neg ? '-' : (is_signed && plus ? '+' : (is_signed && space ? ' ' : 0));
        const char *prefix = (alt && base == 16) ? (upper ? "0X" : "0x") : ((alt && base == 8) ? "0" : "");
        int plen = 0;
        while (prefix[plen])
            ++plen;
        const int zeros = prec > nd ? prec - nd : 0;
        const int body = (sign ? 1 : 0) + plen + zeros + nd;
        const int pad = width > body ? width - body : 0;
        const bool zpad = zero && !left && prec < 0;
        if (!left && !zpad) o.fill(' ', pad);
        if (sign) o.put(sign);
        for (int i = 0; i < plen; ++i)
            o.put(prefix[i]);
        if (zpad) o.fill('0', pad);
        o.fill('0', zeros);
        while (nd)
            o.put(digits[--nd]);
        if (left) o.fill(' ', pad);
    }
    o.buf[o.len] = '\0';
    return o.len;
}

} // namespace ravyn::mlog
