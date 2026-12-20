// Principal class of MalumRock3aMetal.bundle. Metal.framework instantiates it for the
// MalumRock3aAccelerator registry service (malum-kext/accel_rk3568.cpp) through
// -initWithAcceleratorPort:options:. All work stays on the CPU (R3Device: clear + blit).
// Feature answers follow the Pi plug-in values that kept _MTLDevice's limit setup stable
// on 26B131 (MalumV3DMetal.m); none of them claims GPU hardware.
#include "Device.h"

typedef const void *CFTypeRef;
extern CFStringRef CFStringCreateWithCString(const void *alloc, const char *text, uint32_t encoding);
extern bool CFStringGetCString(CFStringRef s, char *buffer, long size, uint32_t encoding);
extern unsigned long CFGetTypeID(CFTypeRef), CFStringGetTypeID(void);
extern CFTypeRef IORegistryEntryCreateCFProperty(mach_port_t entry, CFStringRef key, const void *alloc,
                                                 uint32_t options);
extern kern_return_t IORegistryEntryGetRegistryEntryID(mach_port_t entry, uint64_t *id);
extern const char *getprogname(void);
extern int access(const char *path, int mode);
@class Protocol;
extern const char *protocol_getName(Protocol *p);
@interface NSObject (MalumRock3aProtocols)
- (bool)conformsToProtocol:(Protocol *)p;
@end
enum { kUTF8 = 0x08000100 };

// The renderer contract string published by the kernel service (accel_rk3568.hpp kRenderer).
static const char kRenderer[] = "cpu-software-v1";
// WindowServer gets this device only after an explicit opt-in on the board, because the
// device has no render pipelines yet. Other processes (the discovery test) always get it.
static const char kWindowServerOptIn[] = "/private/var/db/malum-rock3a-ws-metal";

static bool renderer_matches(mach_port_t port) {
    CFStringRef key = CFStringCreateWithCString(0, "MalumRenderer", kUTF8);
    if (!key) return false;
    CFTypeRef value = IORegistryEntryCreateCFProperty(port, key, 0, 0);
    CFRelease(key);
    if (!value) return false;
    char text[32] = {0};
    bool ok = CFGetTypeID(value) == CFStringGetTypeID() &&
              CFStringGetCString((CFStringRef)value, text, sizeof text, kUTF8) && !strcmp(text, kRenderer);
    CFRelease(value);
    return ok;
}

@interface MalumRock3aMTLDevice : R3Device {
    mach_port_t port;
    uint64_t registry;
    id service, wrapper;
}
@end

@implementation MalumRock3aMTLDevice
- (instancetype)initWithAcceleratorPort:(mach_port_t)p {
    return [self initWithAcceleratorPort:p options:0];
}
- (instancetype)initWithAcceleratorPort:(mach_port_t)p options:(uint64_t)options {
    (void)options;
    // No [self release] before [super init]: -[_MTLDevice dealloc] expects initialized ivars.
    if (!renderer_matches(p)) return nil;
    const char *name = getprogname();
    if (name && !strcmp(name, "WindowServer") && access(kWindowServerOptIn, 0) != 0) return nil;
    self = [super init];
    if (!self) return nil;
    port = p;
    if (IORegistryEntryGetRegistryEntryID(p, &registry) != KERN_SUCCESS) registry = 0;
    return self;
}
// MTLAddDevice asserts [device conformsToProtocol:@protocol(MTLDevice)]. Answer by protocol name
// like the Pi device (MalumV3DMetal.m); this build has no Metal protocol declarations to adopt.
- (bool)conformsToProtocol:(Protocol *)p {
    const char *name = p ? protocol_getName(p) : 0;
    if (name && (!strcmp(name, "MTLDevice") || !strcmp(name, "MTLDeviceSPI"))) return true;
    return [super conformsToProtocol:p];
}
- (NSString *)name {
    return [NSString stringWithUTF8String:"ROCK 3A software renderer (CPU)"];
}
- (NSString *)vendorName {
    return [NSString stringWithUTF8String:"Malum"];
}
- (NSString *)familyName {
    return [NSString stringWithUTF8String:"CPU"];
}
- (NSString *)productName {
    return [self name];
}
// MTLCopyDeviceForRegistryID asks for the outermost device (Pi: loginwindow needed this).
- (void)_setDeviceWrapper:(id)w {
    wrapper = w;
}
- (id)_deviceWrapper {
    return wrapper ? [wrapper _deviceWrapper] : self;
}
- (void)_setAcceleratorService:(id)s {
    service = s;
}
- (id)_acceleratorService {
    return service;
}
- (mach_port_t)acceleratorPort {
    return port;
}
- (uint64_t)registryID {
    return registry;
}
- (void)_purgeDevice {
}
- (NSUInteger)featureProfile {
    return 10001;
}
- (void)initFeatureQueries {
}
- (NSUInteger)readWriteTextureSupport {
    return 1;
}
- (NSUInteger)argumentBuffersSupport {
    return 0;
}
- (bool)supportsFamily:(NSInteger)family {
    return family == 3001; // MTLGPUFamilyCommon1 only
}
- (bool)supportsFeatureSet:(NSUInteger)set {
    (void)set;
    return false;
}
- (bool)hasUnifiedMemory {
    return true;
}
- (bool)isLowPower {
    return true;
}
- (bool)isHeadless {
    return false;
}
- (bool)isRemovable {
    return false;
}
- (NSUInteger)location {
    return 0;
}
- (NSUInteger)locationNumber {
    return 0;
}
- (uint64_t)recommendedMaxWorkingSetSize {
    return 256ull << 20;
}
- (NSUInteger)maxBufferLength {
    return 256ull << 20;
}
- (id)counterSets {
    return nil;
}
- (bool)supportsCounterSampling:(NSUInteger)point {
    (void)point;
    return false;
}
@end
