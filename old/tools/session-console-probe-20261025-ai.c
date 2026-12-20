/* Inspect genuine SkyLight sessions and optionally request a real session switch.
 * Never sets credentials, user identity, login-complete state or setup markers.
 * CopyAllSessionProperties and one-argument SwitchToSessionID are confirmed in
 * the unchanged Monterey mbsystemadministration call sites 0x10001459b/149cd.
 */
#include <dlfcn.h>
#include <errno.h>
#include <limits.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

/* Public CoreFoundation C ABI; this SDK only ships the libSystem headers. */
typedef const void *CFTypeRef;
typedef const void *CFAllocatorRef;
typedef const void *CFStringRef;
typedef const void *CFArrayRef;
typedef const void *CFDictionaryRef;
typedef const void *CFNumberRef;
typedef const void *CFBooleanRef;
typedef unsigned long CFTypeID;
typedef long CFIndex;
typedef long CFNumberType;
typedef uint32_t CFStringEncoding;
typedef unsigned char Boolean;
enum { kCFStringEncodingUTF8 = 0x08000100, kCFNumberSInt64Type = 4 };

int main(int argc, char **argv) {
    if (argc != 1 && argc != 3) return 64;
    int target = -1;
    if (argc == 3) {
        char *end = NULL;
        errno = 0;
        long value = strtol(argv[2], &end, 10);
        if (strcmp(argv[1], "--switch") || errno || !end || *end || value <= 0 || value > INT_MAX) return 64;
        target = (int)value;
    }
    alarm(15);
    setbuf(stdout, NULL);
    void *cf = dlopen("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation", RTLD_NOW | RTLD_GLOBAL);
    void *sl = dlopen("/System/Library/PrivateFrameworks/SkyLight.framework/SkyLight", RTLD_NOW | RTLD_GLOBAL);
    if (!cf || !sl) { printf("SESSION library_load_failed\n"); return 1; }
#define LOAD(ret, name, args, handle) ret (*name) args = (ret (*) args)dlsym(handle, #name); if (!name) { printf("SESSION missing=%s\n", #name); return 1; }
    LOAD(CFTypeID, CFGetTypeID, (CFTypeRef), cf);
    LOAD(CFTypeID, CFArrayGetTypeID, (void), cf);
    LOAD(CFTypeID, CFDictionaryGetTypeID, (void), cf);
    LOAD(CFTypeID, CFStringGetTypeID, (void), cf);
    LOAD(CFTypeID, CFNumberGetTypeID, (void), cf);
    LOAD(CFTypeID, CFBooleanGetTypeID, (void), cf);
    LOAD(CFIndex, CFArrayGetCount, (CFArrayRef), cf);
    LOAD(const void *, CFArrayGetValueAtIndex, (CFArrayRef, CFIndex), cf);
    LOAD(const void *, CFDictionaryGetValue, (CFDictionaryRef, const void *), cf);
    LOAD(CFStringRef, CFStringCreateWithCString, (CFAllocatorRef, const char *, CFStringEncoding), cf);
    LOAD(Boolean, CFStringGetCString, (CFStringRef, char *, CFIndex, CFStringEncoding), cf);
    LOAD(Boolean, CFNumberGetValue, (CFNumberRef, CFNumberType, void *), cf);
    LOAD(Boolean, CFBooleanGetValue, (CFBooleanRef), cf);
    LOAD(void, CFRelease, (CFTypeRef), cf);
    LOAD(CFArrayRef, CGSSessionCopyAllSessionProperties, (void), sl);
    LOAD(void, CGSSessionSwitchToSessionID, (int32_t), sl);
#undef LOAD
    CFArrayRef list = CGSSessionCopyAllSessionProperties();
    if (!list || CFGetTypeID(list) != CFArrayGetTypeID()) { printf("SESSION list_unavailable\n"); return 1; }
    CFIndex count = CFArrayGetCount(list);
    if (count < 0 || count > 64) { CFRelease(list); return 1; }
    const char *keys[] = {"kCGSSessionIDKey", "kCGSessionIDKey", "kCGSSessionUserIDKey", "kCGSessionUserIDKey", "kCGSSessionUserNameKey", "kCGSessionUserNameKey", "kCGSSessionOnConsoleKey", "kCGSessionOnConsoleKey", "kCGSSessionLoginDoneKey", "kCGSessionLoginDoneKey"};
    int found = 0;
    printf("SESSION count=%ld target=%d\n", (long)count, target);
    for (CFIndex i = 0; i < count; ++i) {
        CFDictionaryRef dict = CFArrayGetValueAtIndex(list, i);
        if (!dict || CFGetTypeID(dict) != CFDictionaryGetTypeID()) continue;
        printf("SESSION index=%ld", (long)i);
        for (unsigned j = 0; j < sizeof keys / sizeof keys[0]; ++j) {
            CFStringRef key = CFStringCreateWithCString(NULL, keys[j], kCFStringEncodingUTF8);
            CFTypeRef value = CFDictionaryGetValue(dict, key);
            CFRelease(key);
            if (!value) continue;
            CFTypeID type = CFGetTypeID(value);
            if (type == CFNumberGetTypeID()) {
                int64_t n = 0;
                if (CFNumberGetValue(value, kCFNumberSInt64Type, &n)) {
                    printf(" %s=%lld", keys[j], (long long)n);
                    if (j < 2 && n == target) found = 1;
                }
            } else if (type == CFBooleanGetTypeID()) {
                printf(" %s=%u", keys[j], CFBooleanGetValue(value));
            } else if (type == CFStringGetTypeID()) {
                char text[256] = {0};
                if (CFStringGetCString(value, text, sizeof text, kCFStringEncodingUTF8)) printf(" %s=%s", keys[j], text);
            }
        }
        putchar('\n');
    }
    CFRelease(list);
    if (target != -1) {
        if (!found) { printf("SESSION target_not_observed\n"); return 1; }
        CGSSessionSwitchToSessionID(target);
        printf("SESSION switch_requested=%d; verify actual console/UI independently\n", target);
    }
    return 0;
}
