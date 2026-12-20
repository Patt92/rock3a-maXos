#include <dispatch/dispatch.h>
#include <errno.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/wait.h>
#include <unistd.h>
#include <mach/mach.h>
#define MARKER UINT64_C(0x21aabbcc13572468)
struct message { mach_msg_header_t h; uint64_t marker; unsigned char trailer[512]; };
struct context {
 dispatch_semaphore_t done,cancelled;
 mach_port_t port;
 int pipefd[2],mode,received,suspended;
 dispatch_source_t source;
 kern_return_t receive_kr;
 uint64_t marker;
};
static void event(void *arg) {
 struct context *c=arg;
 if(c->mode==3) { dispatch_suspend(c->source);c->suspended=1;c->received=1;dispatch_semaphore_signal(c->done);return; }
 if(c->mode==0) { c->received=1;c->marker=MARKER; }
 else if(c->mode==1) {
  struct message m;memset(&m,0,sizeof(m));
  c->receive_kr=mach_msg(&m.h,MACH_RCV_MSG|MACH_RCV_TIMEOUT,0,sizeof(m),c->port,0,MACH_PORT_NULL);
  c->received=c->receive_kr==KERN_SUCCESS;c->marker=m.marker;
 } else {
  ssize_t got=read(c->pipefd[0],&c->marker,sizeof(c->marker));
  c->received=got==(ssize_t)sizeof(c->marker);c->receive_kr=got<0?errno:0;
 }
 dispatch_semaphore_signal(c->done);
}
static void cancel(void *arg) {
 struct context *c=arg;
 if(c->mode==1 || c->mode==3) mach_port_destroy(mach_task_self(),c->port);
 if(c->mode==2) {close(c->pipefd[0]);close(c->pipefd[1]);}
 dispatch_semaphore_signal(c->cancelled);
}
static void deadline(int s) {(void)s;_exit(124);}
static int child_test(int workloop,int mode) {
 signal(SIGALRM,deadline);alarm(10);
 struct context c;memset(&c,0,sizeof(c));c.mode=mode;
 c.done=dispatch_semaphore_create(0);c.cancelled=dispatch_semaphore_create(0);
 dispatch_queue_t q=workloop?(dispatch_queue_t)dispatch_workloop_create("ravyn.lab.workloop"):dispatch_queue_create("ravyn.lab.serial",DISPATCH_QUEUE_SERIAL);
 if(!q||!c.done||!c.cancelled) return 2;
 if(mode==0) {
  dispatch_async_f(q,&c,event);
  long wait=dispatch_semaphore_wait(c.done,dispatch_time(DISPATCH_TIME_NOW,3*NSEC_PER_SEC));
  printf("DISPATCH_EVENT workloop=%d mode=async wait=%ld received=%d marker=0x%llx\n",workloop,wait,c.received,(unsigned long long)c.marker);
  int pass=wait==0&&c.received&&c.marker==MARKER;
  if(pass) {dispatch_release(q);dispatch_release(c.done);dispatch_release(c.cancelled);}
  return pass?0:1;
 }
 if(mode==1 || mode==3) {
  kern_return_t kr=mach_port_allocate(mach_task_self(),MACH_PORT_RIGHT_RECEIVE,&c.port);
  if(kr!=KERN_SUCCESS) return 3;
  kr=mach_port_insert_right(mach_task_self(),c.port,c.port,MACH_MSG_TYPE_MAKE_SEND);
  if(kr!=KERN_SUCCESS) return 4;
 } else if(pipe(c.pipefd)) return 5;
 dispatch_source_t source=dispatch_source_create((mode==1||mode==3)?DISPATCH_SOURCE_TYPE_MACH_RECV:DISPATCH_SOURCE_TYPE_READ,(mode==1||mode==3)?c.port:(uintptr_t)c.pipefd[0],mode==3?0x8000:0,q);
 if(!source) return 6;
 c.source=source;
 dispatch_set_context(source,&c);dispatch_source_set_event_handler_f(source,event);dispatch_source_set_cancel_handler_f(source,cancel);dispatch_resume(source);
 if(mode==1 || mode==3) {
  struct message m;memset(&m,0,sizeof(m));m.h.msgh_bits=MACH_MSGH_BITS(MACH_MSG_TYPE_COPY_SEND,0);
  m.h.msgh_size=sizeof(m.h)+sizeof(m.marker);m.h.msgh_remote_port=c.port;m.h.msgh_id=1320;m.marker=MARKER;
  kern_return_t kr=mach_msg(&m.h,MACH_SEND_MSG|MACH_SEND_TIMEOUT,m.h.msgh_size,0,MACH_PORT_NULL,1000,MACH_PORT_NULL);
  printf("DISPATCH_SEND workloop=%d mode=mach kr=%d\n",workloop,kr);
  if(kr!=KERN_SUCCESS) return 7;
 } else {uint64_t marker=MARKER;if(write(c.pipefd[1],&marker,sizeof(marker))!=(ssize_t)sizeof(marker)) return 8;}
 long wait=dispatch_semaphore_wait(c.done,dispatch_time(DISPATCH_TIME_NOW,3*NSEC_PER_SEC));
 if(mode==3 && wait==0) {
  struct message retained;memset(&retained,0,sizeof(retained));
  c.receive_kr=mach_msg(&retained.h,MACH_RCV_MSG|MACH_RCV_TIMEOUT,0,sizeof(retained),c.port,0,MACH_PORT_NULL);
  c.marker=retained.marker;
  printf("DISPATCH_PEEK_DRAIN workloop=%d kr=%d marker=0x%llx\n",workloop,c.receive_kr,(unsigned long long)c.marker);
  c.received=c.receive_kr==KERN_SUCCESS;
 }
 printf("DISPATCH_EVENT workloop=%d mode=%s wait=%ld received=%d kr=%d marker=0x%llx\n",workloop,mode==3?"mach_peek":mode==1?"mach":"pipe",wait,c.received,c.receive_kr,(unsigned long long)c.marker);
 int pass=wait==0&&c.received&&c.marker==MARKER;
 if(c.suspended) dispatch_resume(source);
 dispatch_source_cancel(source);
 long cancelled=dispatch_semaphore_wait(c.cancelled,dispatch_time(DISPATCH_TIME_NOW,3*NSEC_PER_SEC));
 printf("DISPATCH_CANCEL workloop=%d mode=%d wait=%ld\n",workloop,mode,cancelled);
 if(cancelled==0) {dispatch_release(source);dispatch_release(q);dispatch_release(c.done);dispatch_release(c.cancelled);}
 return pass&&cancelled==0?0:1;
}
int main(void) {
 setvbuf(stdout,NULL,_IONBF,0);
 int cases=0,failures=0;
 for(int mode=0;mode<4;mode++) for(int workloop=0;workloop<2;workloop++) {
  pid_t child=fork();if(child<0) return 2;
  if(child==0) _exit(child_test(workloop,mode));
  int status=0,done=0;
  for(int i=0;i<110;i++) {pid_t got=waitpid(child,&status,WNOHANG);if(got==child){done=1;break;}if(got<0&&errno!=EINTR)break;usleep(100000);}
  if(!done){kill(child,SIGKILL);waitpid(child,&status,0);}
  int pass=done&&WIFEXITED(status)&&WEXITSTATUS(status)==0;
  ++cases;failures+=!pass;
  printf("DISPATCH_TEST workloop=%d mode=%d pass=%d status=%d parent_timeout=%d\n",workloop,mode,pass,status,!done);
 }
 printf("DISPATCH_RESULT cases=%d failures=%d\n",cases,failures);return failures?1:0;
}
