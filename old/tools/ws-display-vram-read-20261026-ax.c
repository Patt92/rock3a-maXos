#include <mach/mach.h>
#include <mach/mach_vm.h>
#include <mach-o/dyld_images.h>
#include <stdint.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <dlfcn.h>
extern int proc_pidpath(int,void*,uint32_t);
#pragma clang diagnostic push
#pragma clang diagnostic ignored "-Wdeprecated-declarations"
static long acquire_read(int pid,task_t *port){return syscall(539,mach_task_self(),pid,port);}
#pragma clang diagnostic pop
static int rd(task_t t,uint64_t a,void *b,size_t n){
 mach_vm_size_t got=0;if(a<0x100000000ULL||a>=0x800000000000ULL)return 1;
 kern_return_t e=mach_vm_read_overwrite(t,a,n,(mach_vm_address_t)b,&got);return e?e:got!=n;
}
static uint64_t u64(const void*p){uint64_t n;memcpy(&n,p,8);return n;}
static uint32_t u32(const void*p){uint32_t n;memcpy(&n,p,4);return n;}
int main(int argc,char**argv){
 if(argc!=2)return 64;int pid=atoi(argv[1]);char path[4096]={0};
 if(pid<1||proc_pidpath(pid,path,sizeof path)<=0||!strstr(path,"SkyLight.framework/")||!strstr(path,"/WindowServer"))return 1;
 task_t t=MACH_PORT_NULL;if(acquire_read(pid,&t)){perror("READ acquire");return 1;}
 struct task_dyld_info di={0};mach_msg_type_number_t n=TASK_DYLD_INFO_COUNT;
 if(task_info(t,TASK_DYLD_INFO,(task_info_t)&di,&n))return 1;
 uint64_t slide=0,base=0;
 if(rd(t,di.all_image_info_addr+offsetof(struct dyld_all_image_infos,sharedCacheSlide),&slide,8)||rd(t,di.all_image_info_addr+offsetof(struct dyld_all_image_infos,sharedCacheBaseAddress),&base,8))return 1;
 const unsigned char expected[16]={0x24,0x68,0x18,0xc3,0x4b,0x9f,0x34,0x62,0xbc,0xaf,0xfd,0xf7,0x19,0x75,0xe5,0xfe};unsigned char uuid[16];
 if(rd(t,base+88,uuid,16)||memcmp(uuid,expected,16)){puts("WS_STATE wrong cache UUID");return 1;}
 uint64_t p=0;uint32_t count=0;unsigned char b[0x180];
 if(rd(t,slide+0x7ff841b08460ULL,&p,8))return 1;
 printf("WS_STATE pid=%d READ_ONLY=1 slide=0x%llx connects=0x%llx\n",pid,(unsigned long long)slide,(unsigned long long)p);
 for(int i=0;p&&i<4;i++){
  if(rd(t,p,b,sizeof b))return 1;
  printf("WS_CONNECT service=0x%x connection=0x%x regID=0x%llx flags=0x%x mode=0x%x depth=%u size=%ux%u\n",u32(b),u32(b+0x10),(unsigned long long)u64(b+8),u32(b+0x9c),u32(b+0xb8),u32(b+0xbc),u32(b+0xc4),u32(b+0xc8));uint64_t next=u64(b+0x18);if(next==p)break;p=next;
 }
 if(rd(t,slide+0x7ff841b0bdd8ULL,&p,8)||rd(t,slide+0x7ff841b0bde0ULL,&count,4))return 1;
 printf("WS_DEVICES count=%u\n",count);
 for(int i=0;p&&i<4;i++){
  if(rd(t,p,b,sizeof b))return 1;uint64_t next=u64(b),info=u64(b+0x10);uint32_t flags=u32(b+100);
  if(rd(t,info,b,sizeof b))return 1;
  printf("WS_DEVICE id=0x%x flags=0x%x online=%u enabled=%u\n",u32(b),flags,b[0x128],b[0x129]);if(next==p)break;p=next;
 }

 if(rd(t,slide+0x7ff841b0b6c0ULL,&p,8))return 1;
 if(p){
  if(rd(t,p,b,sizeof b))return 1;uint64_t va=u64(b+0x80),len=u64(b+0x88);
  printf("WS_VRAM address=0x%llx length=%llu\n",(unsigned long long)va,(unsigned long long)len);
  if(len&&len<=16*1024*1024){
   unsigned char *pixels=malloc((size_t)len);if(!pixels)return 1;
   int e=rd(t,va,pixels,(size_t)len);printf("WS_VRAM_READ error=%d\n",e);
   if(!e){
    uint64_t hash=14695981039346656037ULL;size_t colored=0;
    for(size_t i=0;i<(size_t)len;i++){hash^=pixels[i];hash*=1099511628211ULL;}
    for(size_t i=0;i+3<(size_t)len;i+=4)if(pixels[i]||pixels[i+1]||pixels[i+2])colored++;
    printf("WS_VRAM_FNV64=0x%llx colored_pixels=%zu\n",(unsigned long long)hash,colored);
    unsigned rows[]={0,100,200,300,400,500,600,767};
    for(unsigned j=0;j<8;j++){size_t start=(size_t)rows[j]*4096,nz=0;if(start+4096>len)continue;for(size_t i=start;i<start+4096;i+=4)if(pixels[i]||pixels[i+1]||pixels[i+2])nz++;printf("WS_VRAM_ROW y=%u colored=%zu\n",rows[j],nz);}
   }free(pixels);
  }
 }
 uint64_t callbacks[2]={0};if(!rd(t,slide+0x7ff841b06de8ULL,callbacks,sizeof callbacks)){
  printf("WS_DISPLAYSET_CALLBACK=0x%llx\n",(unsigned long long)callbacks[0]);
  if(callbacks[0]&&!rd(t,callbacks[0],b,32)){printf("WS_DISPLAYSET_CODE=");for(int i=0;i<32;i++)printf("%02x",b[i]);putchar('\n');}
 }
 mach_port_deallocate(mach_task_self(),t);
 void*h=dlopen("/System/Library/Frameworks/IOKit.framework/IOKit",RTLD_NOW|RTLD_LOCAL);if(!h)return 1;
 void*(*matching)(const char*)=dlsym(h,"IOServiceMatching");uint32_t(*get)(uint32_t,void*)=dlsym(h,"IOServiceGetMatchingService");
 int(*iterator)(uint32_t,const char*,uint32_t,uint32_t*)=dlsym(h,"IORegistryEntryCreateIterator");uint32_t(*next)(uint32_t)=dlsym(h,"IOIteratorNext");
 int(*conforms)(uint32_t,const char*)=dlsym(h,"IOObjectConformsTo");int(*cls)(uint32_t,char*)=dlsym(h,"IOObjectGetClass");int(*release)(uint32_t)=dlsym(h,"IOObjectRelease");
 if(!matching||!get||!iterator||!next||!conforms||!cls||!release)return 1;
 uint32_t fb=get(0,matching("IOGOPFramebuffer")),it=0;if(!fb)return 1;int e=iterator(fb,"IOService",1,&it);printf("REGISTRY_ITERATOR rc=0x%x framebuffer=0x%x\n",e,fb);
 if(!e){uint32_t obj;unsigned limit=0;while((obj=next(it))&&limit++<32){char name[128]={0};cls(obj,name);printf("REGISTRY_CHILD class=%s conforms_IODisplay=%d\n",name,conforms(obj,"IODisplay"));release(obj);}release(it);}release(fb);return e?1:0;
}
