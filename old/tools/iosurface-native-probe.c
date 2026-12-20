/* Exercise the genuine runtime IOSurface framework: allocate, write, and share. */
#include <dlfcn.h>
#include <mach/mach.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

typedef const void *cfref;
typedef void *surface;
#define FN(ret,name,args) ret (*name) args = (ret (*) args)dlsym(handle,#name); if (!name) { fprintf(stderr,"missing %s: %s\n",#name,dlerror()); return 1; }
int main(void) {
    void *handle=dlopen("/System/Library/Frameworks/CoreFoundation.framework/Versions/A/CoreFoundation",RTLD_NOW);
    if (!handle) { fprintf(stderr,"CoreFoundation: %s\n",dlerror()); return 1; }
    FN(cfref,CFStringCreateWithCString,(cfref,const char *,uint32_t));
    FN(cfref,CFNumberCreate,(cfref,int,const void *));
    FN(void *,CFDictionaryCreateMutable,(cfref,long,const void *,const void *));
    FN(void,CFDictionarySetValue,(void *,const void *,const void *));
    FN(void,CFRelease,(cfref));
    void *keys=dlsym(handle,"kCFTypeDictionaryKeyCallBacks");
    void *vals=dlsym(handle,"kCFTypeDictionaryValueCallBacks");
    if (!keys || !vals) return 1;
    void *dict=CFDictionaryCreateMutable(NULL,0,keys,vals);
    if (!dict) return 1;
    const char *names[]={"IOSurfaceWidth","IOSurfaceHeight","IOSurfaceBytesPerElement","IOSurfaceBytesPerRow","IOSurfaceAllocSize","IOSurfacePixelFormat"};
    uint32_t numbers[]={64,64,4,256,16384,0x42475241};
    for (unsigned i=0;i<6;i++) {
        cfref key=CFStringCreateWithCString(NULL,names[i],0x08000100);
        cfref val=CFNumberCreate(NULL,3,&numbers[i]);
        if (!key || !val) return 1;
        CFDictionarySetValue(dict,key,val); CFRelease(key); CFRelease(val);
    }
    handle=dlopen("/System/Library/Frameworks/IOSurface.framework/Versions/A/IOSurface",RTLD_NOW);
    if (!handle) { fprintf(stderr,"IOSurface: %s\n",dlerror()); return 1; }
    FN(surface,IOSurfaceCreate,(cfref));
    FN(size_t,IOSurfaceGetWidth,(surface));
    FN(size_t,IOSurfaceGetHeight,(surface));
    FN(size_t,IOSurfaceGetAllocSize,(surface));
    FN(void *,IOSurfaceGetBaseAddress,(surface));
    FN(uint32_t,IOSurfaceGetID,(surface));
    FN(int32_t,IOSurfaceLock,(surface,uint32_t,uint32_t *));
    FN(int32_t,IOSurfaceUnlock,(surface,uint32_t,uint32_t *));
    FN(mach_port_t,IOSurfaceCreateMachPort,(surface));
    FN(surface,IOSurfaceLookupFromMachPort,(mach_port_t));
    surface a=IOSurfaceCreate(dict);
    CFRelease(dict);
    printf("IOSurfaceCreate=%p\n",a); fflush(stdout);
    if (!a) return 1;
    size_t width=IOSurfaceGetWidth(a),height=IOSurfaceGetHeight(a),size=IOSurfaceGetAllocSize(a);
    printf("surface id=%u width=%zu height=%zu allocation=%zu\n",IOSurfaceGetID(a),width,height,size);
    if (width!=64 || height!=64 || size<16384) return 1;
    uint32_t seed=0;
    int32_t kr=IOSurfaceLock(a,0,&seed);
    printf("lock=0x%08x seed=%u\n",(unsigned)kr,seed);
    if (kr) return 1;
    unsigned char *base=IOSurfaceGetBaseAddress(a);
    if (!base) return 1;
    for (unsigned i=0;i<64;i++) base[i]=(unsigned char)(i^0xa5);
    kr=IOSurfaceUnlock(a,0,&seed);
    if (kr) return 1;
    mach_port_t port=IOSurfaceCreateMachPort(a);
    printf("shared_port=%u\n",port); fflush(stdout);
    if (!MACH_PORT_VALID(port)) return 1;
    surface b=IOSurfaceLookupFromMachPort(port);
    if (!b || IOSurfaceGetID(a)!=IOSurfaceGetID(b)) return 1;
    kr=IOSurfaceLock(b,1,&seed);
    if (kr) return 1;
    base=IOSurfaceGetBaseAddress(b);
    if (!base) return 1;
    for (unsigned i=0;i<64;i++) if (base[i]!=(unsigned char)(i^0xa5)) return 1;
    kr=IOSurfaceUnlock(b,1,&seed);
    if (kr) return 1;
    CFRelease(b); CFRelease(a); mach_port_deallocate(mach_task_self(),port);
    puts("IOSURFACE_NATIVE_PASS allocation_write_lock_unlock_and_Mach_port_sharing");
    return 0;
}
