// Process-local 26B131 experiment. One CPU queue, one clear pass followed by
// an optional texture blit. This is not a registered accelerator or a shader compiler.
#include "Device.h"
#include "rock3a-present.h"

@implementation R3Texture
- (R3Device *)device {
    return owner;
}
- (NSUInteger)width {
    return image.w;
}
- (NSUInteger)height {
    return image.h;
}
- (NSUInteger)depth {
    return 1;
}
- (NSUInteger)textureType {
    return 2;
}
- (NSUInteger)pixelFormat {
    return 80;
}
- (NSUInteger)usage {
    return usage;
}
- (NSUInteger)storageMode {
    return 0;
}
- (NSUInteger)sampleCount {
    return 1;
}
- (NSUInteger)mipmapLevelCount {
    return 1;
}
- (NSUInteger)arrayLength {
    return 1;
}
- (IOSurfaceRef)iosurface {
    return surface;
}
- (NSUInteger)iosurfacePlane {
    return 0;
}
- (void)dealloc {
    if (surface)
        CFRelease(surface);
    else
        free(image.data);
    [owner release];
    [super dealloc];
}
// Caller owns a sufficiently large, disjoint host buffer for the duration of this synchronous transfer.
- (bool)transfer:(void *)bytes
           pitch:(NSUInteger)pitch
          region:(MTLRegion)r
           level:(NSUInteger)level
          upload:(bool)upload {
    if (level || r.origin.z || r.size.depth != 1 || !bytes ||
        !r3_region(image, r.origin.x, r.origin.y, r.size.width, r.size.height) || pitch < r.size.width * 4 ||
        pitch > SIZE_MAX / r.size.height)
        return false;
    if (surface && IOSurfaceLock(surface, 0, NULL)) return false;
    for (size_t y = 0; y < r.size.height; y++) {
        uint8_t *row = image.data + (r.origin.y + y) * image.pitch + r.origin.x * 4;
        uint8_t *host = (uint8_t *)bytes + y * pitch;
        if (upload)
            memcpy(row, host, r.size.width * 4);
        else
            memcpy(host, row, r.size.width * 4);
    }
    return !surface || !IOSurfaceUnlock(surface, 0, NULL);
}
- (void)getBytes:(void *)bytes
     bytesPerRow:(NSUInteger)pitch
      fromRegion:(MTLRegion)region
     mipmapLevel:(NSUInteger)level {
    if (![self transfer:bytes pitch:pitch region:region level:level upload:false])
        fprintf(stderr, "R3: readback rejected or IOSurface unavailable\n");
}
- (void)replaceRegion:(MTLRegion)region
          mipmapLevel:(NSUInteger)level
            withBytes:(const void *)bytes
          bytesPerRow:(NSUInteger)pitch {
    if (![self transfer:(void *)bytes pitch:pitch region:region level:level upload:true])
        fprintf(stderr, "R3: upload rejected or IOSurface unavailable\n");
}
@end

@implementation R3Device
- (NSString *)name {
    return [NSString stringWithUTF8String:"ROCK 3A CPU (experimental clear/blit)"];
}
- (bool)supportsFamily:(NSInteger)family {
    (void)family;
    return false;
}
- (bool)supportsFeatureSet:(NSUInteger)set {
    (void)set;
    return false;
}
- (bool)supportsTextureSampleCount:(NSUInteger)n {
    return n == 1;
}
- (R3Queue *)newCommandQueue {
    R3Queue *q = [[R3Queue alloc] init];
    if (q) q->owner = [self retain];
    return q;
}
- (R3Texture *)newTextureWithDescriptor:(MTLTextureDescriptor *)desc {
    return [self newTextureWithDescriptor:desc iosurface:NULL plane:0];
}
- (R3Texture *)newTextureWithDescriptor:(MTLTextureDescriptor *)d
                              iosurface:(IOSurfaceRef)s
                                  plane:(NSUInteger)plane {
    if (![d isKindOfClass:[MTLTextureDescriptor class]] || plane || d.textureType != 2 ||
        d.pixelFormat != 80 || d.depth != 1 || d.mipmapLevelCount != 1 || d.sampleCount != 1 ||
        d.arrayLength != 1 || d.resourceOptions != 0 || (d.usage & ~4UL) || !d.width || !d.height ||
        d.width > 4096 || d.height > 4096)
        return nil;
    const size_t w = d.width, h = d.height;
    R3Image img = {NULL, w, h, w * 4, h * w * 4};
    if (s) {
        if (IOSurfaceGetPlaneCount(s) || IOSurfaceGetWidth(s) != w || IOSurfaceGetHeight(s) != h ||
            IOSurfaceGetPixelFormat(s) != R3_BGRA || IOSurfaceGetBytesPerElement(s) != 4)
            return nil;
        img.pitch = IOSurfaceGetBytesPerRow(s);
        img.len = IOSurfaceGetAllocSize(s);
        img.data = IOSurfaceGetBaseAddress(s);
        if (!r3_region(img, 0, 0, w, h)) return nil;
    }
    R3Texture *t = [[R3Texture alloc] init];
    if (!t) return nil;
    if (s) {
        CFRetain(s);
        t->surface = s;
    } else if (!(img.data = calloc(h, w * 4))) {
        [t release];
        return nil;
    }
    t->owner = [self retain];
    t->image = img;
    t->usage = d.usage;
    return t;
}
@end

