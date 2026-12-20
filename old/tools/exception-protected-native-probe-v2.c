/* Native protected-identity RPC/capability test. Only this process and its child. */
#include <dlfcn.h>
#include <mach/mach.h>
#include <mach/mach_vm.h>
#include <mach/exception_types.h>
#include <mach/i386/thread_status.h>
#include <mach/ndr.h>
#include <pthread.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/wait.h>
#include <unistd.h>
#define PROTECTED 4
#define WIRE_BEHAVIOR (MACH_EXCEPTION_CODES|PROTECTED)
typedef kern_return_t (*redeem_fn)(mach_port_t,unsigned int,mach_port_t *);
static int checks,failures;
static void check(const char *what,int pass,kern_return_t kr) {
 printf("PROTECTED_CHECK %s pass=%d kr=%u\n",what,pass,kr);++checks;if(!pass)++failures;
}
#pragma pack(push,4)
struct request {mach_msg_header_t h;mach_msg_body_t body;mach_msg_port_descriptor_t token;NDR_record_t ndr;uint64_t thread_id;exception_type_t exception;mach_msg_type_number_t count;int64_t code[2];};
struct reply {mach_msg_header_t h;NDR_record_t ndr;kern_return_t result;};
#pragma pack(pop)
_Static_assert(sizeof(struct request)==80,"generated MIG2408 request size");
int main(void) {
 setbuf(stdout,NULL);alarm(30);kern_return_t kr;mach_port_t endpoint=MACH_PORT_NULL;
 exception_mask_t masks[EXC_TYPES_COUNT];mach_port_t ports[EXC_TYPES_COUNT];exception_behavior_t behaviors[EXC_TYPES_COUNT];thread_state_flavor_t flavors[EXC_TYPES_COUNT];mach_msg_type_number_t count=EXC_TYPES_COUNT;
 kr=task_get_exception_ports(mach_task_self(),EXC_MASK_BAD_ACCESS,masks,&count,ports,behaviors,flavors);check("save_self_handlers",kr==0,kr);if(kr)return 1;
 kr=mach_port_allocate(mach_task_self(),MACH_PORT_RIGHT_RECEIVE,&endpoint);
 if(!kr)kr=mach_port_insert_right(mach_task_self(),endpoint,endpoint,MACH_MSG_TYPE_MAKE_SEND);
 check("allocate_real_endpoint",kr==0,kr);if(kr)return 1;
 kr=task_set_exception_ports(mach_task_self(),EXC_MASK_BAD_ACCESS,endpoint,PROTECTED,x86_EXCEPTION_STATE64);check("reject_32bit_codes",kr==KERN_INVALID_ARGUMENT,kr);
 kr=task_set_exception_ports(mach_task_self(),EXC_MASK_BAD_ACCESS,endpoint,MACH_EXCEPTION_CODES|9,x86_EXCEPTION_STATE64);check("reject_unknown_behavior",kr==KERN_INVALID_ARGUMENT,kr);
 kr=task_set_exception_ports(mach_task_self(),EXC_MASK_BAD_ACCESS,endpoint,WIRE_BEHAVIOR,0x7fffffff);check("reject_invalid_flavor",kr==KERN_INVALID_ARGUMENT,kr);
 kr=task_set_exception_ports(mach_task_self(),EXC_MASK_BAD_ACCESS,endpoint,WIRE_BEHAVIOR,x86_EXCEPTION_STATE64);check("install_task_protected",kr==0,kr);if(kr)goto restore;
 thread_t self=mach_thread_self();
 kr=thread_set_exception_ports(self,EXC_MASK_BAD_ACCESS,endpoint,PROTECTED,x86_EXCEPTION_STATE64);check("thread_reject_32bit_codes",kr==KERN_INVALID_ARGUMENT,kr);
 kr=thread_set_exception_ports(self,EXC_MASK_BAD_ACCESS,endpoint,WIRE_BEHAVIOR,x86_EXCEPTION_STATE64);check("install_thread_protected",kr==0,kr);
 kr=thread_set_exception_ports(self,EXC_MASK_BAD_ACCESS,MACH_PORT_NULL,EXCEPTION_DEFAULT,x86_EXCEPTION_STATE64);check("clear_own_thread_override",kr==0,kr);mach_port_deallocate(mach_task_self(),self);
 {
  exception_mask_t oldm[EXC_TYPES_COUNT];mach_port_t oldp[EXC_TYPES_COUNT];exception_behavior_t oldb[EXC_TYPES_COUNT];thread_state_flavor_t oldf[EXC_TYPES_COUNT];mach_msg_type_number_t n=EXC_TYPES_COUNT;
  kr=task_swap_exception_ports(mach_task_self(),EXC_MASK_BAD_ACCESS,endpoint,WIRE_BEHAVIOR,x86_EXCEPTION_STATE64,oldm,&n,oldp,oldb,oldf);check("swap_task_protected",kr==0,kr);
  if(!kr)for(unsigned i=0;i<n;i++)if(MACH_PORT_VALID(oldp[i]))mach_port_deallocate(mach_task_self(),oldp[i]);
 }
 int fds[2],go[2];if(pipe(fds) || pipe(go)){check("pipe",0,1);goto restore;}
 pid_t child=fork();
 if(child==0) {
  close(fds[0]);close(go[1]);alarm(15);
  uint64_t tid=0;pthread_threadid_np(NULL,&tid);if(write(fds[1],&tid,sizeof tid)!=(ssize_t)sizeof tid)_exit(92);close(fds[1]);
  char release=0;if(read(go[0],&release,1)!=1)_exit(91);close(go[0]);
  *(volatile uint64_t *)(uintptr_t)0x42=0x1234;
  _exit(93);
 }
 close(fds[1]);close(go[0]);check("fork_child",child>0,0);if(child<0){close(fds[0]);goto restore;}
 uint64_t tid=0;ssize_t nread=read(fds[0],&tid,sizeof tid);close(fds[0]);check("real_child_thread_id",nread==(ssize_t)sizeof tid && tid!=0,0);
 /* Mach names are local to a task and are not inherited by fork. */
 task_t child_task=MACH_PORT_NULL;
 kr=task_for_pid(mach_task_self(),child,&child_task);check("child_control_for_handler_install",kr==0,kr);
 if(!kr)kr=task_set_exception_ports(child_task,EXC_MASK_BAD_ACCESS,endpoint,WIRE_BEHAVIOR,x86_EXCEPTION_STATE64);
 check("parent_installs_real_child_endpoint",kr==0,kr);
 if(MACH_PORT_VALID(child_task))mach_port_deallocate(mach_task_self(),child_task);
 char release=1;if(!kr)(void)write(go[1],&release,1);close(go[1]);
 union {struct request m;unsigned char bytes[1024];} msg={0};
 kr=mach_msg(&msg.m.h,MACH_RCV_MSG|MACH_RCV_TIMEOUT,0,sizeof msg,endpoint,6000,MACH_PORT_NULL);check("receive_real_exception",kr==0,kr);
 mach_port_t token=MACH_PORT_NULL;
 if(!kr) {
  printf("PROTECTED_WIRE id=%d size=%u descriptors=%u exception=%d count=%u thread_id=%llu code=%lld,%lld\n",msg.m.h.msgh_id,msg.m.h.msgh_size,msg.m.body.msgh_descriptor_count,msg.m.exception,msg.m.count,(unsigned long long)msg.m.thread_id,(long long)msg.m.code[0],(long long)msg.m.code[1]);
  int wire=msg.m.h.msgh_id==2408 && msg.m.body.msgh_descriptor_count==1 && (msg.m.h.msgh_bits&MACH_MSGH_BITS_COMPLEX) && msg.m.h.msgh_size==sizeof(struct request);
  check("rpc2408_one_token_descriptor",wire,0);
  check("thread_identity_and_64bit_fault",wire && msg.m.thread_id==tid && msg.m.exception==EXC_BAD_ACCESS && msg.m.count==2 && msg.m.code[1]==0x42,0);
  if(wire) {
   token=msg.m.token.name;redeem_fn redeem=(redeem_fn)dlsym(RTLD_DEFAULT,"task_identity_token_get_task_port");
   check("native_token_api",redeem!=NULL,0);
   if(redeem) {
    mach_port_t name=MACH_PORT_NULL;kr=redeem(token,3,&name);check("received_token_redeems_name",kr==0 && MACH_PORT_VALID(name),kr);
    if(!kr && MACH_PORT_VALID(name)) {
     int pid=-1;kr=pid_for_task(name,&pid);check("token_identifies_actual_child",kr==0 && pid==child,kr);
     uint64_t value=0;mach_vm_size_t got=0;kr=mach_vm_read_overwrite(name,0x42,8,(mach_vm_address_t)&value,&got);check("name_has_no_memory_access",kr==KERN_INVALID_ARGUMENT,kr);mach_port_deallocate(mach_task_self(),name);
    }
   }
  }
  struct reply reply={0};reply.h.msgh_bits=MACH_MSGH_BITS(MACH_MSG_TYPE_MOVE_SEND_ONCE,0);reply.h.msgh_remote_port=msg.m.h.msgh_remote_port;reply.h.msgh_size=sizeof reply;reply.h.msgh_id=msg.m.h.msgh_id+100;reply.ndr=NDR_record;reply.result=KERN_FAILURE;
  kr=mach_msg(&reply.h,MACH_SEND_MSG|MACH_SEND_TIMEOUT,sizeof reply,0,MACH_PORT_NULL,1000,MACH_PORT_NULL);check("reply_allows_normal_signal_fallback",kr==0,kr);
 }
 int status=0;pid_t done=0;
 for(unsigned i=0;i<120;i++){done=waitpid(child,&status,WNOHANG);if(done==child)break;usleep(50000);}
 if(done!=child){kill(child,SIGKILL);waitpid(child,&status,0);}
 check("child_fault_terminated",done==child && WIFSIGNALED(status) && WTERMSIG(status)==SIGSEGV,0);
 if(MACH_PORT_VALID(token)) {
  redeem_fn redeem=(redeem_fn)dlsym(RTLD_DEFAULT,"task_identity_token_get_task_port");mach_port_t stale=MACH_PORT_NULL;
  kr=redeem?redeem(token,3,&stale):KERN_FAILURE;check("exited_live_identity_not_reused",kr==KERN_NOT_FOUND && !MACH_PORT_VALID(stale),kr);mach_port_deallocate(mach_task_self(),token);
 }
restore:
 for(unsigned i=0;i<count;i++){task_set_exception_ports(mach_task_self(),masks[i],ports[i],behaviors[i],flavors[i]);if(MACH_PORT_VALID(ports[i]))mach_port_deallocate(mach_task_self(),ports[i]);}
 if(MACH_PORT_VALID(endpoint))mach_port_destroy(mach_task_self(),endpoint);
 printf("PROTECTED_NATIVE checks=%d failures=%d result=%s\n",checks,failures,failures?"FAIL":"PASS");return failures?1:0;
}
