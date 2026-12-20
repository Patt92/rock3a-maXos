#include <dlfcn.h>
#include <mach/mach.h>
#include <stdint.h>
#include <stdio.h>
#include <unistd.h>
typedef uint32_t (*path_fn)(uint32_t,const char *);
typedef int32_t (*open_fn)(uint32_t,mach_port_t,uint32_t,uint32_t *);
typedef int32_t (*release_fn)(uint32_t);
typedef int32_t (*call_fn)(uint32_t,uint32_t,const uint64_t *,uint32_t,uint64_t *,uint32_t *);
static unsigned failures,checks;
static void check(const char *name,int ok,int32_t rc){checks++;printf("ID_CONTRACT name=%s pass=%d ret=0x%x\n",name,ok,(uint32_t)rc);if(!ok)failures++;}
static int32_t create(call_fn call,uint32_t conn,uint32_t flags,int32_t requested,int32_t *id){uint64_t in[2]={flags,(uint64_t)(int64_t)requested},out=0;uint32_t count=1;int32_t rc=call(conn,0,in,2,&out,&count);*id=(int32_t)out;return rc;}
static int32_t destroy(call_fn call,uint32_t conn,int32_t id){uint64_t in[2]={0,(uint64_t)(int64_t)id};return call(conn,1,in,2,NULL,NULL);}
int main(void){
 setbuf(stdout,NULL);alarm(20);
 void *lib=dlopen("/System/Library/Frameworks/IOKit.framework/IOKit",RTLD_NOW|RTLD_LOCAL);if(!lib)return 2;
 path_fn path=(path_fn)dlsym(lib,"IORegistryEntryFromPath");open_fn open_service=(open_fn)dlsym(lib,"IOServiceOpen");release_fn close_service=(release_fn)dlsym(lib,"IOServiceClose"),release=(release_fn)dlsym(lib,"IOObjectRelease");call_fn call=(call_fn)dlsym(lib,"IOConnectCallScalarMethod");if(!path||!open_service||!close_service||!release||!call)return 3;
 uint32_t service=path(0,"IOService:/IOResources/IODisplayWrangler"),a=0,b=0,bad=0;int32_t rc;
 if(!service)return 4;
 rc=open_service(service,mach_task_self(),1,&bad);check("unsupported-type-1",rc==(int32_t)0xe00002c7&&!bad,rc);if(bad)close_service(bad);
 rc=open_service(service,mach_task_self(),0,&a);check("open-owner",rc==0&&a,rc);
 rc=open_service(service,mach_task_self(),0,&b);check("open-other",rc==0&&b,rc);release(service);if(!a||!b)return 5;
 int32_t owned=0,requested=3467;
 for(;requested<3500;requested++){rc=create(call,a,2,requested,&owned);if(!rc)break;}
 check("reserve-specific",rc==0&&owned==requested,rc);if(rc){close_service(a);close_service(b);return 6;}
 printf("ID_CONTRACT owned=%d uid=%u\n",owned,getuid());
 int32_t other=0;rc=destroy(call,b,owned);check("deny-foreign-release",rc!=0,rc);
 rc=create(call,b,2,owned,&other);check("foreign-release-kept-reservation",rc!=0,rc);
 rc=close_service(a);a=0;check("close-owner",rc==0,rc);
 unsigned cleanup_retries=0;
 do {rc=create(call,b,2,owned,&other);if(!rc)break;usleep(10000);cleanup_retries++;} while(cleanup_retries<200);
 printf("ID_CONTRACT cleanup_retries=%u reserved=%d\n",cleanup_retries,requested);
 check("close-eventually-reclaims-reservation",rc==0&&other==owned,rc);
 if(!rc){rc=destroy(call,b,owned);check("release-owned",rc==0,rc);}
 rc=destroy(call,b,owned);check("deny-double-release",rc!=0,rc);
 rc=create(call,b,2,-4096,&other);check("deny-invalid-specific-id",rc!=0,rc);if(!rc)destroy(call,b,other);
 uint64_t input[2]={0,0},output=0;uint32_t count=1;
 rc=call(b,0,input,1,&output,&count);check("deny-short-scalar-input",rc!=0,rc);
 rc=call(b,2,input,2,NULL,NULL);check("deny-unknown-selector",rc!=0,rc);
 rc=create(call,b,0,0,&other);check("auto-allocate-after-denials",rc==0&&other>=4096,rc);if(!rc){rc=destroy(call,b,other);check("release-auto",rc==0,rc);}
 rc=close_service(b);check("close-other",rc==0,rc);
 printf("ID_CONTRACT_RESULT checks=%u failures=%u\n",checks,failures);return failures?1:0;
}
