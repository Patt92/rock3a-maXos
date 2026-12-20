/* Privileged lab observer. Uses genuine task_for_pid CONTROL acquisition only.
 * Never suspends, writes, resumes or terminates the target. Live register/frame
 * reads are inherently racy and are reported as observations, not backtraces
 * captured from a stopped process. Best-effort process deadline: 10 seconds; kernel waits may delay signals. */
#include <errno.h>
#include <inttypes.h>
#include <limits.h>
#include <signal.h>
#include <stddef.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <mach/mach.h>
#include <mach_debug/ipc_info.h>
#include <mach/mach_vm.h>
#include <mach/thread_info.h>
#include <mach/i386/thread_status.h>
#include <mach-o/loader.h>
#include <mach-o/dyld_images.h>
#define MAX_THREADS 16U
#define MAX_FRAMES 16U
#define MAX_IMAGES 16U
/* Stable x86_64 prefix, without treating remote pointers as local pointers. */
struct remote_dyld_prefix {
    uint32_t version, count;
    uint64_t array, notification;
    uint8_t detached, initialized, padding[6];
    uint64_t dyld_base;
};
struct remote_image { uint64_t base, path, modified; };
struct remote_frame { uint64_t previous, return_address; };
_Static_assert(sizeof(struct remote_dyld_prefix)==40,"64-bit dyld prefix ABI");
_Static_assert(sizeof(struct remote_image)==24,"64-bit dyld image ABI");
_Static_assert(sizeof(uintptr_t)==8,"x86_64-only observer");
_Static_assert(offsetof(struct dyld_all_image_infos,dyldImageLoadAddress)==32,"dyld prefix matches SDK ABI");
static void deadline(int signo) {
    (void)signo;
    static const char msg[]="STACKPROBE_TIMEOUT deadline=10s best_effort=1 target_unchanged=1\n";
    (void)write(STDERR_FILENO,msg,sizeof(msg)-1);
    _exit(124);
}
static int user_address(uint64_t address) {
    return address>=4096 && address<UINT64_C(0x0000800000000000);
}
static kern_return_t read_remote(task_t task,uint64_t address,void *output,size_t size) {
    if(!user_address(address) || size>4096 || size>UINT64_MAX-address ||
       !user_address(address+(uint64_t)size-1)) return KERN_INVALID_ADDRESS;
    mach_vm_size_t copied=0;
    kern_return_t kr=mach_vm_read_overwrite(task,(mach_vm_address_t)address,
        (mach_vm_size_t)size,(mach_vm_address_t)(uintptr_t)output,&copied);
    return kr==KERN_SUCCESS && copied!=(mach_vm_size_t)size ? KERN_FAILURE : kr;
}
/* Use SDK offsetof for appended dyld fields, and honor the remote byte extent. */
static kern_return_t read_dyld_field(task_t task,const struct task_dyld_info *info,
    size_t offset,void *output,size_t size) {
    if(offset>info->all_image_info_size || size>info->all_image_info_size-offset ||
       info->all_image_info_addr>UINT64_MAX-offset) return KERN_INVALID_ADDRESS;
    return read_remote(task,info->all_image_info_addr+offset,output,size);
}
static void print_cache(task_t task,const struct task_dyld_info *info,uint32_t version) {
    uint64_t slide=0,base=0; uint8_t uuid[16]={0};
    kern_return_t sk=KERN_INVALID_ARGUMENT,uk=KERN_INVALID_ARGUMENT,bk=KERN_INVALID_ARGUMENT;
    if(version>=12) sk=read_dyld_field(task,info,
        offsetof(struct dyld_all_image_infos,sharedCacheSlide),&slide,sizeof(slide));
    if(version>=13) uk=read_dyld_field(task,info,
        offsetof(struct dyld_all_image_infos,sharedCacheUUID),uuid,sizeof(uuid));
    if(version>=15) bk=read_dyld_field(task,info,
        offsetof(struct dyld_all_image_infos,sharedCacheBaseAddress),&base,sizeof(base));
    printf("STACKPROBE_CACHE slide_kr=%d slide=0x%016" PRIx64
        " uuid_kr=%d uuid=%02x%02x%02x%02x-%02x%02x-%02x%02x-%02x%02x-%02x%02x%02x%02x%02x%02x"
        " base_kr=%d base=0x%016" PRIx64 " slide_offset=%zu uuid_offset=%zu base_offset=%zu live_snapshot=1\n",
        sk,slide,uk,uuid[0],uuid[1],uuid[2],uuid[3],uuid[4],uuid[5],uuid[6],uuid[7],
        uuid[8],uuid[9],uuid[10],uuid[11],uuid[12],uuid[13],uuid[14],uuid[15],bk,base,
        offsetof(struct dyld_all_image_infos,sharedCacheSlide),
        offsetof(struct dyld_all_image_infos,sharedCacheUUID),
        offsetof(struct dyld_all_image_infos,sharedCacheBaseAddress));
}
static const char *run_state_name(integer_t state) {
    switch(state) {
    case TH_STATE_RUNNING:return "running";
    case TH_STATE_STOPPED:return "stopped";
    case TH_STATE_WAITING:return "waiting";
    case TH_STATE_UNINTERRUPTIBLE:return "uninterruptible";
    case TH_STATE_HALTED:return "halted";
    default:return "unknown";
    }
}
static uint64_t observed_main_base;
static void print_images(task_t task) {
    struct task_dyld_info info={0}; mach_msg_type_number_t n=TASK_DYLD_INFO_COUNT;
    kern_return_t kr=task_info(task,TASK_DYLD_INFO,(task_info_t)&info,&n);
    printf("STACKPROBE_DYLD kr=%d info_address=0x%016" PRIx64 " info_size=%" PRIu64 " format=%d\n",
        kr,(uint64_t)info.all_image_info_addr,(uint64_t)info.all_image_info_size,info.all_image_info_format);
    if(kr!=KERN_SUCCESS || info.all_image_info_format!=TASK_DYLD_ALL_IMAGE_INFO_64 ||
        info.all_image_info_size<sizeof(struct remote_dyld_prefix)) return;
    struct remote_dyld_prefix prefix={0};
    kr=read_remote(task,info.all_image_info_addr,&prefix,sizeof(prefix));
    printf("STACKPROBE_DYLD_PREFIX kr=%d version=%u images=%u array=0x%016" PRIx64 " dyld_base=0x%016" PRIx64 "\n",
        kr,prefix.version,prefix.count,prefix.array,prefix.dyld_base);
    if(kr!=KERN_SUCCESS) return;
    print_cache(task,&info,prefix.version);
    if(!user_address(prefix.array)) return;
    unsigned count=prefix.count<MAX_IMAGES ? prefix.count:MAX_IMAGES;
    int found=0;
    for(unsigned i=0;i<count;i++) {
        struct remote_image image={0};
        kr=read_remote(task,prefix.array+(uint64_t)i*sizeof(image),&image,sizeof(image));
        if(kr!=KERN_SUCCESS) { printf("STACKPROBE_IMAGE index=%u kr=%d\n",i,kr); break; }
        struct mach_header_64 header={0};
        kr=read_remote(task,image.base,&header,sizeof(header));
        printf("STACKPROBE_IMAGE index=%u base=0x%016" PRIx64 " path_address=0x%016" PRIx64 " header_kr=%d magic=0x%x filetype=%u\n",
            i,image.base,image.path,kr,header.magic,header.filetype);
        if(kr==KERN_SUCCESS && header.magic==MH_MAGIC_64 && header.filetype==MH_EXECUTE) {
            observed_main_base=image.base;
            printf("STACKPROBE_MAIN_IMAGE index=%u base=0x%016" PRIx64 "\n",i,image.base); found=1;
        }
    }
    printf("STACKPROBE_IMAGE_SUMMARY examined=%u total=%u main_found=%d live_snapshot=1\n",count,prefix.count,found);
}


