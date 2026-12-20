#pragma once
// Darwin arm64, 26B131, cross-build declarations only. Descriptors are supplied by
// Metal.framework. No fake framework, selector forwarding or replacement of MTL entry points.
#include "rock3a-darwin.h"
#include <stdbool.h>
#include <string.h>

typedef unsigned long NSUInteger;
typedef long NSInteger;
typedef struct MTLOrigin {
    NSUInteger x, y, z;
} MTLOrigin;
typedef struct MTLSize {
    NSUInteger width, height, depth;
} MTLSize;
typedef struct MTLRegion {
    MTLOrigin origin;
    MTLSize size;
} MTLRegion;
typedef struct MTLClearColor {
    double red, green, blue, alpha;
} MTLClearColor;
#define nil ((id)0)
extern const void *CFRetain(const void *);
extern void *calloc(size_t, size_t);
extern void free(void *);
extern id MTLCopyAllDevices(void);
extern id MTLCreateSystemDefaultDevice(void);

// Match the Darwin NSObject header. Omitting isa puts the first subclass ivar
// at offset zero in this freestanding build, overwriting the object's class.
@interface NSObject {
    Class isa;
}
+ (instancetype)alloc;
+ (Class)class;
- (instancetype)init;
- (void)dealloc;
- (instancetype)retain;
- (oneway void)release;
- (instancetype)autorelease;
- (bool)isKindOfClass:(Class)cls;
- (NSUInteger)count;
@end
@interface NSString : NSObject
+ (instancetype)stringWithUTF8String:(const char *)text;
- (const char *)UTF8String;
@end
@interface NSError : NSObject
+ (instancetype)errorWithDomain:(NSString *)domain code:(NSInteger)code userInfo:(id)info;
- (NSInteger)code;
@end
@interface _MTLDevice : NSObject
@end
@interface MTLTextureDescriptor : NSObject
+ (instancetype)texture2DDescriptorWithPixelFormat:(NSUInteger)format
                                             width:(NSUInteger)width
                                            height:(NSUInteger)height
                                         mipmapped:(bool)mip;
@property NSUInteger textureType, pixelFormat, width, height, depth, mipmapLevelCount, sampleCount,
    arrayLength, resourceOptions, usage;
@end
@interface MTLRenderPassAttachmentDescriptor : NSObject
@property(retain) id texture, resolveTexture;
@property NSUInteger level, slice, depthPlane, loadAction, storeAction;
@end
@interface MTLRenderPassColorAttachmentDescriptor : MTLRenderPassAttachmentDescriptor
@property MTLClearColor clearColor;
@end
@interface MTLRenderPassColorAttachmentDescriptorArray : NSObject
- (MTLRenderPassColorAttachmentDescriptor *)objectAtIndexedSubscript:(NSUInteger)index;
@end
@interface MTLRenderPassDescriptor : NSObject
+ (instancetype)renderPassDescriptor;
@property(readonly) MTLRenderPassColorAttachmentDescriptorArray *colorAttachments;
@property(readonly) MTLRenderPassAttachmentDescriptor *depthAttachment, *stencilAttachment;
@end
