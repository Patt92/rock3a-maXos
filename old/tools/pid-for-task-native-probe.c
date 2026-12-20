#include <mach/mach.h>
#include <mach/mach_vm.h>
#include <errno.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/syscall.h>
#include <sys/wait.h>
#include <unistd.h>
static int failures,checks;
static void check(const char *label,int ok,kern_return_t kr,int actual,int expected) {
    checks++;if(!ok)failures++;
    printf("PID_FOR_TASK check=%s pass=%d kr=%u actual=%d expected=%d\n",label,ok,kr,actual,expected);
}
static void pid_check(const char *label,mach_port_t port,pid_t expected,int success) {
    pid_t got=-777;kern_return_t kr=pid_for_task(port,&got);
    check(label,success?(kr==KERN_SUCCESS && got==expected):(kr!=KERN_SUCCESS && got==-1),kr,got,expected);
}
#pragma clang diagnostic push
#pragma clang diagnostic ignored "-Wdeprecated-declarations"
/* Exercise the backported syscall directly; the Catalina SDK lacks its API. */
static mach_port_t acquire(pid_t pid,int flavor) {
    mach_port_t port=MACH_PORT_NULL;kern_return_t kr;
    if(flavor==0)kr=task_for_pid(mach_task_self(),pid,&port);
    else if(flavor==1) {errno=0;long status=syscall(539,mach_task_self(),pid,&port);kr=status==0?0:(kern_return_t)(errno?errno:status);}
    else kr=task_name_for_pid(mach_task_self(),pid,&port);
    check(flavor==0?"acquire_control":flavor==1?"acquire_read":"acquire_name",kr==0 && MACH_PORT_VALID(port),kr,port,1);
    return port;
}
#pragma clang diagnostic pop
static void target_checks(pid_t pid) {
    for(int flavor=0;flavor<3;flavor++) {
        mach_port_t port=acquire(pid,flavor);if(!MACH_PORT_VALID(port))continue;
        pid_check(flavor==0?"control_identity":flavor==1?"read_identity":"name_identity",port,pid,1);
        if(flavor==2) {
            mach_vm_size_t got=0;uint64_t value=0;
            kern_return_t kr=mach_vm_read_overwrite(port,(mach_vm_address_t)(uintptr_t)&checks,sizeof value,(mach_vm_address_t)&value,&got);
            check("name_cannot_read",kr!=0,kr,got,0);
            if(pid!=getpid()) {kr=task_suspend(port);check("name_cannot_suspend",kr!=0,kr,0,0);if(kr==0)task_resume(port);}
            mach_port_t upgraded=MACH_PORT_NULL;kr=task_get_special_port(port,TASK_KERNEL_PORT,&upgraded);
            check("name_cannot_upgrade",kr!=0 || !MACH_PORT_VALID(upgraded),kr,upgraded,0);
            if(MACH_PORT_VALID(upgraded))mach_port_deallocate(mach_task_self(),upgraded);
        }
        mach_port_deallocate(mach_task_self(),port);
    }
}
int main(void) {
    setbuf(stdout,NULL);alarm(20);
    target_checks(getpid());
    int pipes[2];if(pipe(pipes))return 2;
    pid_t child=fork();if(child<0)return 2;
    if(child==0){close(pipes[1]);char c;(void)read(pipes[0],&c,1);_exit(0);}
    close(pipes[0]);target_checks(child);
    mach_port_t dead=acquire(child,2);close(pipes[1]);int status;waitpid(child,&status,0);
    for(unsigned i=0;i<100;i++){mach_port_type_t type=0;if(mach_port_type(mach_task_self(),dead,&type)!=0 || type&MACH_PORT_TYPE_DEAD_NAME)break;usleep(1000);}
    pid_check("dead_target_rejected",dead,-1,0);if(MACH_PORT_VALID(dead))mach_port_deallocate(mach_task_self(),dead);
    pid_check("null_rejected",MACH_PORT_NULL,-1,0);pid_check("dead_name_rejected",MACH_PORT_DEAD,-1,0);
    mach_port_t unrelated=MACH_PORT_NULL;kern_return_t kr=mach_port_allocate(mach_task_self(),MACH_PORT_RIGHT_RECEIVE,&unrelated);
    if(!kr)kr=mach_port_insert_right(mach_task_self(),unrelated,unrelated,MACH_MSG_TYPE_MAKE_SEND);
    check("allocate_unrelated",kr==0,kr,unrelated,1);pid_check("wrong_kobject_rejected",unrelated,-1,0);mach_port_destroy(mach_task_self(),unrelated);
    printf("PID_FOR_TASK checks=%d failures=%d result=%s\n",checks,failures,failures?"FAIL":"PASS");return failures?1:0;
}
