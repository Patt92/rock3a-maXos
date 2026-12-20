#include <errno.h>
#include <limits.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <unistd.h>
#include <sys/wait.h>
#include <mach/mach.h>
#include <mach/mach_vm.h>
#include <mach/task_info.h>
static volatile uint64_t marker=0x1320cafe7654abcdULL;
static int checks, failures;
static void check(const char *name,int ok,long rc) {
    ++checks; failures+=!ok;
    printf("TASKREAD_TEST %s pass=%d rc=%ld\n",name,ok,rc); fflush(stdout);
}
static long acquire(mach_port_t anchor,int pid,mach_port_t *port) {
    errno=0; return syscall(539,anchor,pid,port);
}
int main(void) {
    mach_port_t rdport=MACH_PORT_NULL, bad=123;
    long rc=acquire(mach_task_self(),0,&bad);
    check("kernel_denied",rc==-1 && errno==EPERM && bad==MACH_PORT_NULL,rc);
    bad=123; rc=acquire(MACH_PORT_NULL,getpid(),&bad);
    check("invalid_anchor",rc==-1 && errno==EINVAL && bad==MACH_PORT_NULL,rc);
    bad=123; rc=acquire(mach_task_self(),INT_MAX,&bad);
    check("missing_pid",rc==-1 && errno==ESRCH && bad==MACH_PORT_NULL,rc);
    rc=acquire(mach_task_self(),getpid(),&rdport);
    check("self_read",rc==0 && MACH_PORT_VALID(rdport) && rdport!=mach_task_self(),rc);
    if(rc || !MACH_PORT_VALID(rdport)) return 1;
    struct task_basic_info_64 bi;
    mach_msg_type_number_t n=TASK_BASIC_INFO_64_COUNT;
    kern_return_t kr=task_info(rdport,TASK_BASIC_INFO_64,(task_info_t)&bi,&n);
    check("basic_info",kr==KERN_SUCCESS,kr);
    struct task_dyld_info di; n=TASK_DYLD_INFO_COUNT;
    kr=task_info(rdport,TASK_DYLD_INFO,(task_info_t)&di,&n);
    check("dyld_info",kr==KERN_SUCCESS && di.all_image_info_addr!=0,kr);
    uint64_t value=0; mach_vm_size_t copied=0;
    kr=mach_vm_read_overwrite(rdport,(mach_vm_address_t)(uintptr_t)&marker,sizeof(value),(mach_vm_address_t)(uintptr_t)&value,&copied);
    check("self_read_memory",kr==KERN_SUCCESS && copied==sizeof(value) && value==marker,kr);
    int loops=1;
    for(int i=0;i<64;i++) {
        mach_port_t again=MACH_PORT_NULL;
        if(acquire(mach_task_self(),getpid(),&again) || !MACH_PORT_VALID(again)) { loops=0; break; }
        mach_port_deallocate(mach_task_self(),again);
    }
    check("repeat_acquire_release",loops,loops);
    mach_port_deallocate(mach_task_self(),rdport);
    int pipefd[2]; if(pipe(pipefd)) return 2;
    pid_t child=fork();
    if(child==0) {
        close(pipefd[1]); char c;
        ssize_t got;
        do { got=read(pipefd[0],&c,1); } while(got<0 && errno==EINTR);
        _exit(marker==0x1320cafe7654abcdULL ? 0 : 99);
    }
    if(child<0) return 2;
    close(pipefd[0]); rdport=MACH_PORT_NULL;
    rc=acquire(mach_task_self(),child,&rdport);
    check("child_read",rc==0 && MACH_PORT_VALID(rdport),rc);
    if(rc==0 && MACH_PORT_VALID(rdport)) {
        value=0; copied=0;
        kr=mach_vm_read_overwrite(rdport,(mach_vm_address_t)(uintptr_t)&marker,sizeof(value),(mach_vm_address_t)(uintptr_t)&value,&copied);
        check("child_read_memory",kr==KERN_SUCCESS && copied==sizeof(value) && value==marker,kr);
        uint64_t replacement=0;
        kr=mach_vm_write(rdport,(mach_vm_address_t)(uintptr_t)&marker,(vm_offset_t)(uintptr_t)&replacement,sizeof(replacement));
        check("write_denied",kr!=KERN_SUCCESS,kr);
        mach_vm_address_t address=0;
        kr=mach_vm_allocate(rdport,&address,4096,VM_FLAGS_ANYWHERE);
        check("allocate_denied",kr!=KERN_SUCCESS,kr);
        kr=mach_vm_protect(rdport,(mach_vm_address_t)(uintptr_t)&marker,1,0,VM_PROT_READ);
        check("protect_denied",kr!=KERN_SUCCESS,kr);
        mach_port_t control=MACH_PORT_NULL;
        kr=task_get_special_port(rdport,TASK_KERNEL_PORT,&control);
        check("control_port_get_denied",kr!=KERN_SUCCESS && control==MACH_PORT_NULL,kr);
        if(MACH_PORT_VALID(control)) mach_port_deallocate(mach_task_self(),control);
        thread_act_array_t threads=0; mach_msg_type_number_t count=0;
        kr=task_threads(rdport,&threads,&count);
        check("unported_task_threads_denied",kr!=KERN_SUCCESS,kr);
        if(kr==KERN_SUCCESS) {
            for(mach_msg_type_number_t i=0;i<count;i++) mach_port_deallocate(mach_task_self(),threads[i]);
            vm_deallocate(mach_task_self(),(vm_address_t)threads,count*sizeof(*threads));
        }
        exception_mask_t masks[EXC_TYPES_COUNT];
        exception_handler_t ports[EXC_TYPES_COUNT]={0};
        exception_behavior_t behaviors[EXC_TYPES_COUNT];
        thread_state_flavor_t flavors[EXC_TYPES_COUNT];
        mach_msg_type_number_t exception_count=EXC_TYPES_COUNT;
        kr=task_get_exception_ports(rdport,EXC_MASK_ALL,masks,&exception_count,ports,behaviors,flavors);
        check("exception_port_extraction_denied",kr!=KERN_SUCCESS,kr);
        if(kr==KERN_SUCCESS) {
            for(mach_msg_type_number_t i=0;i<exception_count;i++)
                if(MACH_PORT_VALID(ports[i])) mach_port_deallocate(mach_task_self(),ports[i]);
        }
        kr=task_set_exception_ports(rdport,EXC_MASK_BAD_ACCESS,MACH_PORT_NULL,EXCEPTION_DEFAULT,THREAD_STATE_NONE);
        check("exception_port_mutation_denied",kr!=KERN_SUCCESS,kr);
        mach_vm_address_t alias=0;
        mach_vm_size_t page=(mach_vm_size_t)getpagesize();
        mach_vm_address_t source_page=(mach_vm_address_t)(uintptr_t)&marker & ~(page-1);
        vm_prot_t cur=VM_PROT_NONE,max=VM_PROT_NONE;
        kr=mach_vm_remap(mach_task_self(),&alias,page,0,VM_FLAGS_ANYWHERE,
            rdport,source_page,FALSE,&cur,&max,VM_INHERIT_NONE);
        check("unported_shared_remap_denied",kr!=KERN_SUCCESS,kr);
        if(kr==KERN_SUCCESS) mach_vm_deallocate(mach_task_self(),alias,page);
        kr=task_terminate(rdport);
        check("terminate_denied",kr!=KERN_SUCCESS,kr);
        check("child_still_alive",kill(child,0)==0,errno);
        value=0; copied=0;
        kr=mach_vm_read_overwrite(rdport,(mach_vm_address_t)(uintptr_t)&marker,sizeof(value),(mach_vm_address_t)(uintptr_t)&value,&copied);
        check("child_marker_preserved",kr==KERN_SUCCESS && value==marker,kr);
    }
    close(pipefd[1]); int status=0;
    pid_t waited=waitpid(child,&status,0);
    check("child_clean_exit",waited==child && WIFEXITED(status) && WEXITSTATUS(status)==0,status);
    if(MACH_PORT_VALID(rdport)) {
        mach_port_type_t type=0;
        kr=mach_port_type(mach_task_self(),rdport,&type);
        check("read_port_revoked_on_exit",kr==KERN_SUCCESS && (type&MACH_PORT_TYPE_DEAD_NAME),kr);
        mach_port_deallocate(mach_task_self(),rdport);
    }
    n=TASK_BASIC_INFO_64_COUNT;
    kr=task_info(mach_task_self(),TASK_BASIC_INFO_64,(task_info_t)&bi,&n);
    check("control_regression",kr==KERN_SUCCESS,kr);
    mach_vm_address_t local=0;
    kr=mach_vm_allocate(mach_task_self(),&local,4096,VM_FLAGS_ANYWHERE);
    check("control_allocate_regression",kr==KERN_SUCCESS,kr);
    if(kr==KERN_SUCCESS) mach_vm_deallocate(mach_task_self(),local,4096);
    printf("TASKREAD_RESULT checks=%d failures=%d\n",checks,failures);
    return failures?1:0;
}
