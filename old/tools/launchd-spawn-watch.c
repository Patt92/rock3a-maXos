/* Observe the native posix_spawn syscall return in genuine PID1; no code patch.
 * Hardware breakpoint only; preserve exception ports and debug registers. */
#include <dlfcn.h>
#include <mach/mach.h>
#include <mach/mach_vm.h>
#include <mach/exception_types.h>
#include <mach/ndr.h>
#include <mach/i386/thread_status.h>
#include <mach-o/dyld_images.h>
#include <signal.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
extern int proc_pidpath(int,void *,uint32_t);
static task_t target;
static uint64_t slide;
struct saved_debug {thread_t thread;x86_debug_state64_t state;};
static struct saved_debug saved[128];
static unsigned saved_count;
static kern_return_t rd(uint64_t a,void *b,size_t n) {
    mach_vm_size_t got=0;kern_return_t k=mach_vm_read_overwrite(target,a,n,(mach_vm_address_t)b,&got);
    return k?k:(got==n?0:KERN_FAILURE);
}
static int watch_all(uint64_t address) {
    task_suspension_token_t hold=MACH_PORT_NULL;
    kern_return_t k=task_suspend2(target,&hold);if(k)return k;
    thread_act_array_t threads=NULL;mach_msg_type_number_t count=0;
    k=task_threads(target,&threads,&count);
    if(!k)for(unsigned i=0;i<count;i++) {
        unsigned j;for(j=0;j<saved_count;j++)if(saved[j].thread==threads[i])break;
        if(j==saved_count) {
            if(j==128){mach_port_deallocate(mach_task_self(),threads[i]);k=KERN_RESOURCE_SHORTAGE;continue;}
            mach_msg_type_number_t n=x86_DEBUG_STATE64_COUNT;
            kern_return_t g=thread_get_state(threads[i],x86_DEBUG_STATE64,(thread_state_t)&saved[j].state,&n);
            if(g){mach_port_deallocate(mach_task_self(),threads[i]);k=g;continue;}
            if(saved[j].state.__dr7&0xff){puts("SPAWN_WATCH another debugger is active; refused");mach_port_deallocate(mach_task_self(),threads[i]);k=KERN_FAILURE;continue;}
            saved[j].thread=threads[i];saved_count++;
        }else mach_port_deallocate(mach_task_self(),threads[i]);
        x86_debug_state64_t d=saved[j].state;
        d.__dr0=address;d.__dr6=0;d.__dr7=0x401;
        kern_return_t s=thread_set_state(saved[j].thread,x86_DEBUG_STATE64,(thread_state_t)&d,x86_DEBUG_STATE64_COUNT);
        if(s)k=s;
    }
    if(threads)vm_deallocate(mach_task_self(),(vm_address_t)threads,count*sizeof(thread_t));
    task_resume2(hold);
    printf("SPAWN_WATCH arm address=0x%llx threads=%u kr=%u\n",(unsigned long long)address,count,k);
    return k;
}
static void restore_debug(void) {
    task_suspension_token_t hold=MACH_PORT_NULL;
    kern_return_t k=task_suspend2(target,&hold);
    for(unsigned i=0;i<saved_count;i++) {
        thread_set_state(saved[i].thread,x86_DEBUG_STATE64,(thread_state_t)&saved[i].state,x86_DEBUG_STATE64_COUNT);
        mach_port_deallocate(mach_task_self(),saved[i].thread);
    }
    if(!k)task_resume2(hold);
}
static void frames(x86_thread_state64_t *s) {
    uint64_t fp=s->__rbp;
    for(unsigned i=0;i<20;i++) {
        uint64_t pair[2];
        if(fp<s->__rsp || fp>=0x800000000000ULL || (fp&7) || rd(fp,pair,sizeof pair))break;
        printf("SPAWN_WATCH_FRAME index=%u pc=0x%llx preferred=0x%llx\n",i,(unsigned long long)pair[1],(unsigned long long)(pair[1]-slide));
        if(pair[0]<=fp || pair[0]-fp>0x100000)break;
        fp=pair[0];
    }
}
#pragma pack(push,4)
struct request {mach_msg_header_t h;mach_msg_body_t body;mach_msg_port_descriptor_t thread,task;NDR_record_t ndr;exception_type_t exception;mach_msg_type_number_t count;mach_exception_data_type_t code[2];};
struct reply {mach_msg_header_t h;NDR_record_t ndr;kern_return_t result;};
#pragma pack(pop)
static void reply_to(struct request *m,kern_return_t result) {
    struct reply r={0};r.h.msgh_bits=MACH_MSGH_BITS(MACH_MSG_TYPE_MOVE_SEND_ONCE,0);r.h.msgh_remote_port=m->h.msgh_remote_port;r.h.msgh_size=sizeof r;r.h.msgh_id=m->h.msgh_id+100;r.ndr=NDR_record;r.result=result;
    kern_return_t k=mach_msg(&r.h,MACH_SEND_MSG|MACH_SEND_TIMEOUT,sizeof r,0,MACH_PORT_NULL,1000,MACH_PORT_NULL);
    printf("SPAWN_WATCH reply=%u\n",k);
    mach_port_deallocate(mach_task_self(),m->thread.name);mach_port_deallocate(mach_task_self(),m->task.name);
}
int main(int argc,char **argv) {
    puts("DISABLED: rejected PID1 diagnostic; use kernel ravyn_spawntrace instead"); return 78;
    if(argc!=2)return 64;setbuf(stdout,NULL);int pid=atoi(argv[1]);char path[4096]={0};
    if(proc_pidpath(pid,path,sizeof path)<=0 || (pid!=1 || strcmp(path,"/sbin/launchd"))){puts("SPAWN_WATCH wrong executable");return 1;}
    kern_return_t k=task_for_pid(mach_task_self(),pid,&target);printf("SPAWN_WATCH CONTROL pid=%d kr=%u\n",pid,k);if(k)return 1;
    struct task_dyld_info d={0};mach_msg_type_number_t n=TASK_DYLD_INFO_COUNT;
    k=task_info(mach_task_self(),TASK_DYLD_INFO,(task_info_t)&d,&n);uint64_t base=0;mach_vm_size_t got=0;
    if(!k)k=mach_vm_read_overwrite(mach_task_self(),d.all_image_info_addr+offsetof(struct dyld_all_image_infos,sharedCacheSlide),8,(mach_vm_address_t)&slide,&got);
    if(!k)k=mach_vm_read_overwrite(mach_task_self(),d.all_image_info_addr+offsetof(struct dyld_all_image_infos,sharedCacheBaseAddress),8,(mach_vm_address_t)&base,&got);
    const unsigned char expected[16]={0x24,0x68,0x18,0xc3,0x4b,0x9f,0x34,0x62,0xbc,0xaf,0xfd,0xf7,0x19,0x75,0xe5,0xfe};unsigned char uuid[16];
    if(k || rd(base+88,uuid,sizeof uuid) || memcmp(uuid,expected,16)){puts("SPAWN_WATCH cache not ready or wrong UUID");return 1;}
    exception_mask_t masks[EXC_TYPES_COUNT];mach_port_t ports[EXC_TYPES_COUNT];exception_behavior_t behaviors[EXC_TYPES_COUNT];thread_state_flavor_t flavors[EXC_TYPES_COUNT];n=EXC_TYPES_COUNT;
    k=task_get_exception_ports(target,EXC_MASK_BREAKPOINT,masks,&n,ports,behaviors,flavors);if(k){return 1;}
    mach_port_t port=MACH_PORT_NULL;
    k=mach_port_allocate(mach_task_self(),MACH_PORT_RIGHT_RECEIVE,&port);
    if(!k)k=mach_port_insert_right(mach_task_self(),port,port,MACH_MSG_TYPE_MAKE_SEND);
    if(!k)k=task_set_exception_ports(target,EXC_MASK_BREAKPOINT,port,EXCEPTION_DEFAULT|MACH_EXCEPTION_CODES,THREAD_STATE_NONE);
    printf("SPAWN_WATCH exception_port=%u kr=%u\n",port,k);
    unsigned char *entry=dlsym(RTLD_DEFAULT,"__posix_spawn");
    uint64_t global=0;
    if(entry) {
        printf("SPAWN_WATCH __posix_spawn=%p bytes=",entry);
        for(unsigned i=0;i<24;i++)printf("%02x",entry[i]);puts("");
        for(unsigned i=0;i<21;i++)if(entry[i]==0x0f && entry[i+1]==0x05) {global=(uint64_t)(uintptr_t)(entry+i+2);break;}
        unsigned char remote[24]={0};
        if(rd((uint64_t)(uintptr_t)entry,remote,sizeof remote) || memcmp(remote,entry,sizeof remote))global=0;
    }
    if(!global)k=KERN_FAILURE;
    int result=1,phase=0;unsigned hits=0;
    if(!k && !watch_all(global)) {
        struct timespec start,now;clock_gettime(CLOCK_MONOTONIC,&start);
        while(1) {
            union {struct request request;unsigned char bytes[1024];} buffer={0};
            k=mach_msg(&buffer.request.h,MACH_RCV_MSG|MACH_RCV_TIMEOUT,0,sizeof buffer,port,100,MACH_PORT_NULL);
            clock_gettime(CLOCK_MONOTONIC,&now);if(k==MACH_RCV_TIMED_OUT){if(now.tv_sec-start.tv_sec>25)break;continue;}if(k)break;
            struct request *m=&buffer.request;
            printf("SPAWN_WATCH exception id=%d size=%u descriptors=%u type=%d code=%lld,%lld phase=%d\n",m->h.msgh_id,m->h.msgh_size,m->body.msgh_descriptor_count,m->exception,(long long)m->code[0],(long long)m->code[1],phase);
            if(m->h.msgh_id!=2405 || m->body.msgh_descriptor_count!=2 || m->exception!=EXC_BREAKPOINT){reply_to(m,KERN_FAILURE);break;}
            x86_thread_state64_t s={0};mach_msg_type_number_t sn=x86_THREAD_STATE64_COUNT;
            thread_get_state(m->thread.name,x86_THREAD_STATE64,(thread_state_t)&s,&sn);
            printf("SPAWN_WATCH stop pc=0x%llx preferred=0x%llx\n",(unsigned long long)s.__rip,(unsigned long long)(s.__rip-slide));frames(&s);
            ++hits;
            printf("SPAWN_RETURN eax=%u carry=%u adesc=0x%llx pathptr=0x%llx hit=%u\n",(unsigned)s.__rax,(unsigned)(s.__rflags&1),(unsigned long long)s.__rdx,(unsigned long long)s.__rsi,hits);
            if((unsigned)s.__rax!=22 || !(s.__rflags&1)) {
                s.__rflags|=1ULL<<16;
                thread_set_state(m->thread.name,x86_THREAD_STATE64,(thread_state_t)&s,x86_THREAD_STATE64_COUNT);
                reply_to(m,KERN_SUCCESS);
                if(hits>=96)break;
                continue;
            }
            char image[256]={0};
            if(!rd(s.__rsi,image,sizeof image-1))printf("SPAWN_IMAGE %s\n",image);
            uint64_t descriptor[14]={0};
            if(!rd(s.__rdx,descriptor,sizeof descriptor)) {
                for(unsigned i=0;i<14;i++)printf("SPAWN_DESC index=%u value=0x%llx\n",i,(unsigned long long)descriptor[i]);
                if(descriptor[0]>0 && descriptor[0]<=4096) {
                    uint32_t attrs[1024]={0};size_t bytes=(size_t)descriptor[0];
                    if(!rd(descriptor[1],attrs,bytes))for(size_t i=0;i<bytes/4;i++)printf("SPAWN_ATTR offset=0x%zx value=0x%x\n",i*4,attrs[i]);
                }
                if(descriptor[4]>0 && descriptor[4]<=4096) {
                    uint32_t actions[1024]={0};size_t bytes=(size_t)descriptor[4];
                    if(!rd(descriptor[5],actions,bytes))for(size_t i=0;i<bytes/4;i++)printf("SPAWN_PORT_ACTION offset=0x%zx value=0x%x\n",i*4,actions[i]);
                }
            }
            restore_debug();saved_count=0;
            for(unsigned i=0;i<n;i++)task_set_exception_ports(target,masks[i],ports[i],behaviors[i],flavors[i]);
            reply_to(m,KERN_SUCCESS);result=0;break;
        }
    }
    restore_debug();for(unsigned i=0;i<n;i++){task_set_exception_ports(target,masks[i],ports[i],behaviors[i],flavors[i]);if(MACH_PORT_VALID(ports[i]))mach_port_deallocate(mach_task_self(),ports[i]);}
    if(MACH_PORT_VALID(port))mach_port_destroy(mach_task_self(),port);mach_port_deallocate(mach_task_self(),target);printf("SPAWN_WATCH done=%d\n",result);return result;
}
