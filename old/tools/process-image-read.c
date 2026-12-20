/* Remote image metadata through the existing genuine READ task capability. */
#include <errno.h>
#include <dlfcn.h>
#include <inttypes.h>
#include <mach/mach.h>
#include <mach/mach_vm.h>
#include <mach-o/dyld_images.h>
#include <mach-o/loader.h>
#include <signal.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>
struct prefix { uint32_t version,count; uint64_t array,notify; uint8_t flags[8]; uint64_t dyld; };
struct image { uint64_t base,path,modified; };
static kern_return_t rd(task_t task,uint64_t address,void *out,size_t size) {
    mach_vm_size_t copied=0;
    kern_return_t kr=mach_vm_read_overwrite(task,address,size,(mach_vm_address_t)out,&copied);
    return kr==0 && copied!=size?KERN_FAILURE:kr;
}
int main(int argc,char **argv) {
    if (argc!=2 && argc!=3) return 2;
    alarm(10);setbuf(stdout,NULL);
    int pid=atoi(argv[1]);task_t task=MACH_PORT_NULL;
    typedef int (*read_fn)(mach_port_t,int,mach_port_t *);
    read_fn read_for_pid=(read_fn)dlsym(RTLD_DEFAULT,"task_read_for_pid");
    if (!read_for_pid) return 1;
    long result=read_for_pid(mach_task_self(),pid,&task);
    printf("IMAGES_READ pid=%d syscall=%ld errno=%d port=%u\n",pid,result,errno,task);
    if (result || !MACH_PORT_VALID(task)) return 1;
    struct task_dyld_info d={0};mach_msg_type_number_t count=TASK_DYLD_INFO_COUNT;
    kern_return_t kr=task_info(task,TASK_DYLD_INFO,(task_info_t)&d,&count);
    if (kr) return 1;
    struct prefix p={0};kr=rd(task,d.all_image_info_addr,&p,sizeof p);
    if (kr) return 1;
    printf("DYLD version=%u count=%u dyld=0x%" PRIx64 "\n",p.version,p.count,p.dyld);
    uint64_t slide=0,base=0;
    kr=rd(task,d.all_image_info_addr+offsetof(struct dyld_all_image_infos,sharedCacheSlide),&slide,8);
    if (!kr) kr=rd(task,d.all_image_info_addr+offsetof(struct dyld_all_image_infos,sharedCacheBaseAddress),&base,8);
    printf("CACHE kr=%u slide=0x%" PRIx64 " base=0x%" PRIx64 "\n",kr,slide,base);
    if (argc==3) {
        uint64_t preferred=strtoull(argv[2],NULL,0),words[4]={0};
        kr=rd(task,preferred+slide,words,sizeof words);
        printf("CACHE_WORDS remote_pid=%d preferred=0x%" PRIx64 " kr=%u values=%" PRIx64 ",%" PRIx64 ",%" PRIx64 ",%" PRIx64 "\n",
            pid,preferred,kr,words[0],words[1],words[2],words[3]);
        struct task_dyld_info own={0};mach_msg_type_number_t n=TASK_DYLD_INFO_COUNT;
        uint64_t own_slide=0;
        kr=task_info(mach_task_self(),TASK_DYLD_INFO,(task_info_t)&own,&n);
        if (!kr) kr=rd(mach_task_self(),own.all_image_info_addr+offsetof(struct dyld_all_image_infos,sharedCacheSlide),&own_slide,8);
        if (!kr) kr=rd(mach_task_self(),preferred+own_slide,words,sizeof words);
        printf("CACHE_WORDS local_pid=%d preferred=0x%" PRIx64 " kr=%u values=%" PRIx64 ",%" PRIx64 ",%" PRIx64 ",%" PRIx64 "\n",
            getpid(),preferred,kr,words[0],words[1],words[2],words[3]);
    }
    for (unsigned i=0;i<p.count && i<1024;i++) {
        struct image a={0};kr=rd(task,p.array+i*sizeof a,&a,sizeof a);
        if (kr) break;
        struct mach_header_64 h={0};char path[1024]={0};
        if (rd(task,a.base,&h,sizeof h)) continue;
        if (h.magic!=MH_MAGIC_64 || h.filetype!=MH_EXECUTE) continue;
        for (unsigned j=0;j<sizeof(path)-1;j++) {
            if (rd(task,a.path+j,path+j,1) || path[j]==0) break;
        }
        printf("MAIN_IMAGE index=%u base=0x%" PRIx64 " path=%s\n",i,a.base,path);
    }
    mach_port_deallocate(mach_task_self(),task);
    return 0;
}
