#include <dlfcn.h>
#include <mach/mach.h>
#include <stdio.h>
#include <stdint.h>
#include <stdlib.h>
#include <unistd.h>
int main(void){
 setbuf(stdout,NULL);alarm(15);
 void *lib=dlopen("/System/Library/PrivateFrameworks/SkyLight.framework/SkyLight",RTLD_NOW|RTLD_LOCAL);
 if(!lib){printf("SKY_PROBE dlopen=%s\n",dlerror());return 1;}
 int (*create)(void *,uint32_t *)=dlsym(lib,"SLSNewConnection");
 int (*release)(uint32_t)=dlsym(lib,"SLSReleaseConnection");
 mach_port_t (*server)(void)=dlsym(lib,"SLSServerPort");
 if(!create||!server){puts("SKY_PROBE missing genuine API");return 1;}
 mach_port_t port=server();printf("SKY_PROBE pid=%d server_port=0x%x\n",getpid(),port);
 uint32_t connection=0;int rc=create(NULL,&connection);
 printf("SKY_PROBE connection_rc=%d hex=0x%x connection=%u\n",rc,rc,connection);
 if(!rc&&connection&&release)printf("SKY_PROBE release=%d\n",release(connection));
 return rc?1:0;
}
