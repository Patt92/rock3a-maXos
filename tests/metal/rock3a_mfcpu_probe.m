// Board probe for a MalumRock3aMetal.bundle that is NOT installed: loads the bundle executable given
// on the command line, creates its device on the registered accelerator and draws with macOS's own
// SkyLight shaders, which the plug-in translates and runs on the CPU shader back end (mfcpu).
// Checks every pixel of a 256x192 BGRA target against a CPU reference: solid, blended (+-1),
// scissored and textured quads. Never calls Metal's device discovery, so the installed bundle stays
// unloaded and the two bundles' classes cannot mix.
//   rock3a-mfcpu-probe <bundle>/Contents/MacOS/MalumRock3aMetal
// Built with the macOS SDK: scripts/build-rock3a-mfcpu-probe.py.
#import <Foundation/Foundation.h>
#import <IOKit/IOKitLib.h>
#import <Metal/Metal.h>
#include <dlfcn.h>
#include <stdio.h>
#include <string.h>
#include <time.h>

enum { W = 256, H = 192, kTex = 16 };
static const char kSkyLight[] =
    "/System/Library/PrivateFrameworks/SkyLight.framework/Versions/A/Resources/SkyLightShaders.air64.metallib";
static uint32_t expect[H][W], got[H][W];

@interface NSObject (Rock3aProbe)
- (instancetype)initWithAcceleratorPort:(mach_port_t)port options:(uint64_t)options;
@end

static uint32_t bgra(unsigned r, unsigned g, unsigned b, unsigned a) { return a << 24 | r << 16 | g << 8 | b; }

static void fill(unsigned x0, unsigned y0, unsigned x1, unsigned y1, uint32_t value) {
    for (unsigned y = y0; y < y1; ++y)
        for (unsigned x = x0; x < x1; ++x) expect[y][x] = value;
}

static double now(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec + t.tv_nsec * 1e-9;
}

static id<MTLRenderPipelineState> pipeline(id<MTLDevice> dev, id<MTLLibrary> lib, NSString *vs, NSString *fs,
                                           bool color, bool blend) {
    MTLRenderPipelineDescriptor *d = [[MTLRenderPipelineDescriptor new] autorelease];
    d.vertexFunction = [[lib newFunctionWithName:vs] autorelease];
    d.fragmentFunction = [[lib newFunctionWithName:fs] autorelease];
    if (!d.vertexFunction || !d.fragmentFunction) return nil;
    MTLVertexDescriptor *vd = d.vertexDescriptor;
    vd.attributes[0].format = color ? MTLVertexFormatFloat4 : MTLVertexFormatFloat2;
    vd.attributes[0].offset = 0;
    vd.attributes[0].bufferIndex = 0;
    vd.attributes[1].format = MTLVertexFormatFloat2;
    vd.attributes[1].offset = color ? 16 : 8;
    vd.attributes[1].bufferIndex = 0;
    vd.layouts[0].stride = color ? 24 : 16;
    d.colorAttachments[0].pixelFormat = MTLPixelFormatBGRA8Unorm;
    if (blend) {
        d.colorAttachments[0].blendingEnabled = YES;
        d.colorAttachments[0].sourceRGBBlendFactor = MTLBlendFactorOne;
        d.colorAttachments[0].sourceAlphaBlendFactor = MTLBlendFactorOne;
        d.colorAttachments[0].destinationRGBBlendFactor = MTLBlendFactorOneMinusSourceAlpha;
        d.colorAttachments[0].destinationAlphaBlendFactor = MTLBlendFactorOneMinusSourceAlpha;
    }
    NSError *error = nil;
    id<MTLRenderPipelineState> p = [dev newRenderPipelineStateWithDescriptor:d error:&error];
    if (!p) printf("FAIL pipeline %s/%s: %s\n", vs.UTF8String, fs.UTF8String, error.description.UTF8String);
    return [p autorelease];
}

static NSUInteger rect(float *v, float x0, float y0, float x1, float y1, const float *rgba) {
    const float corner[6][4] = {{x0, y0, 0, 0}, {x1, y0, 1, 0}, {x0, y1, 0, 1},
                                {x1, y0, 1, 0}, {x1, y1, 1, 1}, {x0, y1, 0, 1}};
    for (int i = 0; i < 6; ++i) {
        if (rgba) {
            memcpy(v, rgba, 16);
            memcpy(v + 4, corner[i], 8);
            v += 6;
        } else {
            memcpy(v, corner[i], 16);
            v += 4;
        }
    }
    return rgba ? 6 * 24 : 6 * 16;
}

