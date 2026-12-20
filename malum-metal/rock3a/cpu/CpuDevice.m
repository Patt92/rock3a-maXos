// Principal class of MalumRock3aMetal.bundle: the Pi plug-in's Metal device (MalumV3DMetal.m,
// included unchanged) with its V3D GPU never started. The RK3568 has no V3D:
//   - the 3D/2D engine context (malum_initialize) is never set up, the V3D GPU is never probed;
//   - AIR compute and render pipelines (mfcs/mfrp) run on the CPU shader back end mfcpu
//     (rock3a/cpu/mfcpu_*.c). With it, gDev.conn is MALUM_ROCK3A_CPU_CONN: cpu_bo.c answers the
//     plug-in's buffer requests with host memory registered for mfcpu, so buffers, textures and
//     imported IOSurfaces get the handles and addresses mfcs/mfrp bind. Applications allocate
//     their buffers that way (useHwBo); WindowServer keeps host buffers and mirrors them on use.
//   - Without the back end (mfcpu_absent.c) gDev.conn stays 0: buffers live in host memory or
//     their IOSurface, AIR pipelines are declined and draws take the CPU compositor;
//   - V3D jobs, the GPU info and the Pi display shortcuts (direct scanout, display-directed swaps)
//     have no CPU equivalent: cpu_bo.c refuses them and the plug-in keeps its CPU paths.
// WindowServer presents through IOMobileFramebuffer SwapSubmit (malum-kext/rock3a/mfb_rk3568.cpp).
#include "cpu_bo.h"
#include "../../MalumV3DMetal.m"

extern int access(const char *path, int mode);

// Renderer contract published by the kernel service (malum-kext/rock3a/accel_rk3568.hpp kRenderer).
static const char kRock3aRenderer[] = "cpu-software-v1";
// WindowServer gets this device only after an explicit opt-in on the board.
static const char kRock3aWindowServerOptIn[] = "/private/var/db/malum-rock3a-ws-metal";

static bool rock3a_renderer_matches(mach_port_t port) {
    id value = (id)IORegistryEntryCreateCFProperty(port, (void *)@"MalumRenderer", NULL, 0u);
    if (!value) return false;
    const char *text = [value respondsToSelector:@selector(UTF8String)] ? [value UTF8String] : NULL;
    const bool ok = text && !strcmp(text, kRock3aRenderer);
    CFRelease(value);
    return ok;
}

@interface MalumRock3aMTLDevice : RavynV3DMTLDevice
@end

@implementation MalumRock3aMTLDevice
// -initWithAcceleratorPort: (RavynV3DMTLDevice) forwards here with options 0.
- (instancetype)initWithAcceleratorPort:(mach_port_t)port options:(uint64_t)options {
    (void)options;
    // No [self release] before [super init]: -[_MTLDevice dealloc] expects initialized ivars.
    if (!rock3a_renderer_matches(port)) return nil;
    const char *prog = getprogname();
    if (prog && !strcmp(prog, "WindowServer")) {
        if (access(kRock3aWindowServerOptIn, 0) != 0) return nil;
        gDev.isWindowServer = 1;
        gIsWindowServer = 1;
    } else if (getenv("MALUM_NO_METAL_APP")) {
        return nil;
    }
    self = [super init]; // _MTLDevice; RavynV3DMTLDevice has no -init of its own
    if (!self) return nil;
    gDev.accelPort = port;
    if (IORegistryEntryGetRegistryEntryID(port, &gDev.registryID) != KERN_SUCCESS) gDev.registryID = 0;
    if (!gDev.conn && mfcs_init(0)) gDev.conn = MALUM_ROCK3A_CPU_CONN; // mfcpu is in this bundle
    gDev.useHwBo = gDev.conn && !gDev.isWindowServer && !getenv("MALUM_CPU_ONLY");
    return self;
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
@end
