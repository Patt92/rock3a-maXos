/* Bounded read of genuine loginwindow's main-image startup call site. */
#include <mach/mach.h>
#include <mach/mach_vm.h>
#include <mach-o/dyld_images.h>
#include <mach-o/loader.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
extern int proc_pidpath(int,void *,uint32_t);
static task_t task;
static int read_at(uint64_t a,void *p,size_t n){mach_vm_size_t got=0;kern_return_t k=mach_vm_read_overwrite(task,a,n,(mach_vm_address_t)p,&got);return k?k:(got==n?0:KERN_FAILURE);}
int main(int argc,char **argv){
 if(argc!=2&&argc!=3)return 64;setbuf(stdout,NULL);int pid=atoi(argv[1]);char path[4096]={0};
 unsigned offset=argc==3?(unsigned)strtoul(argv[2],NULL,0):0x6300;if(offset<0x1000||offset>0xff800)return 64;
 if(proc_pidpath(pid,path,sizeof path)<=0||strcmp(path,"/System/Library/CoreServices/loginwindow.app/Contents/MacOS/loginwindow")){puts("LW_START wrong executable");return 1;}
 kern_return_t k=task_for_pid(mach_task_self(),pid,&task);printf("LW_START control pid=%d kr=%u\n",pid,k);if(k)return 1;
 struct task_dyld_info info={0};mach_msg_type_number_t count=TASK_DYLD_INFO_COUNT;k=task_info(task,TASK_DYLD_INFO,(task_info_t)&info,&count);
 uint64_t array=0,entry[3]={0};if(!k)k=read_at(info.all_image_info_addr+offsetof(struct dyld_all_image_infos,infoArray),&array,8);if(!k)k=read_at(array,entry,sizeof entry);
 struct mach_header_64 h={0};if(!k)k=read_at(entry[0],&h,sizeof h);
 if(k||h.magic!=MH_MAGIC_64||h.filetype!=MH_EXECUTE){puts("LW_START main image not ready");return 1;}
 printf("LW_START main=0x%llx commands=%u\n",(unsigned long long)entry[0],h.ncmds);
 unsigned char data[2048]={0};k=read_at(entry[0]+offset,data,sizeof data);printf("LW_START code_read kr=%u offset=0x%x\n",k,offset);
 if(!k){for(unsigned i=0;i<sizeof data;i+=32){printf("LW_START_CODE offset=0x%x bytes=",offset+i);for(unsigned j=0;j<32;j++)printf("%02x",data[i+j]);putchar('\n');}}
 const unsigned strings[]={0xea6db,0xea74e,0xea801,0xbf8f0,0xbf920,0xbf950};
 for(unsigned i=0;i<sizeof strings/sizeof strings[0];i++){char text[256]={0};int e=read_at(entry[0]+strings[i],text,sizeof text-1);printf("LW_START_STRING offset=0x%x kr=%d text=%s\n",strings[i],e,e?"":text);}
 mach_port_deallocate(mach_task_self(),task);return k?1:0;
}
