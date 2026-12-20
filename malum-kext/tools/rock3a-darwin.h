#pragma once
// Declarations only for the Linux -> arm64 macOS test build. Calls resolve to the
// board's system libraries, never to local implementations. Signatures checked
// against 26B131 BridgeSupport, IOKitLib.h and the project's Darwin ABI declarations.
#if !defined(__APPLE__) || !defined(__aarch64__)
#error Expected arm64 Darwin
#endif
#include <stddef.h>
#include <stdint.h>

typedef int kern_return_t;
typedef uint32_t io_service_t, io_connect_t, mach_port_t;
typedef const void *CFStringRef, *CFNumberRef;
typedef void *CFMutableDictionaryRef, *IOSurfaceRef;
typedef struct {
    uint32_t numer, denom;
} mach_timebase_info_data_t;
enum { KERN_SUCCESS = 0, IO_OBJECT_NULL = 0, kCFNumberSInt32Type = 3 };
extern mach_port_t mach_task_self_;
#define mach_task_self() mach_task_self_
extern const mach_port_t kIOMainPortDefault;
extern const CFStringRef kIOSurfaceWidth, kIOSurfaceHeight, kIOSurfaceBytesPerElement, kIOSurfaceBytesPerRow,
    kIOSurfacePixelFormat, kIOSurfaceAllocSize;
struct CFKeyCallbacks;
struct CFValueCallbacks;
extern const struct CFKeyCallbacks kCFTypeDictionaryKeyCallBacks;
extern const struct CFValueCallbacks kCFTypeDictionaryValueCallBacks;
extern CFMutableDictionaryRef CFDictionaryCreateMutable(const void *, long, const struct CFKeyCallbacks *,
                                                        const struct CFValueCallbacks *);
extern CFNumberRef CFNumberCreate(const void *, long, const void *);
extern void CFDictionarySetValue(CFMutableDictionaryRef, const void *, const void *);
extern void CFRelease(const void *);
extern IOSurfaceRef IOSurfaceCreate(CFMutableDictionaryRef);
extern uint32_t IOSurfaceGetID(IOSurfaceRef), IOSurfaceGetPixelFormat(IOSurfaceRef);
extern size_t IOSurfaceGetWidth(IOSurfaceRef), IOSurfaceGetHeight(IOSurfaceRef),
    IOSurfaceGetPlaneCount(IOSurfaceRef), IOSurfaceGetBytesPerElement(IOSurfaceRef),
    IOSurfaceGetBytesPerRow(IOSurfaceRef), IOSurfaceGetAllocSize(IOSurfaceRef);
extern void *IOSurfaceGetBaseAddress(IOSurfaceRef);
extern kern_return_t IOSurfaceLock(IOSurfaceRef, uint32_t, uint32_t *),
    IOSurfaceUnlock(IOSurfaceRef, uint32_t, uint32_t *);
extern CFMutableDictionaryRef IOServiceNameMatching(const char *);
extern io_service_t IOServiceGetMatchingService(mach_port_t, CFMutableDictionaryRef);
extern kern_return_t IOServiceOpen(io_service_t, mach_port_t, uint32_t, io_connect_t *);
extern kern_return_t IOObjectRelease(io_service_t), IOServiceClose(io_connect_t);
extern kern_return_t IOConnectCallScalarMethod(io_connect_t, uint32_t, const uint64_t *, uint32_t, uint64_t *,
                                               uint32_t *);
extern kern_return_t IOConnectCallMethod(io_connect_t, uint32_t, const uint64_t *, uint32_t, const void *,
                                         size_t, uint64_t *, uint32_t *, void *, size_t *);
extern uint64_t mach_absolute_time(void);
extern kern_return_t mach_timebase_info(mach_timebase_info_data_t *);
extern int usleep(unsigned int);
extern int printf(const char *, ...) __attribute__((format(printf, 1, 2)));
extern int puts(const char *);
struct DarwinFile;
extern struct DarwinFile *__stderrp, *__stdoutp;
#define stderr __stderrp
#define stdout __stdoutp
extern int fprintf(struct DarwinFile *, const char *, ...) __attribute__((format(printf, 2, 3)));
extern void setbuf(struct DarwinFile *, char *);