static void print_ipc_identifiers(task_t task) {
    ipc_info_space_t space;memset(&space,0,sizeof(space));
    ipc_info_name_array_t table=NULL;ipc_info_tree_name_array_t tree=NULL;
    mach_msg_type_number_t count=0,treecount=0;
    kern_return_t kr=mach_port_space_info(task,&space,&table,&count,&tree,&treecount);
    printf("STACKPROBE_IPC_INFO kr=%d entries=%u tree=%u max_examined=512 identifiers_may_be_redacted=1\n",kr,count,treecount);
    if(kr!=KERN_SUCCESS) return;
    unsigned limit=count<512?count:512,shown=0,nonzero=0;
    for(unsigned i=0;i<limit;i++) if(table[i].iin_type&MACH_PORT_TYPE_PORT_RIGHTS) {
        ++shown;nonzero+=table[i].iin_object!=0;
        printf("STACKPROBE_IPC_ENTRY name=0x%x type=0x%x object_id=0x%x urefs=%u live_snapshot=1\n",table[i].iin_name,table[i].iin_type,table[i].iin_object,table[i].iin_urefs);
    }
    printf("STACKPROBE_IPC_SUMMARY examined=%u shown=%u nonzero_ids=%u truncated=%d\n",limit,shown,nonzero,count>limit);
    if(table&&count) vm_deallocate(mach_task_self(),(vm_address_t)(uintptr_t)table,(vm_size_t)count*sizeof(*table));
    if(tree&&treecount) vm_deallocate(mach_task_self(),(vm_address_t)(uintptr_t)tree,(vm_size_t)treecount*sizeof(*tree));
}

