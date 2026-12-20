/* Hardware breakpoint diagnostic for genuine WindowServer HID connection failure.
 * Observe its global event-system assignment and the subsequent clearing of
 * its notification-set field. Preserve original exception ports/debug state.
 */
#include <mach/mach.h>
#include <mach/mach_vm.h>
#include <mach/exception_types.h>
#include <mach/ndr.h>
#include <mach/i386/thread_status.h>
#include <mach-o/dyld_images.h>
#include <signal.h>
#include <errno.h>
#include <arpa/inet.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
extern int proc_pidpath(int,void *,uint32_t);
extern int csops_audittoken(pid_t,unsigned int,void *,size_t,audit_token_t *);
extern int csops(pid_t,unsigned int,void *,size_t);
static task_t target;
static int execution_watch;
static void entitlements(pid_t pid,audit_token_t *token,const char *which) {
    uint32_t header[2]={0};errno=0;
    int rc=token?csops_audittoken(pid,7,header,sizeof header,token):csops(pid,7,header,sizeof header);
    int error=errno;unsigned length=ntohl(header[1]);
    printf("HID_CONNECTION csops which=%s pid=%d rc=%d errno=%d magic=0x%x length=%u\n",which,pid,rc,error,ntohl(header[0]),length);
    if(length>8 && length<1048576 && (rc==0 || error==ERANGE)) {
        char *data=calloc(1,length+1);if(!data)return;errno=0;
        rc=token?csops_audittoken(pid,7,data,length,token):csops(pid,7,data,length);
        printf("HID_CONNECTION csops_blob which=%s rc=%d errno=%d xml=%.*s\n",which,rc,errno,rc?0:(int)(length-8),data+8);free(data);
    }
}
static void connection_state(uint64_t connection) {
    unsigned char data[0x100]={0};kern_return_t k;
    k=mach_vm_read_overwrite(target,connection,sizeof data,(mach_vm_address_t)data,(mach_vm_size_t[1]){0});
    printf("HID_CONNECTION object=0x%llx kr=%u\n",(unsigned long long)connection,k);if(k)return;
    for(unsigned i=0;i<sizeof data;i+=8){uint64_t value;memcpy(&value,data+i,8);printf("HID_CONNECTION_FIELD offset=0x%x value=0x%llx\n",i,(unsigned long long)value);}
    uint64_t flags_address;memcpy(&flags_address,data+0xf0,8);uint32_t flags=0;mach_vm_size_t got=0;
    k=mach_vm_read_overwrite(target,flags_address,4,(mach_vm_address_t)&flags,&got);
    printf("HID_CONNECTION flags=0x%x kr=%u bytes=%llu\n",flags,k,(unsigned long long)got);
    audit_token_t token={0},actual={0};memcpy(&token,data+0xc4,sizeof token);
    for(unsigned i=0;i<8;i++)printf("HID_CONNECTION_TOKEN index=%u value=%u\n",i,token.val[i]);
    mach_msg_type_number_t count=TASK_AUDIT_TOKEN_COUNT;
    k=task_info(target,TASK_AUDIT_TOKEN,(task_info_t)&actual,&count);
    printf("HID_CONNECTION task_audit kr=%u count=%u\n",k,count);
    for(unsigned i=0;i<8;i++)printf("HID_TASK_TOKEN index=%u value=%u\n",i,actual.val[i]);
    entitlements((pid_t)token.val[5],&token,"connection-token");
    if(!k)entitlements((pid_t)actual.val[5],&actual,"task-token");
    entitlements((pid_t)token.val[5],NULL,"pid-only");
}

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
            if(saved[j].state.__dr7&0xff){puts("HID_WATCH another debugger is active; refused");mach_port_deallocate(mach_task_self(),threads[i]);k=KERN_FAILURE;continue;}
            saved[j].thread=threads[i];saved_count++;
        }else mach_port_deallocate(mach_task_self(),threads[i]);
        x86_debug_state64_t d=saved[j].state;
        d.__dr0=address;d.__dr6=0;d.__dr7=execution_watch?0x401:0x90401;
        kern_return_t s=thread_set_state(saved[j].thread,x86_DEBUG_STATE64,(thread_state_t)&d,x86_DEBUG_STATE64_COUNT);
        if(s)k=s;
    }
    if(threads)vm_deallocate(mach_task_self(),(vm_address_t)threads,count*sizeof(thread_t));
    task_resume2(hold);
    printf("HID_WATCH arm address=0x%llx threads=%u kr=%u\n",(unsigned long long)address,count,k);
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
        printf("HID_WATCH_FRAME index=%u pc=0x%llx preferred=0x%llx\n",i,(unsigned long long)pair[1],(unsigned long long)(pair[1]-slide));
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
    printf("HID_WATCH reply=%u\n",k);
    mach_port_deallocate(mach_task_self(),m->thread.name);mach_port_deallocate(mach_task_self(),m->task.name);
}
int main(int argc,char **argv) {
    if(argc!=2)return 64;setbuf(stdout,NULL);int pid=atoi(argv[1]);char path[4096]={0};
    if(proc_pidpath(pid,path,sizeof path)<=0 || strcmp(path,"/System/Library/PrivateFrameworks/SkyLight.framework/Versions/A/Resources/WindowServer")){puts("HID_WATCH wrong executable");return 1;}
    kern_return_t k=task_for_pid(mach_task_self(),pid,&target);printf("HID_WATCH CONTROL pid=%d kr=%u\n",pid,k);if(k)return 1;
    struct task_dyld_info d={0};mach_msg_type_number_t n=TASK_DYLD_INFO_COUNT;
    k=task_info(mach_task_self(),TASK_DYLD_INFO,(task_info_t)&d,&n);uint64_t base=0;mach_vm_size_t got=0;
    if(!k)k=mach_vm_read_overwrite(mach_task_self(),d.all_image_info_addr+offsetof(struct dyld_all_image_infos,sharedCacheSlide),8,(mach_vm_address_t)&slide,&got);
    if(!k)k=mach_vm_read_overwrite(mach_task_self(),d.all_image_info_addr+offsetof(struct dyld_all_image_infos,sharedCacheBaseAddress),8,(mach_vm_address_t)&base,&got);
    const unsigned char expected[16]={0x24,0x68,0x18,0xc3,0x4b,0x9f,0x34,0x62,0xbc,0xaf,0xfd,0xf7,0x19,0x75,0xe5,0xfe};unsigned char uuid[16];
    if(k || rd(base+88,uuid,sizeof uuid) || memcmp(uuid,expected,16)){puts("HID_WATCH cache not ready or wrong UUID");kill(pid,SIGCONT);return 1;}
    exception_mask_t masks[EXC_TYPES_COUNT];mach_port_t ports[EXC_TYPES_COUNT];exception_behavior_t behaviors[EXC_TYPES_COUNT];thread_state_flavor_t flavors[EXC_TYPES_COUNT];n=EXC_TYPES_COUNT;
    k=task_get_exception_ports(target,EXC_MASK_BREAKPOINT,masks,&n,ports,behaviors,flavors);if(k){kill(pid,SIGCONT);return 1;}
    mach_port_t port=MACH_PORT_NULL;
    k=mach_port_allocate(mach_task_self(),MACH_PORT_RIGHT_RECEIVE,&port);
    if(!k)k=mach_port_insert_right(mach_task_self(),port,port,MACH_MSG_TYPE_MAKE_SEND);
    if(!k)k=task_set_exception_ports(target,EXC_MASK_BREAKPOINT,port,EXCEPTION_DEFAULT|MACH_EXCEPTION_CODES,THREAD_STATE_NONE);
    printf("HID_WATCH exception_port=%u kr=%u\n",port,k);
    uint64_t global=slide+0x7ff841c5f210ULL,object=0;
    int result=1,phase=0;
    if(!k && !watch_all(global)) {
        kill(pid,SIGCONT);struct timespec start,now;clock_gettime(CLOCK_MONOTONIC,&start);
        while(1) {
            union {struct request request;unsigned char bytes[1024];} buffer={0};
            k=mach_msg(&buffer.request.h,MACH_RCV_MSG|MACH_RCV_TIMEOUT,0,sizeof buffer,port,100,MACH_PORT_NULL);
            clock_gettime(CLOCK_MONOTONIC,&now);if(k==MACH_RCV_TIMED_OUT){if(now.tv_sec-start.tv_sec>25)break;continue;}if(k)break;
            struct request *m=&buffer.request;
            printf("HID_WATCH exception id=%d size=%u descriptors=%u type=%d code=%lld,%lld phase=%d\n",m->h.msgh_id,m->h.msgh_size,m->body.msgh_descriptor_count,m->exception,(long long)m->code[0],(long long)m->code[1],phase);
            if(m->h.msgh_id!=2405 || m->body.msgh_descriptor_count!=2 || m->exception!=EXC_BREAKPOINT){reply_to(m,KERN_FAILURE);break;}
            x86_thread_state64_t s={0};mach_msg_type_number_t sn=x86_THREAD_STATE64_COUNT;
            thread_get_state(m->thread.name,x86_THREAD_STATE64,(thread_state_t)&s,&sn);
            printf("HID_WATCH stop pc=0x%llx preferred=0x%llx\n",(unsigned long long)s.__rip,(unsigned long long)(s.__rip-slide));frames(&s);
            if(phase==0) {
                k=rd(global,&object,8);uint64_t words[24]={0};if(!k && object)k=rd(object,words,sizeof words);
                printf("HID_WATCH created object=0x%llx kr=%u\n",(unsigned long long)object,k);
                for(unsigned i=0;i<24;i++)printf("HID_WATCH_OBJECT offset=0x%x value=0x%llx\n",i*8,(unsigned long long)words[i]);
                if(k || !object || !words[5]){reply_to(m,KERN_SUCCESS);result=2;break;}
                phase=1;execution_watch=1;
                unsigned char opcode[3]={0};k=rd(slide+0x7ff802d520a5ULL,opcode,3);
                if(k || memcmp(opcode,"\x4c\x89\xe7",3)){puts("HID_CONNECTION wrong failure instruction");reply_to(m,KERN_SUCCESS);break;}
                k=watch_all(slide+0x7ff802d520a5ULL);reply_to(m,KERN_SUCCESS);if(k)break;
            }else {
                connection_state(s.__r12);
                restore_debug();saved_count=0;
                for(unsigned i=0;i<n;i++)task_set_exception_ports(target,masks[i],ports[i],behaviors[i],flavors[i]);
                reply_to(m,KERN_SUCCESS);result=0;break;
            }
        }
    }
    restore_debug();for(unsigned i=0;i<n;i++){task_set_exception_ports(target,masks[i],ports[i],behaviors[i],flavors[i]);if(MACH_PORT_VALID(ports[i]))mach_port_deallocate(mach_task_self(),ports[i]);}
    if(MACH_PORT_VALID(port))mach_port_destroy(mach_task_self(),port);kill(pid,SIGCONT);mach_port_deallocate(mach_task_self(),target);printf("HID_WATCH done=%d\n",result);return result;
}
