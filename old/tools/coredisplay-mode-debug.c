/* Pinned, reversible per-process diagnostic for the genuine Monterey WS.
 * Use launchctl debug --start-suspended, then select exactly the byte written
 * by CGXSetServerRunningInSafeMode. Do not change CPU or GPU capabilities.
 * Require CONTROL, exact executable path, cache UUID, setter instructions and
 * an empty virtual-display list. READ ports are never promoted or written.
 */
#include <errno.h>
#include <inttypes.h>
#include <mach/mach.h>
#include <mach/mach_vm.h>
#include <mach-o/dyld_images.h>
#include <signal.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
/* Public libproc entry exported by libSystem; this SDK omits libproc.h. */
extern int proc_pidpath(int,void *,uint32_t);
#define PROC_PIDPATHINFO_MAXSIZE 4096
static kern_return_t read_mem(task_t task,uint64_t address,void *buffer,size_t size) {
    mach_vm_size_t copied=0;
    kern_return_t kr=mach_vm_read_overwrite(task,address,size,(mach_vm_address_t)buffer,&copied);
    return kr?kr:(copied==size?0:KERN_FAILURE);
}
static task_suspension_token_t suspension=MACH_PORT_NULL;
static volatile sig_atomic_t watched_pid;
static void timed_out(int signal_number) {
    (void)signal_number;
    if(watched_pid>0)kill(watched_pid,SIGCONT);
    /* Exiting destroys the suspension send-once right, releasing its hold. */
    _exit(124);
}
static kern_return_t suspend_target(task_t task) {
    return task_suspend2(task,&suspension);
}
static void resume_target(task_t task) {
    (void)task;
    if(MACH_PORT_VALID(suspension))task_resume2(suspension);
    suspension=MACH_PORT_NULL;
}
int main(int argc,char **argv) {
    if(argc!=2)return 64;
    setbuf(stdout,NULL);signal(SIGALRM,timed_out);alarm(10);
    int pid=atoi(argv[1]);char path[PROC_PIDPATHINFO_MAXSIZE]={0};
    if(proc_pidpath(pid,path,sizeof path)<=0)return 1;
    const char *full="/System/Library/PrivateFrameworks/SkyLight.framework/Versions/A/Resources/WindowServer";
    const char *alias="/System/Library/PrivateFrameworks/SkyLight.framework/Resources/WindowServer";
    printf("CD_MODE_DEBUG pid=%d path=%s\n",pid,path);
    if(strcmp(path,full) && strcmp(path,alias)){puts("CD_MODE_DEBUG wrong executable, refused");return 1;}
    watched_pid=pid;
    struct task_dyld_info d={0};mach_msg_type_number_t count=TASK_DYLD_INFO_COUNT;
    kern_return_t kr=task_info(mach_task_self(),TASK_DYLD_INFO,(task_info_t)&d,&count);
    uint64_t base=0,slide=0;
    if(!kr)kr=read_mem(mach_task_self(),d.all_image_info_addr+offsetof(struct dyld_all_image_infos,sharedCacheBaseAddress),&base,8);
    if(!kr)kr=read_mem(mach_task_self(),d.all_image_info_addr+offsetof(struct dyld_all_image_infos,sharedCacheSlide),&slide,8);
    if(kr)return 1;
    const unsigned char expected_uuid[16]={0x24,0x68,0x18,0xc3,0x4b,0x9f,0x34,0x62,0xbc,0xaf,0xfd,0xf7,0x19,0x75,0xe5,0xfe};
    const unsigned char expected_setter[13]={0x55,0x48,0x89,0xe5,0x40,0x88,0x3d,0x27,0x68,0x39,0x40,0x5d,0xc3};
    task_t task=MACH_PORT_NULL;
    kr=task_for_pid(mach_task_self(),pid,&task);
    printf("CD_MODE_DEBUG CONTROL kr=%u port=%u slide=0x%"PRIx64"\n",kr,task,slide);
    if(kr)return 1;
    int result=1;unsigned char uuid[16],setter[13],old=0,after=0;uint64_t head=0;
    for(unsigned attempt=0;attempt<20;attempt++) {
        kr=suspend_target(task);if(kr)break;
        kr=read_mem(task,base+88,uuid,sizeof uuid);
        if(kr) {
            resume_target(task);kill(pid,SIGCONT);usleep(1000);continue;
        }
        if(memcmp(uuid,expected_uuid,16)){puts("CD_MODE_DEBUG cache UUID mismatch, refused");resume_target(task);break;}
        kr=read_mem(task,slide+0x7ff8017755b2ULL,setter,sizeof setter);
        if(kr || memcmp(setter,expected_setter,sizeof setter)){printf("CD_MODE_DEBUG setter mismatch kr=%u, refused\n",kr);resume_target(task);break;}
        kr=read_mem(task,slide+0x7ff841b08870ULL,&head,sizeof head);
        if(kr || head){printf("CD_MODE_DEBUG virtual displays already initialized head=0x%"PRIx64" kr=%u, refused\n",head,kr);resume_target(task);break;}
        const uint64_t flag=slide+0x7ff841b0bde4ULL;
        kr=read_mem(task,flag,&old,1);
        if(kr || old>1){printf("CD_MODE_DEBUG bad mode byte kr=%u old=%u\n",kr,old);resume_target(task);break;}
        unsigned char mode=1;
        kr=mach_vm_write(task,flag,(vm_offset_t)&mode,1);
        if(!kr)kr=read_mem(task,flag,&after,1);
        printf("CD_MODE_DEBUG mode_update kr=%u old=%u new=%u address=0x%"PRIx64"\n",kr,old,after,flag);
        if(!kr && after==1)result=0;
        resume_target(task);break;
    }
    int continued=kill(pid,SIGCONT);
    printf("CD_MODE_DEBUG result=%d SIGCONT=%d errno=%d\n",result,continued,errno);
    mach_port_deallocate(mach_task_self(),task);
    return result;
}