/* Field offsets derived from exact launchd21H1320 x86_64 shipped code,
 * hash f1d24e4b3426c1982c803a0ac75c94d5f1d546ec2b241651f765a0270940120c.
 * Constructor trace supplies existing endpoint addresses. Snapshot only. */

static void print_launchd_log_queue(task_t task) {
    if(!user_address(observed_main_base))return;
    uint64_t head=0;uint32_t count=0;
    kern_return_t a=read_remote(task,observed_main_base+0x66870,&head,sizeof(head));
    kern_return_t b=read_remote(task,observed_main_base+0x676e0,&count,sizeof(count));
    printf("STACKPROBE_LAUNCHD_LOG_QUEUE head_kr=%d count_kr=%d count=%u head=0x%llx inferred_layout=launchd21H1320 live_snapshot=1\n",a,b,count,(unsigned long long)head);
    unsigned seen=0,matched=0;
    while(a==KERN_SUCCESS && user_address(head) && seen<10000) {
        uint64_t record[10]={0};
        a=read_remote(task,head,record,sizeof(record));if(a!=KERN_SUCCESS)break;
        char label[256]={0},message[1024]={0};
        kern_return_t l=read_remote(task,record[2],label,sizeof(label)-1);
        int match=l==KERN_SUCCESS&&(strstr(label,"notifyd")||strstr(label,"logd"));
        if(match) {
            kern_return_t m=read_remote(task,record[5],message,sizeof(message)-1);
            for(unsigned k=0;message[k];k++)if(message[k]=='\n'||message[k]=='\r')message[k]=' ';
            printf("STACKPROBE_LAUNCHD_LOG index=%u label_kr=%d label=%s msg_kr=%d level=%u message=%s\n",seen,l,label,m,(unsigned)(record[1]&0xffffffff),message);matched++;
        }
        seen++;
        if(record[9]==head)break;
        head=record[9];
    }
    printf("STACKPROBE_LAUNCHD_LOG_SUMMARY examined=%u matched=%u next=0x%llx kr=%d bounded=1 live_snapshot=1\n",seen,matched,(unsigned long long)head,a);
}

