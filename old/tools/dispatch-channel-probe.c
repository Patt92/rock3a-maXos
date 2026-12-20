/* Private SPI declarations from Apple's libdispatch-1325.120.2 mach_private.h.
 * Exact source URL/hash recorded in logs/libdispatch-mach-spi-provenance.json.
 * This lab probe tests the real channel API, not a dispatch_source substitute. */
#include <dispatch/dispatch.h>
#include <mach/mach.h>
#include <errno.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/wait.h>
#include <unistd.h>
typedef struct dispatch_mach_s *dispatch_mach_t;
typedef struct dispatch_mach_msg_s *dispatch_mach_msg_t;
typedef void (*channel_handler_t)(void *,unsigned long,dispatch_mach_msg_t,mach_error_t);
extern dispatch_mach_t dispatch_mach_create_f(const char *,dispatch_queue_t,void *,channel_handler_t);
extern void dispatch_mach_connect(dispatch_mach_t,mach_port_t,mach_port_t,dispatch_mach_msg_t);
extern void dispatch_mach_cancel(dispatch_mach_t);
extern mach_msg_header_t *dispatch_mach_msg_get_msg(dispatch_mach_msg_t,size_t *);
enum {CONNECTED=1,RECEIVED=2,DISCONNECTED=7,CANCELLED=8};
#define MARKER UINT64_C(0x132021cafe19abcd)
struct wire {mach_msg_header_t h;uint64_t marker;};
struct context {
 dispatch_semaphore_t connected,received,cancelled;
 mach_port_t port;uint64_t guard,marker;int got,destruct_error;
};
static void handler(void *arg,unsigned long reason,dispatch_mach_msg_t msg,mach_error_t error) {
 struct context *c=arg;
 printf("CHANNEL_HANDLER reason=%lu error=%d\n",reason,error);
 if(reason==CONNECTED) dispatch_semaphore_signal(c->connected);
 if(reason==RECEIVED) {
  size_t n=0;mach_msg_header_t *h=dispatch_mach_msg_get_msg(msg,&n);
  if(h&&n>=sizeof(struct wire)&&h->msgh_size>=sizeof(struct wire)) {
   struct wire *m=(struct wire*)h;c->marker=m->marker;c->got=1;
   printf("CHANNEL_RECEIVED size=%u buffer_size=%zu id=%d marker=0x%llx\n",h->msgh_size,n,h->msgh_id,(unsigned long long)c->marker);
  }
  if(h) mach_msg_destroy(h);
  dispatch_semaphore_signal(c->received);
 }
 if(reason==DISCONNECTED && msg) {
  size_t n=0;mach_msg_header_t *h=dispatch_mach_msg_get_msg(msg,&n);
  if(h&&MACH_PORT_VALID(h->msgh_local_port)) {
   kern_return_t kr=mach_port_destruct(mach_task_self(),h->msgh_local_port,0,c->guard);
   c->destruct_error=kr;printf("CHANNEL_RECEIVE_DESTRUCT kr=%d\n",kr);h->msgh_local_port=MACH_PORT_NULL;
  }
  if(h) mach_msg_destroy(h);
 }
 if(reason==CANCELLED) dispatch_semaphore_signal(c->cancelled);
}
static void deadline(int s){(void)s;_exit(124);}
static int run_case(int workloop,int guarded) {
 signal(SIGALRM,deadline);alarm(12);
 struct context c;memset(&c,0,sizeof(c));c.guard=guarded?UINT64_C(0x132021cafe):0;
 c.connected=dispatch_semaphore_create(0);c.received=dispatch_semaphore_create(0);c.cancelled=dispatch_semaphore_create(0);
 mach_port_options_t opts;memset(&opts,0,sizeof(opts));opts.flags=MPO_INSERT_SEND_RIGHT;
 if(guarded) opts.flags|=MPO_CONTEXT_AS_GUARD|MPO_STRICT|MPO_TEMPOWNER|MPO_IMPORTANCE_RECEIVER;
 kern_return_t kr=mach_port_construct(mach_task_self(),&opts,c.guard,&c.port);
 printf("CHANNEL_PORT workloop=%d guarded=%d flags=0x%x kr=%d\n",workloop,guarded,opts.flags,kr);
 if(kr!=KERN_SUCCESS) return 2;
 dispatch_queue_t q=workloop?(dispatch_queue_t)dispatch_workloop_create("ravyn.channel.workloop"):dispatch_queue_create("ravyn.channel.serial",DISPATCH_QUEUE_SERIAL);
 dispatch_mach_t ch=dispatch_mach_create_f("ravyn.channel",q,&c,handler);if(!ch)return 3;
 dispatch_mach_connect(ch,c.port,MACH_PORT_NULL,NULL);
 struct wire m;memset(&m,0,sizeof(m));m.h.msgh_bits=MACH_MSGH_BITS(MACH_MSG_TYPE_COPY_SEND,0);m.h.msgh_size=sizeof(m);m.h.msgh_remote_port=c.port;m.h.msgh_id=1320;m.marker=MARKER;
 kr=mach_msg(&m.h,MACH_SEND_MSG|MACH_SEND_TIMEOUT,sizeof(m),0,MACH_PORT_NULL,1000,MACH_PORT_NULL);
 /* Connection handler activation may be deferred until channel traffic. */
 long connected=dispatch_semaphore_wait(c.connected,dispatch_time(DISPATCH_TIME_NOW,2*NSEC_PER_SEC));
 long received=dispatch_semaphore_wait(c.received,dispatch_time(DISPATCH_TIME_NOW,3*NSEC_PER_SEC));
 printf("CHANNEL_DELIVERY workloop=%d guarded=%d connected_wait=%ld send_kr=%d receive_wait=%ld got=%d marker=0x%llx\n",workloop,guarded,connected,kr,received,c.got,(unsigned long long)c.marker);
 int pass=connected==0&&kr==KERN_SUCCESS&&received==0&&c.got&&c.marker==MARKER;
 dispatch_mach_cancel(ch);
 long cancelled=dispatch_semaphore_wait(c.cancelled,dispatch_time(DISPATCH_TIME_NOW,2*NSEC_PER_SEC));
 printf("CHANNEL_CANCEL workloop=%d guarded=%d wait=%ld destruct_error=%d\n",workloop,guarded,cancelled,c.destruct_error);
 if(cancelled==0) {
  dispatch_release((dispatch_queue_t)ch);dispatch_release(q);
  mach_port_deallocate(mach_task_self(),c.port);
  dispatch_release(c.connected);dispatch_release(c.received);dispatch_release(c.cancelled);
 }
 return pass&&cancelled==0&&c.destruct_error==0?0:1;
}
int main(void) {
 setvbuf(stdout,NULL,_IONBF,0);int cases=0,failures=0;
 for(int workloop=0;workloop<2;workloop++) for(int guarded=0;guarded<2;guarded++) {
  pid_t p=fork();if(p<0)return 2;if(p==0)_exit(run_case(workloop,guarded));
  int status=0,done=0;
  for(int i=0;i<130;i++) {pid_t w=waitpid(p,&status,WNOHANG);if(w==p){done=1;break;}if(w<0&&errno!=EINTR)break;usleep(100000);}
  if(!done){kill(p,SIGKILL);waitpid(p,&status,0);}
  int pass=done&&WIFEXITED(status)&&WEXITSTATUS(status)==0;++cases;failures+=!pass;
  printf("CHANNEL_TEST workloop=%d guarded=%d pass=%d status=%d parent_timeout=%d\n",workloop,guarded,pass,status,!done);
 }
 printf("CHANNEL_RESULT cases=%d failures=%d\n",cases,failures);return failures?1:0;
}
