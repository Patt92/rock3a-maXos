// Board probe for a MalumRock3aMetal.bundle that is NOT installed: loads the bundle executable given
// on the command line, creates its device on the registered accelerator and draws with macOS's own
// SkyLight shaders, which the plug-in translates and runs on the CPU shader back end (mfcpu).
// Checks every pixel of a 256x192 BGRA target against a CPU reference: solid, blended (+-1),
// scissored and textured quads; then a second pass that loads the target and draws an indexed quad
// from MTLBuffers (load action, index and vertex buffers that are not setBytes data); then the solid and
// blended quads into an RGBA16Float target (WindowServer's compositing format), checked to 1/256; finally
// InPlaceSover (framebuffer fetch) over the first target, written to $MFCPU_PROBE_DUMP for comparing the CPU
// and GPU runs byte by byte. Never calls Metal's device discovery, so the installed bundle stays
// unloaded and the two bundles' classes cannot mix.
//   rock3a-mfcpu-probe <bundle>/Contents/MacOS/MalumRock3aMetal
// Built with the macOS SDK: scripts/build-rock3a-mfcpu-probe.py.
#import <Foundation/Foundation.h>
#import <IOKit/IOKitLib.h>
#import <Metal/Metal.h>
#include <dlfcn.h>
#include <stdio.h>
#include <stdlib.h>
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

/* Every pixel of `got` against `expect`; the blended rectangle may be off by one. */
static unsigned compare(unsigned *fx, unsigned *fy) {
    unsigned bad = 0;
    for (unsigned y = 0; y < H; ++y)
        for (unsigned x = 0; x < W; ++x) {
            const unsigned slack = (x >= 70 && x < 170 && y >= 50 && y < 130) ? 1 : 0;
            for (int s = 0; s < 32; s += 8) {
                const int d = (int)((got[y][x] >> s) & 255) - (int)((expect[y][x] >> s) & 255);
                if (d > (int)slack || -d > (int)slack) {
                    if (!bad++) *fx = x, *fy = y;
                    break;
                }
            }
        }
    return bad;
}

static double now(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec + t.tv_nsec * 1e-9;
}

static id<MTLRenderPipelineState> pipeline_fmt(id<MTLDevice> dev, id<MTLLibrary> lib, NSString *vs, NSString *fs,
                                               bool color, bool blend, MTLPixelFormat format);
static id<MTLRenderPipelineState> pipeline(id<MTLDevice> dev, id<MTLLibrary> lib, NSString *vs, NSString *fs,
                                           bool color, bool blend) {
    return pipeline_fmt(dev, lib, vs, fs, color, blend, MTLPixelFormatBGRA8Unorm);
}

static float half_to_float(uint16_t h) {
    const unsigned e = (h >> 10) & 31, m = h & 1023;
    const float v = e == 0 ? m / 16777216.0f : (1.0f + m / 1024.0f) * (float)(1u << e) / 32768.0f;
    return (h & 0x8000) ? -v : v;
}