static void print_endpoint_states(task_t task) {
    const size_t capacity=65536;char *text=calloc(1,capacity+1);
    if(!text) return;
    errno=0;long bytes=syscall(336,4,0,0,(uint64_t)0,text,(int)capacity);
    printf("STACKPROBE_ENDPOINT_MSGBUF bytes=%ld errno=%d max=%zu\n",bytes,errno,capacity);
    if(bytes<=0 || (size_t)bytes>capacity) {free(text);return;}
    text[bytes]=0;char *save=NULL;unsigned examined=0,matched=0;
    for(char *line=strtok_r(text,"\n",&save);line&&examined<512;line=strtok_r(NULL,"\n",&save)) {
        char *start=strstr(line,"RAVYN-PORT-CONSTRUCT ");if(!start)continue;++examined;
        int index=0,error=0;unsigned port=0,flags=0,limit=0,domain=0;
        unsigned long long guard=0;char name[256]={0};
        int fields=sscanf(start,"RAVYN-PORT-CONSTRUCT index=%d port=0x%x flags=0x%x guard=0x%llx qlimit=%u metadata_error=%d domain=%u service=%255[^\n]",&index,&port,&flags,&guard,&limit,&error,&domain,name);
        if(fields!=8 || error || domain!=1 || !(flags&0x400))continue;
        if(strcmp(name,"com.apple.logd")&&strcmp(name,"com.apple.system.notification_center")&&strcmp(name,"com.apple.cfprefsd.daemon"))continue;
        uint64_t words[8]={0};kern_return_t kr=read_remote(task,(uint64_t)guard+0x58,words,sizeof(words));
        uint16_t state=0;memcpy(&state,&words[6],sizeof(state));char prefix[9]={0};memcpy(prefix,&words[7],8);
        printf("STACKPROBE_ENDPOINT service=%s port=0x%x endpoint=0x%llx kr=%d owner=0x%llx port_object=0x%llx receive_source=0x%llx flags=0x%x watch_predicate=%d name_prefix=%s live_snapshot=1\n",
            name,port,guard,kr,(unsigned long long)words[0],(unsigned long long)words[1],(unsigned long long)words[3],state,(state&0x402)==2,prefix);
        if(kr==KERN_SUCCESS && user_address(words[0])) {
            uint8_t state_bytes[16]={0};uint32_t state164=0;int32_t pid3c8=0;
            char label[128]={0};
            kern_return_t a=read_remote(task,words[0]+0x118,state_bytes,sizeof(state_bytes));
            kern_return_t b=read_remote(task,words[0]+0x164,&state164,sizeof(state164));
            kern_return_t c=read_remote(task,words[0]+0x3c8,&pid3c8,sizeof(pid3c8));
            kern_return_t d=read_remote(task,words[0]+0x518,label,sizeof(label)-1);
            int32_t pid118=0;int16_t field11c=0;memcpy(&pid118,state_bytes,4);memcpy(&field11c,state_bytes+4,2);
            printf("STACKPROBE_ENDPOINT_OWNER service=%s owner=0x%llx label_kr=%d label=%s state118_kr=%d field118=%d field11c=%d state164_kr=%d state164=0x%x state3c8_kr=%d field3c8=%d inferred_layout=launchd21H1320 live_snapshot=1\n",
                name,(unsigned long long)words[0],d,label,a,pid118,field11c,b,state164,c,pid3c8);
            uint32_t pending[2]={0},attempts=0,reason=0;uint8_t launch_state=0;uint64_t throttle=0;
            kern_return_t e=read_remote(task,words[0]+0x110,pending,sizeof(pending));
            kern_return_t f=read_remote(task,words[0]+0x1a0,&launch_state,sizeof(launch_state));
            kern_return_t g=read_remote(task,words[0]+0x2d8,&throttle,sizeof(throttle));
            kern_return_t h=read_remote(task,words[0]+0x398,&attempts,sizeof(attempts));
            kern_return_t i=read_remote(task,words[0]+0x3cc,&reason,sizeof(reason));
            printf("STACKPROBE_JOB_LAUNCH service=%s pending_kr=%d field110=%u field114=%u state_kr=%d state1a0=%u throttle_kr=%d throttle2d8=0x%llx attempts_kr=%d attempts398=%u reason_kr=%d reason3cc=%u inferred_layout=launchd21H1320 live_snapshot=1\n",
                name,e,pending[0],pending[1],f,launch_state,g,(unsigned long long)throttle,h,attempts,i,reason);

        }
        ++matched;
    }
    printf("STACKPROBE_ENDPOINT_SUMMARY traces_examined=%u targets=%u bounded=1\n",examined,matched);free(text);
}
static void print_receive_queues(task_t task) {
    mach_port_name_array_t names=NULL;mach_port_type_array_t types=NULL;
    mach_msg_type_number_t nn=0,nt=0;
    kern_return_t kr=mach_port_names(task,&names,&nn,&types,&nt);
    printf("STACKPROBE_PORT_NAMES kr=%d names=%u types=%u max_examined=256\n",kr,nn,nt);
    if(kr!=KERN_SUCCESS) return;
    unsigned count=nn<nt?nn:nt;unsigned limit=count<256?count:256;
    unsigned receivers=0,nonempty=0,errors=0;
    for(unsigned i=0;i<limit;i++) if(types[i]&MACH_PORT_TYPE_RECEIVE) {
        ++receivers;mach_port_status_t st;memset(&st,0,sizeof(st));
        mach_msg_type_number_t n=MACH_PORT_RECEIVE_STATUS_COUNT;
        kr=mach_port_get_attributes(task,names[i],MACH_PORT_RECEIVE_STATUS,(mach_port_info_t)&st,&n);
        if(kr!=KERN_SUCCESS) ++errors;else if(st.mps_msgcount) ++nonempty;
        printf("STACKPROBE_QUEUE name=0x%x type=0x%x kr=%d qlimit=%u messages=%u seqno=%u psets=%u mscount=%u sendonce=%u sendrights=%d flags=0x%x live_snapshot=1\n",
            names[i],types[i],kr,st.mps_qlimit,st.mps_msgcount,st.mps_seqno,st.mps_pset,st.mps_mscount,st.mps_sorights,st.mps_srights,st.mps_flags);
    }
    printf("STACKPROBE_QUEUE_SUMMARY examined=%u receivers=%u nonempty=%u errors=%u truncated=%d\n",limit,receivers,nonempty,errors,count>limit);
    if(names&&nn) vm_deallocate(mach_task_self(),(vm_address_t)(uintptr_t)names,(vm_size_t)nn*sizeof(*names));
    if(types&&nt) vm_deallocate(mach_task_self(),(vm_address_t)(uintptr_t)types,(vm_size_t)nt*sizeof(*types));
}
static void print_thread(task_t task,thread_t thread,unsigned index) {
    thread_basic_info_data_t basic={0}; mach_msg_type_number_t n=THREAD_BASIC_INFO_COUNT;
    kern_return_t kr=thread_info(thread,THREAD_BASIC_INFO,(thread_info_t)&basic,&n);
    printf("STACKPROBE_THREAD index=%u info_kr=%d state=%d state_name=%s flags=0x%x suspend_count=%d sleep_time=%d cpu_usage=%d user=%d.%06d system=%d.%06d\n",
        index,kr,basic.run_state,run_state_name(basic.run_state),basic.flags,basic.suspend_count,basic.sleep_time,basic.cpu_usage,
        basic.user_time.seconds,basic.user_time.microseconds,basic.system_time.seconds,basic.system_time.microseconds);
    thread_identifier_info_data_t ident={0}; n=THREAD_IDENTIFIER_INFO_COUNT;
    kr=thread_info(thread,THREAD_IDENTIFIER_INFO,(thread_info_t)&ident,&n);
    printf("STACKPROBE_THREAD_ID index=%u kr=%d tid=%" PRIu64 " handle=0x%016" PRIx64 " dispatch_qaddr=0x%016" PRIx64 "\n",
        index,kr,(uint64_t)ident.thread_id,(uint64_t)ident.thread_handle,(uint64_t)ident.dispatch_qaddr);
    x86_thread_state64_t state={0}; n=x86_THREAD_STATE64_COUNT;
    kr=thread_get_state(thread,x86_THREAD_STATE64,(thread_state_t)&state,&n);
    printf("STACKPROBE_REGS index=%u kr=%d count=%u rip=0x%016" PRIx64 " rsp=0x%016" PRIx64 " rbp=0x%016" PRIx64 " rax=0x%016" PRIx64 " rdi=0x%016" PRIx64 " rsi=0x%016" PRIx64 "\n",
        index,kr,n,(uint64_t)state.__rip,(uint64_t)state.__rsp,(uint64_t)state.__rbp,(uint64_t)state.__rax,(uint64_t)state.__rdi,(uint64_t)state.__rsi);
    if(kr!=KERN_SUCCESS) return;
    if(state.__rax==UINT64_C(0x0100001f) && user_address(state.__rdi)) {
        mach_msg_header_t h;memset(&h,0,sizeof(h));
        kern_return_t hr=read_remote(task,state.__rdi,&h,sizeof(h));
        mach_port_type_t remote_type=0,local_type=0;
        kern_return_t rk=hr==KERN_SUCCESS?mach_port_type(task,h.msgh_remote_port,&remote_type):hr;
        kern_return_t lk=hr==KERN_SUCCESS?mach_port_type(task,h.msgh_local_port,&local_type):hr;
        printf("STACKPROBE_MACHMSG index=%u header_kr=%d options=0x%llx bits=0x%x size=%u remote=0x%x local=0x%x voucher=0x%x id=%d remote_type_kr=%d remote_type=0x%x local_type_kr=%d local_type=0x%x live_snapshot=1\n",
            index,hr,(unsigned long long)state.__rsi,h.msgh_bits,h.msgh_size,h.msgh_remote_port,h.msgh_local_port,h.msgh_voucher_port,h.msgh_id,rk,remote_type,lk,local_type);
    }
    uint64_t frame=state.__rbp, floor=state.__rsp;
    for(unsigned depth=0;depth<MAX_FRAMES;depth++) {
        if(!user_address(frame) || (frame&7) || frame<floor || frame-floor>UINT64_C(8)*1024*1024) {
            printf("STACKPROBE_FRAME_STOP index=%u depth=%u reason=invalid_or_outside_8MiB_stack_window frame=0x%016" PRIx64 "\n",index,depth,frame); break;
        }
        struct remote_frame pair={0}; kr=read_remote(task,frame,&pair,sizeof(pair));
        printf("STACKPROBE_FRAME index=%u depth=%u kr=%d frame=0x%016" PRIx64 " previous=0x%016" PRIx64 " return=0x%016" PRIx64 "\n",
            index,depth,kr,frame,pair.previous,pair.return_address);
        if(kr!=KERN_SUCCESS) break;
        if(!user_address(pair.return_address) || pair.previous<=frame) {
            printf("STACKPROBE_FRAME_STOP index=%u depth=%u reason=end_or_nonmonotonic_live_chain\n",index,depth); break;
        }
        frame=pair.previous;
    }
}