@implementation R3Queue
- (R3Device *)device {
    return owner;
}
- (void)dealloc {
    [owner release];
    [super dealloc];
}
- (R3Commands *)commandBuffer {
    R3Commands *cb = [[R3Commands alloc] init];
    if (cb) cb->queue = [self retain];
    return [cb autorelease];
}
@end

@implementation R3Encoder
- (void)dealloc {
    [buffer release];
    [super dealloc];
}
- (void)endEncoding {
    if (ended || !r3_end(&buffer->pass)) [buffer fail:2];
    ended = true;
}
- (void)copyFromTexture:(R3Texture *)texture
            sourceSlice:(NSUInteger)srcSlice
            sourceLevel:(NSUInteger)srcLevel
           sourceOrigin:(MTLOrigin)src
             sourceSize:(MTLSize)extent
              toTexture:(R3Texture *)dest
       destinationSlice:(NSUInteger)dstSlice
       destinationLevel:(NSUInteger)dstLevel
      destinationOrigin:(MTLOrigin)dst {
    if (!blit || ended || srcSlice || srcLevel || dstSlice || dstLevel || src.z || dst.z ||
        extent.depth != 1 || ![texture isKindOfClass:[R3Texture class]] ||
        texture->owner != buffer->queue->owner || texture->surface || dest != buffer->target ||
        texture == dest ||
        !r3_copy(&buffer->pass, texture->image, src.x, src.y, extent.width, extent.height, dst.x, dst.y)) {
        [buffer fail:3];
        return;
    }
    buffer->source = [texture retain];
}
@end

@implementation R3Commands
- (void)dealloc {
    [target release];
    [source release];
    [failure release];
    [queue release];
    [super dealloc];
}
- (R3Device *)device {
    return queue->owner;
}
- (R3Queue *)commandQueue {
    return queue;
}
- (NSUInteger)status {
    return pass.status;
}
- (NSError *)error {
    return failure;
}
- (void)fail:(NSInteger)reason {
    if (failure || pass.status == R3Completed) return;
    pass.status = R3Error;
    failure = [[NSError errorWithDomain:[NSString stringWithUTF8String:"MalumRock3aCPU"]
                                   code:reason
                               userInfo:nil] retain];
}
- (R3Encoder *)encoder:(bool)blit {
    R3Encoder *e = [[R3Encoder alloc] init];
    if (!e) {
        [self fail:4];
        return nil;
    }
    e->buffer = [self retain];
    e->blit = blit;
    return [e autorelease];
}
- (R3Encoder *)renderCommandEncoderWithDescriptor:(MTLRenderPassDescriptor *)d {
    if (![d isKindOfClass:[MTLRenderPassDescriptor class]] || d.depthAttachment.texture ||
        d.stencilAttachment.texture) {
        [self fail:1];
        return nil;
    }
    for (NSUInteger i = 1; i < 8; i++)
        if (d.colorAttachments[i].texture) {
            [self fail:1];
            return nil;
        }
    MTLRenderPassColorAttachmentDescriptor *a = d.colorAttachments[0];
    R3Texture *t = a.texture;
    MTLClearColor c = a.clearColor;
    if (![t isKindOfClass:[R3Texture class]] || t->owner != queue->owner || t->usage != 4 || a.level ||
        a.slice || a.depthPlane || a.resolveTexture || a.loadAction != 2 || a.storeAction != 1 ||
        !r3_clear(&pass, t->image, c.red, c.green, c.blue, c.alpha)) {
        [self fail:1];
        return nil;
    }
    target = [t retain];
    return [self encoder:false];
}
- (R3Encoder *)blitCommandEncoder {
    if (!r3_begin_copy(&pass)) {
        [self fail:2];
        return nil;
    }
    return [self encoder:true];
}
- (void)commit {
    if (!target || !r3_ready(&pass)) {
        [self fail:2];
        return;
    }
    IOSurfaceRef s = target->surface;
    if (s && IOSurfaceLock(s, 0, NULL)) {
        [self fail:5];
        return;
    }
    pass.status = R3Committed;
    r3_execute(&pass);
    if (s && IOSurfaceUnlock(s, 0, NULL)) {
        [self fail:6];
        return;
    }
    pass.status = R3Completed;
}
- (void)waitUntilCompleted {
    // Single-threaded synchronous execution. There can be no pending work after commit returns.
    if (pass.status != R3Completed && pass.status != R3Error) [self fail:2];
}
@end
