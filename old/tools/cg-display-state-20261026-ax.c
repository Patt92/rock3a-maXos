#include <stdio.h>
#include <stdint.h>
#include <stddef.h>
#include <dlfcn.h>
int main(void) {
 void *h=dlopen("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics",RTLD_NOW|RTLD_LOCAL);
 if(!h){printf("CG_DISPLAY_LOAD_FAIL %s\n",dlerror());return 1;}
 int (*online)(uint32_t,uint32_t*,uint32_t*)=dlsym(h,"CGGetOnlineDisplayList");
 int (*active)(uint32_t,uint32_t*,uint32_t*)=dlsym(h,"CGGetActiveDisplayList");
 uint32_t (*mainid)(void)=dlsym(h,"CGMainDisplayID");
 uint32_t (*ison)(uint32_t)=dlsym(h,"CGDisplayIsOnline");
 uint32_t (*isactive)(uint32_t)=dlsym(h,"CGDisplayIsActive");
 uint32_t (*isasleep)(uint32_t)=dlsym(h,"CGDisplayIsAsleep");
 size_t (*width)(uint32_t)=dlsym(h,"CGDisplayPixelsWide");
 size_t (*height)(uint32_t)=dlsym(h,"CGDisplayPixelsHigh");
 if(!online||!active||!mainid||!ison||!isactive||!isasleep||!width||!height){puts("CG_DISPLAY_SYMBOL_FAIL");return 1;}
 uint32_t ids[16]={0},n=0;int e=online(16,ids,&n);printf("CG_ONLINE error=%d count=%u main=0x%x\n",e,n,mainid());
 for(uint32_t i=0;i<n&&i<16;i++)printf("CG_DISPLAY id=0x%x online=%u active=%u asleep=%u width=%zu height=%zu\n",ids[i],ison(ids[i]),isactive(ids[i]),isasleep(ids[i]),width(ids[i]),height(ids[i]));
 n=0;e=active(16,ids,&n);printf("CG_ACTIVE error=%d count=%u\n",e,n);return e?1:0;
}
