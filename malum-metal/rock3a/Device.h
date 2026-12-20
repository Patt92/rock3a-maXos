#pragma once
#include "MetalABI.h"
#include "rock3a-commands.h"

@class R3Device, R3Queue, R3Commands;
@interface R3Texture : NSObject {
  @package
    R3Device *owner;
    R3Image image;
    IOSurfaceRef surface;
    NSUInteger usage;
}
- (R3Device *)device;
- (bool)transfer:(void *)bytes
           pitch:(NSUInteger)pitch
          region:(MTLRegion)r
           level:(NSUInteger)level
          upload:(bool)upload;
- (void)getBytes:(void *)bytes
     bytesPerRow:(NSUInteger)pitch
      fromRegion:(MTLRegion)region
     mipmapLevel:(NSUInteger)level;
- (void)replaceRegion:(MTLRegion)region
          mipmapLevel:(NSUInteger)level
            withBytes:(const void *)bytes
          bytesPerRow:(NSUInteger)pitch;
@end

@interface R3Device : _MTLDevice
- (NSString *)name;
- (R3Queue *)newCommandQueue;
- (R3Texture *)newTextureWithDescriptor:(MTLTextureDescriptor *)desc;
- (R3Texture *)newTextureWithDescriptor:(MTLTextureDescriptor *)desc
                              iosurface:(IOSurfaceRef)surface
                                  plane:(NSUInteger)plane;
@end

@interface R3Queue : NSObject {
  @package
    R3Device *owner;
}
- (R3Device *)device;
- (R3Commands *)commandBuffer;
@end

@interface R3Encoder : NSObject {
  @package
    R3Commands *buffer;
    bool blit, ended;
}
- (void)endEncoding;
- (void)copyFromTexture:(R3Texture *)source
            sourceSlice:(NSUInteger)srcSlice
            sourceLevel:(NSUInteger)srcLevel
           sourceOrigin:(MTLOrigin)src
             sourceSize:(MTLSize)extent
              toTexture:(R3Texture *)dest
       destinationSlice:(NSUInteger)dstSlice
       destinationLevel:(NSUInteger)dstLevel
      destinationOrigin:(MTLOrigin)dst;
@end

@interface R3Commands : NSObject {
  @package
    R3Queue *queue;
    R3Texture *target, *source;
    R3Pass pass;
    NSError *failure;
}
- (R3Encoder *)renderCommandEncoderWithDescriptor:(MTLRenderPassDescriptor *)desc;
- (R3Encoder *)blitCommandEncoder;
- (void)commit;
- (void)waitUntilCompleted;
- (NSUInteger)status;
- (NSError *)error;
- (void)fail:(NSInteger)reason;
@end
