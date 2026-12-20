/* Native wire, capability, lifetime and no-senders checks against the guest. */
#include <dlfcn.h>
#include <mach/mach.h>
#include <mach/mach_vm.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/wait.h>
#include <unistd.h>

typedef kern_return_t (*create_fn)(task_t, mach_port_t *);
typedef kern_return_t (*redeem_fn)(mach_port_t, unsigned int, mach_port_t *);
static int failures;
static void check(const char *name, int passed, kern_return_t code) {
    printf("TOKEN_CHECK %s %s code=0x%x\n", name, passed ? "PASS" : "FAIL", code);
    fflush(stdout);
    if (!passed) ++failures;
}
int main(void) {
    alarm(25);
    create_fn create=(create_fn)dlsym(RTLD_DEFAULT,"task_create_identity_token");
    redeem_fn redeem=(redeem_fn)dlsym(RTLD_DEFAULT,"task_identity_token_get_task_port");
    if (!create || !redeem) { puts("TOKEN_API_MISSING"); return 1; }
    mach_port_t token=MACH_PORT_NULL,port=MACH_PORT_NULL;
    kern_return_t kr=create(mach_task_self(),&token);
    check("create_self",kr==KERN_SUCCESS && MACH_PORT_VALID(token),kr);
    if (failures) return 1;
    kr=redeem(token,0,&port);
    check("redeem_control_self",kr==0 && MACH_PORT_VALID(port),kr);
    if (MACH_PORT_VALID(port)) mach_port_deallocate(mach_task_self(),port);
    port=MACH_PORT_NULL;
    kr=redeem(token,1,&port);
    check("redeem_read",kr==0 && MACH_PORT_VALID(port),kr);
    if (kr==0 && MACH_PORT_VALID(port)) {
        task_basic_info_data_t info;
        mach_msg_type_number_t count=TASK_BASIC_INFO_COUNT;
        kr=task_info(port,TASK_BASIC_INFO,(task_info_t)&info,&count);
        check("read_task_info",kr==0,kr);
        volatile uint64_t original=0x715194d9ac39e027ULL;
        uint64_t copy=0; mach_vm_size_t size=0;
        kr=mach_vm_read_overwrite(port,(mach_vm_address_t)&original,sizeof(original),
            (mach_vm_address_t)&copy,&size);
        check("read_memory",kr==0 && size==sizeof(original) && copy==original,kr);
        uint64_t same=original;
        kr=mach_vm_write(port,(mach_vm_address_t)&original,(vm_offset_t)&same,sizeof(same));
        check("read_cannot_write",kr!=0 && original==same,kr);
        mach_port_deallocate(mach_task_self(),port);
    }
    port=MACH_PORT_NULL;
    kr=redeem(token,3,&port);
    check("redeem_name",kr==0 && MACH_PORT_VALID(port),kr);
    if (kr==0 && MACH_PORT_VALID(port)) {
        uint64_t source=17,out=0; mach_vm_size_t size=0;
        kr=mach_vm_read_overwrite(port,(mach_vm_address_t)&source,sizeof(source),
            (mach_vm_address_t)&out,&size);
        check("name_cannot_read",kr!=0,kr);
        mach_port_deallocate(mach_task_self(),port);
    }
    port=MACH_PORT_NULL;
    kr=redeem(token,2,&port);
    check("inspect_truthfully_unsupported",kr==46 && !MACH_PORT_VALID(port),kr);
    kr=redeem(token,4,&port);
    check("invalid_flavor",kr==KERN_INVALID_ARGUMENT && !MACH_PORT_VALID(port),kr);
    kr=redeem(mach_task_self(),0,&port);
    check("wrong_kernel_object_rejected",kr!=0 && !MACH_PORT_VALID(port),kr);
    mach_port_deallocate(mach_task_self(),token);
    unsigned int completed=0;
    for (unsigned int i=0;i<512;i++) {
        token=MACH_PORT_NULL;
        kr=create(mach_task_self(),&token);
        if (kr || !MACH_PORT_VALID(token)) break;
        kr=mach_port_deallocate(mach_task_self(),token);
        if (kr) break;
        ++completed;
    }
    check("no_senders_512_cycles",completed==512,kr);
    pid_t child=fork();
    if (child==0) { alarm(10); for (;;) pause(); }
    if (child<0) return 1;
    task_t child_task=MACH_PORT_NULL;
    kr=task_for_pid(mach_task_self(),child,&child_task);
    check("child_task_for_identity_test",kr==0 && MACH_PORT_VALID(child_task),kr);
    token=MACH_PORT_NULL;
    if (kr==0 && MACH_PORT_VALID(child_task)) {
        kr=create(child_task,&token);
        check("create_child_identity",kr==0 && MACH_PORT_VALID(token),kr);
        mach_port_deallocate(mach_task_self(),child_task);
        if (kr==0) {
            port=MACH_PORT_NULL;kr=redeem(token,1,&port);
            check("live_child_identity",kr==0 && MACH_PORT_VALID(port),kr);
            if (MACH_PORT_VALID(port)) mach_port_deallocate(mach_task_self(),port);
        }
    }
    kill(child,SIGTERM); waitpid(child,NULL,0);
    if (MACH_PORT_VALID(token)) {
        port=MACH_PORT_NULL;kr=redeem(token,0,&port);
        check("exited_identity_not_found",kr==56 && !MACH_PORT_VALID(port),kr);
        if (MACH_PORT_VALID(port)) mach_port_deallocate(mach_task_self(),port);
        mach_port_deallocate(mach_task_self(),token);
    }
    printf("TASK_IDENTITY_NATIVE_%s failures=%d\n",failures?"FAIL":"PASS",failures);
    return failures?1:0;
}
