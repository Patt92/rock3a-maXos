/* Read-only IOSurfaceRoot connection/limits negotiation through genuine IOKit. */
#include <dlfcn.h>
#include <mach/mach.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
int main(void) {
    void *h=dlopen("/System/Library/Frameworks/IOKit.framework/Versions/A/IOKit",RTLD_NOW);
    if (!h) { fprintf(stderr,"IOKit: %s\n",dlerror()); return 1; }
    void *(*matching)(const char *)=dlsym(h,"IOServiceMatching");
    uint32_t (*getservice)(mach_port_t,void *)=dlsym(h,"IOServiceGetMatchingService");
    int32_t (*openservice)(uint32_t,mach_port_t,uint32_t,mach_port_t *)=dlsym(h,"IOServiceOpen");
    int32_t (*method)(mach_port_t,uint32_t,const void *,size_t,void *,size_t *)=dlsym(h,"IOConnectCallStructMethod");
    int32_t (*closeconnect)(mach_port_t)=dlsym(h,"IOServiceClose");
    int32_t (*release)(uint32_t)=dlsym(h,"IOObjectRelease");
    if (!matching || !getservice || !openservice || !method || !closeconnect || !release) return 1;
    uint32_t service=getservice(0,matching("IOSurfaceRoot"));
    mach_port_t connection=0;
    int32_t kr=service?openservice(service,mach_task_self(),0,&connection):-1;
    printf("IOSurfaceRoot service=%u open=0x%08x connection=%u\n",service,(unsigned)kr,connection);
    fflush(stdout);
    if (kr) return 1;
    unsigned sizes[]={8,12,16,20,24,28,32,48,64,128};
    for (unsigned i=0;i<sizeof(sizes)/sizeof(sizes[0]);i++) {
        unsigned char bytes[128]; memset(bytes,0xcc,sizeof bytes);
        size_t count=sizes[i];
        kr=method(connection,13,NULL,0,bytes,&count);
        printf("limits requested=%u ret=0x%08x returned=%zu data=",sizes[i],(unsigned)kr,count);
        if (!kr) for (size_t j=0;j<count && j<sizeof bytes;j++) printf("%02x",bytes[j]);
        putchar('\n'); fflush(stdout);
    }
    closeconnect(connection); release(service); return 0;
}
