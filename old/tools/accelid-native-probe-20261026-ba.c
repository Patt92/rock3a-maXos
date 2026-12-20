#include <dlfcn.h>
#include <mach/mach.h>
#include <stdint.h>
#include <stdio.h>
#include <unistd.h>
typedef int32_t (*create_fn)(uint32_t,int32_t *);
typedef int32_t (*destroy_fn)(uint32_t,int32_t);
typedef uint32_t (*path_fn)(uint32_t,const char *);
typedef int32_t (*open_fn)(uint32_t,mach_port_t,uint32_t,uint32_t *);
typedef int32_t (*release_fn)(uint32_t);
int main(void) {
 setbuf(stdout,NULL);alarm(20);
 void *lib=dlopen("/System/Library/Frameworks/IOKit.framework/IOKit",RTLD_NOW|RTLD_LOCAL);
 if(!lib){printf("ACCELID_DLOPEN %s\n",dlerror());return 2;}
 create_fn create=(create_fn)dlsym(lib,"IOAccelCreateAccelID");
 destroy_fn destroy=(destroy_fn)dlsym(lib,"IOAccelDestroyAccelID");
 path_fn path=(path_fn)dlsym(lib,"IORegistryEntryFromPath");
 open_fn open_service=(open_fn)dlsym(lib,"IOServiceOpen");
 release_fn release=(release_fn)dlsym(lib,"IOObjectRelease");
 release_fn close_service=(release_fn)dlsym(lib,"IOServiceClose");
 if(!create||!destroy||!path||!open_service||!release||!close_service)return 3;
 uint32_t service=path(0,"IOService:/IOResources/IODisplayWrangler"),conn=0;
 int32_t open_rc=service?open_service(service,mach_task_self(),0,&conn):-1;
 printf("ACCELID_WRANGLER uid=%u service=0x%x open=0x%x conn=0x%x\n",getuid(),service,(uint32_t)open_rc,conn);
 if(conn)printf("ACCELID_CLOSE ret=0x%x\n",(uint32_t)close_service(conn));
 if(service)release(service);
 int32_t ids[16]={0};unsigned count=0,fail=0;
 for(unsigned i=0;i<16;i++) {
  int32_t rc=create(0,&ids[i]);printf("ACCELID_CREATE index=%u ret=0x%x id=%d\n",i,(uint32_t)rc,ids[i]);
  if(rc){fail++;break;}
  count++;
  if(!ids[i])fail++;
  for(unsigned j=0;j<i;j++)if(ids[j]==ids[i])fail++;
 }
 for(unsigned i=0;i<count;i++) {int32_t rc=destroy(0,ids[i]);printf("ACCELID_DESTROY id=%d ret=0x%x\n",ids[i],(uint32_t)rc);if(rc)fail++;}
 printf("ACCELID_RESULT allocations=%u failures=%u\n",count,fail);return fail?1:0;
}