static int run(id<MTLDevice> dev) {
    NSError *error = nil;
    const double t0 = now();
    id<MTLLibrary> lib = [[dev newLibraryWithURL:[NSURL fileURLWithPath:@(kSkyLight)] error:&error] autorelease];
    if (!lib) return printf("FAIL SkyLight library: %s\n", error.description.UTF8String), 1;
    id<MTLRenderPipelineState> solid = pipeline(dev, lib, @"SimpleColorVertex", @"SimpleColorFragment", true, false);
    id<MTLRenderPipelineState> over = pipeline(dev, lib, @"SimpleColorVertex", @"SimpleColorFragment", true, true);
    id<MTLRenderPipelineState> textured = pipeline(dev, lib, @"SimpleVertex", @"SimpleTextureFragment", false, false);
    if (!solid || !over || !textured) return 1;
    const double t1 = now();
    printf("PASS three SkyLight pipelines (%.0f ms)\n", (t1 - t0) * 1e3);

    MTLTextureDescriptor *td = [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:MTLPixelFormatBGRA8Unorm
                                                                                  width:W
                                                                                 height:H
                                                                              mipmapped:NO];
    td.usage = MTLTextureUsageRenderTarget | MTLTextureUsageShaderRead;
    td.storageMode = MTLStorageModeShared;
    id<MTLTexture> target = [[dev newTextureWithDescriptor:td] autorelease];
    MTLTextureDescriptor *sd = [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:MTLPixelFormatBGRA8Unorm
                                                                                  width:kTex
                                                                                 height:kTex
                                                                              mipmapped:NO];
    sd.usage = MTLTextureUsageShaderRead;
    id<MTLTexture> image = [[dev newTextureWithDescriptor:sd] autorelease];
    id<MTLSamplerState> sampler = [[dev newSamplerStateWithDescriptor:[[MTLSamplerDescriptor new] autorelease]] autorelease];
    if (!target || !image || !sampler) return printf("FAIL resources\n"), 1;
    static uint32_t texels[kTex][kTex];
    for (unsigned y = 0; y < kTex; ++y)
        for (unsigned x = 0; x < kTex; ++x) texels[y][x] = bgra(x * 16, y * 16, 255 - x * 8, 255);
    [image replaceRegion:MTLRegionMake2D(0, 0, kTex, kTex) mipmapLevel:0 withBytes:texels bytesPerRow:kTex * 4];

    MTLRenderPassDescriptor *pass = [MTLRenderPassDescriptor renderPassDescriptor];
    pass.colorAttachments[0].texture = target;
    pass.colorAttachments[0].loadAction = MTLLoadActionClear;
    pass.colorAttachments[0].storeAction = MTLStoreActionStore;
    pass.colorAttachments[0].clearColor = MTLClearColorMake(0, 0, 1, 1);
    const float mvp[16] = {2.0f / W, 0, 0, 0, 0, -2.0f / H, 0, 0, 0, 0, 1, 0, -1, 1, 0, 1};
    const float red[4] = {1, 0, 0, 1}, half_green[4] = {0, 128 / 255.0f, 0, 128 / 255.0f}, white[4] = {1, 1, 1, 1};
    float v[36];
    id<MTLCommandQueue> q = [[dev newCommandQueue] autorelease];
    id<MTLCommandBuffer> cb = [q commandBuffer];
    id<MTLRenderCommandEncoder> enc = [cb renderCommandEncoderWithDescriptor:pass];
    [enc setVertexBytes:mvp length:sizeof mvp atIndex:1];
    [enc setRenderPipelineState:solid];
    [enc setVertexBytes:v length:rect(v, 20, 10, 120, 90, red) atIndex:0];
    [enc drawPrimitives:MTLPrimitiveTypeTriangle vertexStart:0 vertexCount:6];
    [enc setRenderPipelineState:over];
    [enc setVertexBytes:v length:rect(v, 70, 50, 170, 130, half_green) atIndex:0];
    [enc drawPrimitives:MTLPrimitiveTypeTriangle vertexStart:0 vertexCount:6];
    [enc setRenderPipelineState:solid];
    [enc setScissorRect:(MTLScissorRect){200, 20, 20, 20}];
    [enc setVertexBytes:v length:rect(v, 180, 0, 250, 80, white) atIndex:0];
    [enc drawPrimitives:MTLPrimitiveTypeTriangle vertexStart:0 vertexCount:6];
    [enc setScissorRect:(MTLScissorRect){0, 0, W, H}];
    [enc setRenderPipelineState:textured];
    [enc setFragmentTexture:image atIndex:0];
    [enc setFragmentSamplerState:sampler atIndex:0];
    [enc setVertexBytes:v length:rect(v, 200, 150, 200 + kTex, 150 + kTex, NULL) atIndex:0];
    [enc drawPrimitives:MTLPrimitiveTypeTriangle vertexStart:0 vertexCount:6];
    [enc endEncoding];
    [cb commit];
    [cb waitUntilCompleted];
    const double t2 = now();
    if (cb.status != MTLCommandBufferStatusCompleted)
        return printf("FAIL command buffer status %lu: %s\n", (unsigned long)cb.status,
                      cb.error.description.UTF8String), 1;
    printf("PASS command buffer completed (%.1f ms)\n", (t2 - t1) * 1e3);

    fill(0, 0, W, H, bgra(0, 0, 255, 255));
    fill(20, 10, 120, 90, bgra(255, 0, 0, 255));
    for (unsigned y = 50; y < 130; ++y)
        for (unsigned x = 70; x < 170; ++x) {
            const uint32_t d = expect[y][x];
            const unsigned keep = 255 - 128;
            expect[y][x] = bgra(((d >> 16) & 255) * keep / 255, 128 + ((d >> 8) & 255) * keep / 255,
                                (d & 255) * keep / 255, 128 + (d >> 24) * keep / 255);
        }
    fill(200, 20, 220, 40, bgra(255, 255, 255, 255));
    for (unsigned y = 0; y < kTex; ++y)
        for (unsigned x = 0; x < kTex; ++x) expect[150 + y][200 + x] = texels[y][x];
    [target getBytes:got bytesPerRow:W * 4 fromRegion:MTLRegionMake2D(0, 0, W, H) mipmapLevel:0];
    unsigned bad = 0, fx = 0, fy = 0;
    for (unsigned y = 0; y < H; ++y)
        for (unsigned x = 0; x < W; ++x) {
            const unsigned slack = (x >= 70 && x < 170 && y >= 50 && y < 130) ? 1 : 0;
            for (int s = 0; s < 32; s += 8) {
                const int d = (int)((got[y][x] >> s) & 255) - (int)((expect[y][x] >> s) & 255);
                if (d > (int)slack || -d > (int)slack) {
                    if (!bad++) fx = x, fy = y;
                    break;
                }
            }
        }
    if (bad)
        return printf("FAIL %u pixels differ, first (%u,%u) got %08x expected %08x\n", bad, fx, fy, got[fy][fx],
                      expect[fy][fx]), 1;
    printf("PASS solid, blended, scissored and textured quads, %u pixels against the CPU reference\n", W * H);
    return 0;
}

int main(int argc, char **argv) {
    if (argc != 2) return fprintf(stderr, "usage: %s <bundle>/Contents/MacOS/MalumRock3aMetal\n", argv[0]), 2;
    @autoreleasepool {
        if (!dlopen(argv[1], RTLD_NOW)) return printf("FAIL dlopen: %s\n", dlerror()), 1;
        Class cls = NSClassFromString(@"MalumRock3aMTLDevice");
        io_service_t svc =
            IOServiceGetMatchingService(kIOMainPortDefault, IOServiceMatching("MalumRock3aAccelerator"));
        if (!cls || !svc) return printf("FAIL class %p accelerator %u\n", (void *)cls, svc), 1;
        id<MTLDevice> dev = (id<MTLDevice>)[[cls alloc] initWithAcceleratorPort:svc options:0];
        if (!dev) return printf("FAIL device\n"), 1;
        printf("device: %s (%s)\n", dev.name.UTF8String, object_getClassName(dev));
        const int rc = run(dev);
        [dev release];
        return rc;
    }
}