static int find_named_process(const char *name,int match_label) {
    FILE *stream=popen(match_label?"/bin/ps -wwaxo pid=,command=":"/bin/ps -axo pid=,comm=","r");
    if(!stream) { perror("STACKPROBE_PS"); return -1; }
    char line[4096]; int found=-1; unsigned lines=0;
    while(lines++<1024 && fgets(line,sizeof(line),stream)) {
        char *end=NULL;errno=0;long pid=strtol(line,&end,10);
        if(errno || end==line || pid<=0 || pid>INT_MAX) continue;
        while(*end==' ' || *end=='\t') ++end;
        size_t n=strlen(end);while(n && (end[n-1]=='\n'||end[n-1]=='\r'||end[n-1]==' ')) end[--n]=0;
        char *base=strrchr(end,'/');base=base?base+1:end;
        if((!match_label && strcmp(base,name)==0) || (match_label && strncmp(base,"xpcproxy ",9)==0 && strstr(base+9,name))) {
            found=(int)pid;printf("STACKPROBE_NAME name=%s pid=%d path=%s\n",name,found,end);break;
        }
    }
    int status=pclose(stream);
    printf("STACKPROBE_NAME_SCAN lines=%u ps_status=%d found=%d\n",lines,status,found);
    return found;
}
int main(int argc,char **argv) {
    int pid=1;
    if(argc>3 || (argc==3 && strcmp(argv[1],"--name") && strcmp(argv[1],"--label"))) { fprintf(stderr,"usage: %s [pid | --name basename | --label xpcproxy-label]\n",argv[0]); return 2; }
    if(argc==2) {
        char *end=NULL; errno=0; long value=strtol(argv[1],&end,10);
        if(errno || !end || *end || end==argv[1] || value<=0 || value>INT_MAX) {
            fprintf(stderr,"STACKPROBE_BAD_PID\n"); return 2;
        }
        pid=(int)value;
    }
    setvbuf(stdout,NULL,_IONBF,0);
    struct sigaction sa; memset(&sa,0,sizeof(sa));sa.sa_handler=deadline;
    sigemptyset(&sa.sa_mask);
    if(sigaction(SIGALRM,&sa,NULL)) return 2;
    alarm(10);
    if(argc==3) { pid=find_named_process(argv[2],strcmp(argv[1],"--label")==0); if(pid<0) { alarm(0);return 5; } }
    printf("STACKPROBE_BEGIN pid=%d max_threads=%u max_frames=%u acquisition=task_for_pid_control target_changes=none live_snapshot=1\n",pid,MAX_THREADS,MAX_FRAMES);
    task_t task=MACH_PORT_NULL;
    kern_return_t kr=task_for_pid(mach_task_self(),pid,&task);
    printf("STACKPROBE_ACQUIRE pid=%d kr=%d port_valid=%d\n",pid,kr,MACH_PORT_VALID(task));
    if(kr!=KERN_SUCCESS || !MACH_PORT_VALID(task)) {
        if(MACH_PORT_VALID(task)) mach_port_deallocate(mach_task_self(),task);
        alarm(0); return 3;
    }
    print_images(task);
    if(pid==1) { print_endpoint_states(task);print_launchd_log_queue(task); }
    print_receive_queues(task);
    print_ipc_identifiers(task);
    thread_act_array_t threads=NULL; mach_msg_type_number_t count=0;
    kr=task_threads(task,&threads,&count);
    printf("STACKPROBE_THREADS kr=%d total=%u examining=%u\n",kr,count,count<MAX_THREADS?count:MAX_THREADS);
    if(kr==KERN_SUCCESS) {
        unsigned limit=count<MAX_THREADS?count:MAX_THREADS;
        for(unsigned i=0;i<limit;i++) print_thread(task,threads[i],i);
        for(mach_msg_type_number_t i=0;i<count;i++) mach_port_deallocate(mach_task_self(),threads[i]);
        if(threads && count) vm_deallocate(mach_task_self(),(vm_address_t)(uintptr_t)threads,(vm_size_t)count*sizeof(*threads));
    }
    mach_port_deallocate(mach_task_self(),task); alarm(0);
    printf("STACKPROBE_END pid=%d threads_kr=%d\n",pid,kr);
    return kr==KERN_SUCCESS?0:4;
}
