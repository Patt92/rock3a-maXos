// Exercise a local software adapter against the board's real Metal.framework descriptors.
// This does not register a device or replace either Metal device discovery entry point.
#include "rock3a/Device.h"
#include "rock3a-raster.h"

#define REQUIRE(x)                                                                                           \
    do {                                                                                                     \
        if (!(x)) {                                                                                          \
            fprintf(stderr, "FAIL Metal adapter line %d: %s\n", __LINE__, #x);                               \
            return false;                                                                                    \
        }                                                                                                    \
    } while (0)

static bool probe(R3Device *device, IOSurfaceRef surface) {
    MTLTextureDescriptor *desc = [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:80
                                                                                    width:R3_WIDTH
                                                                                   height:R3_HEIGHT
                                                                                mipmapped:false];
    REQUIRE(desc);
    desc.resourceOptions = 0;
    desc.usage = 4;
    R3Texture *target = [[device newTextureWithDescriptor:desc iosurface:surface plane:0] autorelease];
    REQUIRE(target && [target device] == device);
    REQUIRE(![device newTextureWithDescriptor:desc iosurface:surface plane:1]);
    desc.pixelFormat = 70;
    REQUIRE(![device newTextureWithDescriptor:desc]);
    desc.pixelFormat = 80;
    R3Queue *q = [[device newCommandQueue] autorelease];
    REQUIRE(q && [q device] == device);
    MTLRenderPassDescriptor *pass = [MTLRenderPassDescriptor renderPassDescriptor];
    REQUIRE(pass);
    MTLRenderPassColorAttachmentDescriptor *color = pass.colorAttachments[0];
    color.texture = target;
    REQUIRE(color.texture == target);
    color.loadAction = 2;
    color.storeAction = 1;
    color.clearColor = (MTLClearColor){1, 0, 0, 1};
    R3Commands *bad = [q commandBuffer];
    REQUIRE(bad && [bad renderCommandEncoderWithDescriptor:pass]);
    [bad commit];
    REQUIRE([bad status] == 5 && [bad error]);
    color.loadAction = 1;
    bad = [q commandBuffer];
    REQUIRE(![bad renderCommandEncoderWithDescriptor:pass] && [bad status] == 5 && [bad error]);
    color.loadAction = 2;
    puts("PASS invalid format, plane, load action and unfinished encoder rejected");

    MTLRegion pixel = {{0, 0, 0}, {1, 1, 1}};
    uint32_t sentinel = 0xff112233, result = 0;
    [target replaceRegion:pixel mipmapLevel:0 withBytes:&sentinel bytesPerRow:4];
    R3Commands *cb = [q commandBuffer];
    R3Encoder *render = [cb renderCommandEncoderWithDescriptor:pass];
    REQUIRE(render && ![cb status]);
    [render endEncoding];
    color.clearColor = (MTLClearColor){0, 1, 0, 1};
    [target getBytes:&result bytesPerRow:4 fromRegion:pixel mipmapLevel:0];
    REQUIRE(result == sentinel);
    [cb commit];
    [cb waitUntilCompleted];
    REQUIRE([cb status] == 4 && ![cb error]);
    [target getBytes:&result bytesPerRow:4 fromRegion:pixel mipmapLevel:0];
    REQUIRE(result == 0xffff0000);
    puts("PASS deferred clear, descriptor snapshot and readback");

    enum { W = R3_WIDTH, H = R3_HEIGHT };
    const size_t pitch = W * 4, bytes = pitch * H;
    static uint32_t cpu[H][W], output[H][W];
    const MTLRegion region = {{0, 0, 0}, {W, H, 1}};
    const unsigned frame = 6;
    r3_inputs(0);
    r3_inputs(frame);
    REQUIRE(r3_raster((uint8_t *)cpu, pitch, bytes, frame));
    @autoreleasepool {
        R3Texture *src = [[device newTextureWithDescriptor:desc] autorelease];
        REQUIRE(src);
        REQUIRE(![src transfer:cpu pitch:pitch - 1 region:region level:0 upload:true]);
        REQUIRE(![src transfer:cpu pitch:pitch region:region level:1 upload:true]);
        REQUIRE(![src transfer:cpu
                         pitch:pitch
                        region:((MTLRegion){{SIZE_MAX, 0, 0}, {1, 1, 1}})level:0
                        upload:true]);
        bad = [q commandBuffer];
        [[bad renderCommandEncoderWithDescriptor:pass] endEncoding];
        R3Encoder *outside = [bad blitCommandEncoder];
        REQUIRE(outside);
        [outside copyFromTexture:src
                     sourceSlice:0
                     sourceLevel:0
                    sourceOrigin:region.origin
                      sourceSize:region.size
                       toTexture:target
                destinationSlice:0
                destinationLevel:0
               destinationOrigin:((MTLOrigin){1, 0, 0})];
        [outside endEncoding];
        [bad commit];
        REQUIRE([bad status] == 5 && [bad error]);
        result = 0;
        [target getBytes:&result bytesPerRow:4 fromRegion:pixel mipmapLevel:0];
        REQUIRE(result == 0xffff0000);
        puts("PASS invalid pitch/level/overflow and oversized copy rejected before clear");
        [src replaceRegion:region mipmapLevel:0 withBytes:cpu bytesPerRow:pitch];
        cb = [[q commandBuffer] retain];
        render = [cb renderCommandEncoderWithDescriptor:pass];
        REQUIRE(render);
        [render endEncoding];
        R3Encoder *blit = [cb blitCommandEncoder];
        REQUIRE(blit);
        // Copy an inset, not a full overwrite. A one-pixel error at any edge is visible to the reference.
        const MTLOrigin origin = {64, 48, 0};
        const MTLSize size = {W - 128, H - 96, 1};
        [blit copyFromTexture:src
                  sourceSlice:0
                  sourceLevel:0
                 sourceOrigin:origin
                   sourceSize:size
                    toTexture:target
             destinationSlice:0
             destinationLevel:0
            destinationOrigin:origin];
        [blit endEncoding];
    } // drain the source and encoder references before commit
    [cb autorelease];
    color.texture = nil;
    [cb commit];
    [cb waitUntilCompleted];
    REQUIRE([cb status] == 4 && ![cb error]);
    [target getBytes:output bytesPerRow:pitch fromRegion:region mipmapLevel:0];
    for (unsigned y = 0; y < H; ++y)
        for (unsigned x = 0; x < W; ++x) {
            if (x < 64 || x >= W - 64 || y < 48 || y >= H - 48) {
                REQUIRE(output[y][x] == 0xff00ff00);
                output[y][x] = 0xff08182d;
            }
        }
    REQUIRE(!r3_diff((const uint8_t *)output, pitch, frame));
    puts("PASS clear + inset blit, 2073600 pixels, retained source, shared BGRA IOSurface");
    return true;
}

// --- Draws through the system device (MalumRock3aMetal.bundle: the Pi CPU compositor) ---
// The CPU compositor runs no shader code: it selects a renderer by the SkyLight function names
// (malum_rv_classify in MalumV3DMetal.m). SimpleColorVertex/SimpleColorFragment: attr0 float4
// colour, attr1 float2 position. SimpleVertex + a "Texture" fragment: attr0 float2 position, attr1
// float2 texture coordinate, texture 0. Both take the MVP (float4x4) at vertex buffer 1.
typedef struct MTLScissorRect {
    NSUInteger x, y, width, height;
} MTLScissorRect;
@interface MTLRenderPipelineDescriptor : NSObject
- (id)colorAttachments;
@end
@interface MTLSamplerDescriptor : NSObject
@end
@interface NSObject (Rock3aDrawProbe)
- (id)newDefaultLibrary;
- (id)newFunctionWithName:(NSString *)name;
- (id)newRenderPipelineStateWithDescriptor:(id)desc error:(NSError **)error;
- (id)newSamplerStateWithDescriptor:(id)desc;
- (id)newSharedEvent;
- (uint64_t)signaledValue;
- (void)setVertexFunction:(id)function;
- (void)setFragmentFunction:(id)function;
- (id)vertexDescriptor;
- (id)attributes;
- (id)layouts;
- (id)objectAtIndexedSubscript:(NSUInteger)index;
- (void)setFormat:(NSUInteger)format;
- (void)setOffset:(NSUInteger)offset;
- (void)setBufferIndex:(NSUInteger)index;
- (void)setStride:(NSUInteger)stride;
- (void)setPixelFormat:(NSUInteger)format;
- (void)setBlendingEnabled:(bool)enabled;
- (void)setSourceRGBBlendFactor:(NSUInteger)factor;
- (void)setDestinationRGBBlendFactor:(NSUInteger)factor;
- (void)setSourceAlphaBlendFactor:(NSUInteger)factor;
- (void)setDestinationAlphaBlendFactor:(NSUInteger)factor;
- (void)setRenderPipelineState:(id)state;
- (void)setVertexBytes:(const void *)bytes length:(NSUInteger)length atIndex:(NSUInteger)index;
- (void)setFragmentTexture:(id)texture atIndex:(NSUInteger)index;
- (void)setFragmentSamplerState:(id)sampler atIndex:(NSUInteger)index;
- (void)setScissorRect:(MTLScissorRect)rect;
- (void)drawPrimitives:(NSUInteger)type vertexStart:(NSUInteger)start vertexCount:(NSUInteger)count;
- (void)encodeSignalEvent:(id)event value:(uint64_t)value;
@end

enum { kBGRA8 = 80, kFloat2 = 29, kFloat4 = 31, kTriangles = 3, kOne = 1, kOneMinusSrcAlpha = 5 };
enum { kTex = 16 };
static uint32_t expect[R3_HEIGHT][R3_WIDTH];

static id pipeline(id dev, id library, const char *vertex, const char *fragment, bool color, bool blend) {
    MTLRenderPipelineDescriptor *desc = [[[MTLRenderPipelineDescriptor alloc] init] autorelease];
    [desc setVertexFunction:[[library newFunctionWithName:[NSString stringWithUTF8String:vertex]] autorelease]];
    [desc setFragmentFunction:[[library newFunctionWithName:[NSString stringWithUTF8String:fragment]] autorelease]];
    id vd = [desc vertexDescriptor];
    id a0 = [[vd attributes] objectAtIndexedSubscript:0], a1 = [[vd attributes] objectAtIndexedSubscript:1];
    [a0 setFormat:color ? kFloat4 : kFloat2];
    [a0 setOffset:0];
    [a0 setBufferIndex:0];
    [a1 setFormat:kFloat2];
    [a1 setOffset:color ? 16 : 8];
    [a1 setBufferIndex:0];
    [[[vd layouts] objectAtIndexedSubscript:0] setStride:color ? 24 : 16];
    id att = [[desc colorAttachments] objectAtIndexedSubscript:0];
    [att setPixelFormat:kBGRA8];
    if (blend) {
        [att setBlendingEnabled:true];
        [att setSourceRGBBlendFactor:kOne];
        [att setSourceAlphaBlendFactor:kOne];
        [att setDestinationRGBBlendFactor:kOneMinusSrcAlpha];
        [att setDestinationAlphaBlendFactor:kOneMinusSrcAlpha];
    }
    NSError *error = nil;
    return [[dev newRenderPipelineStateWithDescriptor:desc error:&error] autorelease];
}

// Two triangles covering pixels [x0, x1) x [y0, y1). Colour layout: rgba, xy; texture layout: xy, uv.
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

static uint32_t bgra(unsigned r, unsigned g, unsigned b, unsigned a) {
    return a << 24 | r << 16 | g << 8 | b;
}

static void fill(unsigned x0, unsigned y0, unsigned x1, unsigned y1, uint32_t value) {
    for (unsigned y = y0; y < y1; ++y)
        for (unsigned x = x0; x < x1; ++x)
            expect[y][x] = value;
}

static bool draw_probe(id dev, IOSurfaceRef surface) {
    enum { W = R3_WIDTH, H = R3_HEIGHT };
    static uint32_t got[H][W];
    static uint32_t texels[kTex][kTex];
    id library = [[dev newDefaultLibrary] autorelease];
    REQUIRE(library);
    id solid = pipeline(dev, library, "SimpleColorVertex", "SimpleColorFragment", true, false);
    id over = pipeline(dev, library, "SimpleColorVertex", "SimpleColorFragment", true, true);
    id textured = pipeline(dev, library, "SimpleVertex", "SimpleTextureFragment", false, false);
    REQUIRE(solid && over && textured);
    MTLTextureDescriptor *desc = [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:kBGRA8
                                                                                    width:W
                                                                                   height:H
                                                                                mipmapped:false];
    desc.usage = 5; // shader read + render target
    id target = [[dev newTextureWithDescriptor:desc iosurface:surface plane:0] autorelease];
    MTLTextureDescriptor *small = [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:kBGRA8
                                                                                     width:kTex
                                                                                    height:kTex
                                                                                 mipmapped:false];
    small.usage = 1;
    id image = [[dev newTextureWithDescriptor:small] autorelease];
    id sampler = [[dev newSamplerStateWithDescriptor:[[[MTLSamplerDescriptor alloc] init] autorelease]] autorelease];
    id event = [[dev newSharedEvent] autorelease];
    REQUIRE(target && image && sampler && event);
    for (unsigned y = 0; y < kTex; ++y)
        for (unsigned x = 0; x < kTex; ++x)
            texels[y][x] = bgra(x * 16, y * 16, 255 - x * 8, 255);
    [image replaceRegion:((MTLRegion){{0, 0, 0}, {kTex, kTex, 1}}) mipmapLevel:0 withBytes:texels bytesPerRow:kTex * 4];

    MTLRenderPassDescriptor *pass = [MTLRenderPassDescriptor renderPassDescriptor];
    MTLRenderPassColorAttachmentDescriptor *color = pass.colorAttachments[0];
    color.texture = target;
    color.loadAction = 2;
    color.storeAction = 1;
    color.clearColor = (MTLClearColor){0, 0, 1, 1};
    // Pixel coordinates -> clip space, column-major like Metal's float4x4.
    const float mvp[16] = {2.0f / W, 0, 0, 0, 0, -2.0f / H, 0, 0, 0, 0, 1, 0, -1, 1, 0, 1};
    const float red[4] = {1, 0, 0, 1}, half_green[4] = {0, 128 / 255.0f, 0, 128 / 255.0f}, white[4] = {1, 1, 1, 1};
    float v[6 * 6];
    id q = [[dev newCommandQueue] autorelease];
    id cb = [q commandBuffer];
    id enc = [cb renderCommandEncoderWithDescriptor:pass];
    REQUIRE(cb && enc);
    [enc setVertexBytes:mvp length:sizeof mvp atIndex:1];
    [enc setRenderPipelineState:solid];
    [enc setVertexBytes:v length:rect(v, 100, 60, 300, 200, red) atIndex:0];
    [enc drawPrimitives:kTriangles vertexStart:0 vertexCount:6];
    [enc setRenderPipelineState:over];
    [enc setVertexBytes:v length:rect(v, 200, 120, 400, 260, half_green) atIndex:0];
    [enc drawPrimitives:kTriangles vertexStart:0 vertexCount:6];
    [enc setRenderPipelineState:solid];
    [enc setScissorRect:((MTLScissorRect){500, 300, 20, 20})];
    [enc setVertexBytes:v length:rect(v, 450, 250, 600, 400, white) atIndex:0];
    [enc drawPrimitives:kTriangles vertexStart:0 vertexCount:6];
    [enc setScissorRect:((MTLScissorRect){0, 0, W, H})];
    [enc setRenderPipelineState:textured];
    [enc setFragmentTexture:image atIndex:0];
    [enc setFragmentSamplerState:sampler atIndex:0];
    [enc setVertexBytes:v length:rect(v, 700, 500, 700 + kTex, 500 + kTex, NULL) atIndex:0];
    [enc drawPrimitives:kTriangles vertexStart:0 vertexCount:6];
    [enc endEncoding];
    [cb encodeSignalEvent:event value:1];
    [cb commit];
    [cb waitUntilCompleted];
    REQUIRE([cb status] == 4 && ![cb error]);
    REQUIRE([event signaledValue] == 1);
    puts("PASS command buffer completed, shared event signalled after commit");

    fill(0, 0, W, H, bgra(0, 0, 255, 255));
    fill(100, 60, 300, 200, bgra(255, 0, 0, 255));
    for (unsigned y = 120; y < 260; ++y)
        for (unsigned x = 200; x < 400; ++x) {
            const uint32_t d = expect[y][x];
            const unsigned keep = 255 - 128; // 1 - source alpha, in 1/255 units
            expect[y][x] = bgra(((d >> 16) & 255) * keep / 255, 128 + ((d >> 8) & 255) * keep / 255,
                                (d & 255) * keep / 255, 128 + (d >> 24) * keep / 255);
        }
    fill(500, 300, 520, 320, bgra(255, 255, 255, 255));
    for (unsigned y = 0; y < kTex; ++y)
        for (unsigned x = 0; x < kTex; ++x)
            expect[500 + y][700 + x] = texels[y][x];
    [target getBytes:got bytesPerRow:W * 4 fromRegion:((MTLRegion){{0, 0, 0}, {W, H, 1}}) mipmapLevel:0];
    unsigned bad = 0, fx = 0, fy = 0;
    for (unsigned y = 0; y < H; ++y)
        for (unsigned x = 0; x < W; ++x) {
            const uint32_t a = got[y][x], b = expect[y][x];
            // Blending rounds once per channel; everything else must match exactly.
            const unsigned slack = (x >= 200 && x < 400 && y >= 120 && y < 260) ? 1 : 0;
            bool same = true;
            for (int s = 0; s < 32; s += 8) {
                const int d = (int)((a >> s) & 255) - (int)((b >> s) & 255);
                if (d > (int)slack || -d > (int)slack) same = false;
            }
            if (!same && !bad++) fx = x, fy = y;
        }
    if (bad)
        fprintf(stderr, "FAIL draws: %u pixels differ, first (%u,%u) got %08x expected %08x\n", bad, fx, fy,
                got[fy][fx], expect[fy][fx]);
    REQUIRE(!bad);
    puts("PASS colour, blended, scissored and textured quads, 2073600 pixels against the CPU reference");
    return true;
}

extern const char *object_getClassName(id obj);

bool rock3a_metal_test(IOSurfaceRef surface) {
    @autoreleasepool {
        id devices = MTLCopyAllDevices(), primary = MTLCreateSystemDefaultDevice();
        printf("Metal.framework: enumerated=%lu default=%s\n", [devices count], primary ? "yes" : "nil");
        if (primary) printf("Metal.framework default device: %s\n", [[primary name] UTF8String]);
        [devices release];
        R3Device *dev = [[R3Device alloc] init];
        REQUIRE(dev);
        printf("Explicit process-local device: %s\n", [[dev name] UTF8String]);
        bool ok = probe(dev, surface);
        [dev release];
        if (!ok || !primary) {
            if (ok) puts("SKIP system device: Metal.framework returned none");
            [primary release];
            return ok;
        }
        // Draws through the device Metal.framework created from the registered accelerator.
        // Its classes come from MalumRock3aMetal.bundle, not from this program's copy of Device.m.
        printf("System device class: %s, name: %s\n", object_getClassName(primary), [[primary name] UTF8String]);
        ok = ![primary isKindOfClass:[R3Device class]] && draw_probe(primary, surface);
        [primary release];
        REQUIRE(ok);
        puts("PASS draws through the Metal.framework system device");
        return true;
    }
}