static id<MTLRenderPipelineState> pipeline_fmt(id<MTLDevice> dev, id<MTLLibrary> lib, NSString *vs, NSString *fs,
                                               bool color, bool blend, MTLPixelFormat format) {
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
    d.colorAttachments[0].pixelFormat = format;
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
    unsigned fx = 0, fy = 0, bad = compare(&fx, &fy);
    if (bad)
        return printf("FAIL %u pixels differ, first (%u,%u) got %08x expected %08x\n", bad, fx, fy, got[fy][fx],
                      expect[fy][fx]), 1;
    printf("PASS solid, blended, scissored and textured quads, %u pixels against the CPU reference\n", W * H);

    /* second pass: load the target, an indexed quad from buffers */
    const float yellow[4] = {1, 1, 0, 1};
    rect(v, 100, 140, 160, 180, yellow); /* corners 0, 1, 2 and 4 of the six */
    float quad[4][6];
    memcpy(quad[0], v, 24);
    memcpy(quad[1], v + 6, 24);
    memcpy(quad[2], v + 12, 24);
    memcpy(quad[3], v + 24, 24);
    static const uint16_t idx[6] = {0, 1, 2, 1, 3, 2};
    id<MTLBuffer> vb = [[dev newBufferWithBytes:quad length:sizeof quad options:MTLResourceStorageModeShared] autorelease];
    id<MTLBuffer> ib = [[dev newBufferWithBytes:idx length:sizeof idx options:MTLResourceStorageModeShared] autorelease];
    if (!vb || !ib) return printf("FAIL buffers\n"), 1;
    pass.colorAttachments[0].loadAction = MTLLoadActionLoad;
    const double t3 = now();
    cb = [q commandBuffer];
    enc = [cb renderCommandEncoderWithDescriptor:pass];
    [enc setVertexBytes:mvp length:sizeof mvp atIndex:1];
    [enc setRenderPipelineState:solid];
    [enc setVertexBuffer:vb offset:0 atIndex:0];
    [enc drawIndexedPrimitives:MTLPrimitiveTypeTriangle indexCount:6 indexType:MTLIndexTypeUInt16 indexBuffer:ib
             indexBufferOffset:0];
    [enc endEncoding];
    [cb commit];
    [cb waitUntilCompleted];
    if (cb.status != MTLCommandBufferStatusCompleted)
        return printf("FAIL second command buffer status %lu: %s\n", (unsigned long)cb.status,
                      cb.error.description.UTF8String), 1;
    fill(100, 140, 160, 180, bgra(255, 255, 0, 255));
    [target getBytes:got bytesPerRow:W * 4 fromRegion:MTLRegionMake2D(0, 0, W, H) mipmapLevel:0];
    bad = compare(&fx, &fy);
    if (bad)
        return printf("FAIL load pass: %u pixels differ, first (%u,%u) got %08x expected %08x\n", bad, fx, fy,
                      got[fy][fx], expect[fy][fx]), 1;
    printf("PASS loaded target plus an indexed quad from buffers (%.1f ms), %u pixels\n", (now() - t3) * 1e3, W * H);

    /* RGBA16Float: cleared blue, a red quad, a premultiplied half-green quad over it */
    id<MTLRenderPipelineState> solid16 =
        pipeline_fmt(dev, lib, @"SimpleColorVertex", @"SimpleColorFragment", true, false, MTLPixelFormatRGBA16Float);
    id<MTLRenderPipelineState> over16 =
        pipeline_fmt(dev, lib, @"SimpleColorVertex", @"SimpleColorFragment", true, true, MTLPixelFormatRGBA16Float);
    MTLTextureDescriptor *hd = [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:MTLPixelFormatRGBA16Float
                                                                                  width:W
                                                                                 height:H
                                                                              mipmapped:NO];
    hd.usage = MTLTextureUsageRenderTarget | MTLTextureUsageShaderRead;
    hd.storageMode = MTLStorageModeShared;
    id<MTLTexture> half = [[dev newTextureWithDescriptor:hd] autorelease];
    if (!solid16 || !over16 || !half) return printf("FAIL RGBA16Float resources\n"), 1;
    pass.colorAttachments[0].texture = half;
    pass.colorAttachments[0].loadAction = MTLLoadActionClear;
    const double t4 = now();
    cb = [q commandBuffer];
    enc = [cb renderCommandEncoderWithDescriptor:pass];
    [enc setVertexBytes:mvp length:sizeof mvp atIndex:1];
    [enc setRenderPipelineState:solid16];
    [enc setVertexBytes:v length:rect(v, 20, 10, 120, 90, red) atIndex:0];
    [enc drawPrimitives:MTLPrimitiveTypeTriangle vertexStart:0 vertexCount:6];
    [enc setRenderPipelineState:over16];
    [enc setVertexBytes:v length:rect(v, 70, 50, 170, 130, half_green) atIndex:0];
    [enc drawPrimitives:MTLPrimitiveTypeTriangle vertexStart:0 vertexCount:6];
    [enc endEncoding];
    [cb commit];
    [cb waitUntilCompleted];
    if (cb.status != MTLCommandBufferStatusCompleted)
        return printf("FAIL RGBA16Float command buffer status %lu\n", (unsigned long)cb.status), 1;
    static uint16_t hgot[H][W][4];
    [half getBytes:hgot bytesPerRow:W * 8 fromRegion:MTLRegionMake2D(0, 0, W, H) mipmapLevel:0];
    unsigned hbad = 0;
    for (unsigned y = 0; y < H; ++y)
        for (unsigned x = 0; x < W; ++x) {
            float want[4] = {0, 0, 1, 1};
            if (x >= 20 && x < 120 && y >= 10 && y < 90) memcpy(want, red, sizeof(want));
            if (x >= 70 && x < 170 && y >= 50 && y < 130)
                for (int c = 0; c < 4; ++c) want[c] = half_green[c] + want[c] * (1 - half_green[3]);
            for (int c = 0; c < 4; ++c) {
                const float d = half_to_float(hgot[y][x][c]) - want[c];
                if (d > 1 / 256.0f || -d > 1 / 256.0f) {
                    if (!hbad++)
                        printf("first RGBA16Float difference at (%u,%u) channel %d: got %f expected %f\n", x, y, c,
                               half_to_float(hgot[y][x][c]), want[c]);
                    break;
                }
            }
        }
    if (hbad) return printf("FAIL RGBA16Float: %u pixels differ\n", hbad), 1;
    printf("PASS RGBA16Float clear, solid and blended quads (%.1f ms), %u pixels\n", (now() - t4) * 1e3, W * H);

    /* RGBA16Float again: load the target, then a premultiplied half-green quad over the left half */
    pass.colorAttachments[0].loadAction = MTLLoadActionLoad;
    cb = [q commandBuffer];
    enc = [cb renderCommandEncoderWithDescriptor:pass];
    [enc setVertexBytes:mvp length:sizeof mvp atIndex:1];
    [enc setRenderPipelineState:over16];
    [enc setVertexBytes:v length:rect(v, 0, 0, W / 2, H, half_green) atIndex:0];
    [enc drawPrimitives:MTLPrimitiveTypeTriangle vertexStart:0 vertexCount:6];
    [enc endEncoding];
    [cb commit];
    [cb waitUntilCompleted];
    if (cb.status != MTLCommandBufferStatusCompleted)
        return printf("FAIL RGBA16Float load pass status %lu\n", (unsigned long)cb.status), 1;
    static uint16_t hgot2[H][W][4];
    [half getBytes:hgot2 bytesPerRow:W * 8 fromRegion:MTLRegionMake2D(0, 0, W, H) mipmapLevel:0];
    hbad = 0;
    for (unsigned y = 0; y < H; ++y)
        for (unsigned x = 0; x < W; ++x)
            for (int c = 0; c < 4; ++c) {
                float want = half_to_float(hgot[y][x][c]);
                if (x < W / 2) want = half_green[c] + want * (1 - half_green[3]);
                const float d = half_to_float(hgot2[y][x][c]) - want;
                if (d > 1 / 256.0f || -d > 1 / 256.0f) {
                    if (!hbad++)
                        printf("first RGBA16Float load difference at (%u,%u) channel %d: got %f expected %f\n", x, y,
                               c, half_to_float(hgot2[y][x][c]), want);
                    break;
                }
            }
    if (hbad) return printf("FAIL RGBA16Float load pass: %u pixels differ\n", hbad), 1;
    printf("PASS RGBA16Float loaded and blended over, %u pixels\n", W * H);

    /* WindowServer's downsample: render into mip level 1 of an RGBA16Float texture (load action) while
     * sampling level 0 of the same texture with a linear sampler. Level 0 holds a horizontal ramp; level 1
     * must hold the ramp at half resolution (checked to 1/64). */
    id<MTLRenderPipelineState> tex16 =
        pipeline_fmt(dev, lib, @"SimpleVertex", @"SimpleTextureFragment", false, false, MTLPixelFormatRGBA16Float);
    MTLTextureDescriptor *md = [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:MTLPixelFormatRGBA16Float
                                                                                  width:128
                                                                                 height:64
                                                                              mipmapped:YES];
    md.mipmapLevelCount = 2;
    md.usage = MTLTextureUsageRenderTarget | MTLTextureUsageShaderRead;
    md.storageMode = MTLStorageModeShared;
    id<MTLTexture> mip = [[dev newTextureWithDescriptor:md] autorelease];
    MTLSamplerDescriptor *ld = [[MTLSamplerDescriptor new] autorelease];
    ld.minFilter = ld.magFilter = MTLSamplerMinMagFilterLinear;
    id<MTLSamplerState> linear = [[dev newSamplerStateWithDescriptor:ld] autorelease];
    if (!tex16 || !mip || !linear) return printf("FAIL downsample resources\n"), 1;
    static uint16_t ramp[64][128][4], small[32][64][4];
    for (unsigned y = 0; y < 64; ++y)
        for (unsigned x = 0; x < 128; ++x) {
            const uint16_t one = 0x3c00, zero = 0;
            const float r = x / 128.0f;
            /* half of r: exact for these values (multiples of 1/128) */
            uint16_t hr = 0;
            if (r > 0) {
                int e = 0;
                float m = r;
                while (m < 1) m *= 2, e--;
                hr = (uint16_t)((e + 15) << 10 | (unsigned)((m - 1) * 1024));
            }
            ramp[y][x][0] = hr, ramp[y][x][1] = zero, ramp[y][x][2] = zero, ramp[y][x][3] = one;
        }
    [mip replaceRegion:MTLRegionMake2D(0, 0, 128, 64) mipmapLevel:0 withBytes:ramp bytesPerRow:128 * 8];
    MTLRenderPassDescriptor *mp = [MTLRenderPassDescriptor renderPassDescriptor];
    mp.colorAttachments[0].texture = mip;
    mp.colorAttachments[0].level = 1;
    mp.colorAttachments[0].loadAction = MTLLoadActionLoad;
    mp.colorAttachments[0].storeAction = MTLStoreActionStore;
    const float ident[16] = {1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1};
    float full_quad[4 * 6];
    rect(full_quad, -1, -1, 1, 1, NULL);
    cb = [q commandBuffer];
    enc = [cb renderCommandEncoderWithDescriptor:mp];
    [enc setRenderPipelineState:tex16];
    [enc setVertexBytes:ident length:sizeof ident atIndex:1];
    [enc setVertexBytes:full_quad length:sizeof full_quad atIndex:0];
    [enc setFragmentTexture:mip atIndex:0];
    [enc setFragmentSamplerState:linear atIndex:0];
    [enc drawPrimitives:MTLPrimitiveTypeTriangle vertexStart:0 vertexCount:6];
    [enc endEncoding];
    [cb commit];
    [cb waitUntilCompleted];
    if (cb.status != MTLCommandBufferStatusCompleted)
        return printf("FAIL downsample status %lu\n", (unsigned long)cb.status), 1;
    [mip getBytes:small bytesPerRow:64 * 8 fromRegion:MTLRegionMake2D(0, 0, 64, 32) mipmapLevel:1];
    unsigned dbad = 0;
    for (unsigned y = 0; y < 32; ++y)
        for (unsigned x = 0; x < 64; ++x) {
            const float want = (2 * x + 0.5f) / 128.0f, got_r = half_to_float(small[y][x][0]);
            if (got_r - want > 1 / 64.0f || want - got_r > 1 / 64.0f) {
                if (!dbad++) printf("first downsample difference at (%u,%u): red %f expected %f\n", x, y, got_r, want);
            }
        }
    if (dbad) return printf("FAIL downsample into mip level 1: %u pixels differ\n", dbad), 1;
    printf("PASS RGBA16Float downsample into mip level 1 of the sampled texture, %u pixels\n", 64 * 32);

    /* framebuffer fetch: InPlaceSover over the BGRA target loaded from the passes above */
    const char *dump = getenv("MFCPU_PROBE_DUMP");
    id<MTLRenderPipelineState> sover = pipeline(dev, lib, @"SimpleVertex", @"InPlaceSover", false, false);
    if (!sover) return printf("FAIL InPlaceSover pipeline\n"), 1;
    pass.colorAttachments[0].texture = target;
    pass.colorAttachments[0].loadAction = MTLLoadActionLoad;
    cb = [q commandBuffer];
    enc = [cb renderCommandEncoderWithDescriptor:pass];
    [enc setRenderPipelineState:sover];
    [enc setVertexBytes:mvp length:sizeof mvp atIndex:1];
    [enc setFragmentTexture:image atIndex:0];
    [enc setFragmentSamplerState:sampler atIndex:0];
    [enc setVertexBytes:v length:rect(v, 40, 40, 200, 160, NULL) atIndex:0];
    [enc drawPrimitives:MTLPrimitiveTypeTriangle vertexStart:0 vertexCount:6];
    [enc endEncoding];
    [cb commit];
    [cb waitUntilCompleted];
    if (cb.status != MTLCommandBufferStatusCompleted)
        return printf("FAIL InPlaceSover status %lu\n", (unsigned long)cb.status), 1;
    [target getBytes:got bytesPerRow:W * 4 fromRegion:MTLRegionMake2D(0, 0, W, H) mipmapLevel:0];
    if (dump) {
        FILE *f = fopen(dump, "wb");
        if (!f || fwrite(got, sizeof(got), 1, f) != 1) return printf("FAIL writing %s\n", dump), 1;
        fclose(f);
    }
    printf("PASS InPlaceSover drawn (framebuffer fetch)%s%s\n", dump ? ", written to " : "", dump ? dump : "");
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
