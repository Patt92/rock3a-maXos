#include <dispatch/dispatch.h>
#include <mach/mach_time.h>
#include <sys/time.h>
#include <sys/wait.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <unistd.h>
#include <errno.h>
struct context { dispatch_semaphore_t done,cancel; uint64_t fired; };
static void fire(void *p) { struct context *c=p;c->fired=mach_absolute_time();dispatch_semaphore_signal(c->done); }
static void cancelled(void *p) { dispatch_semaphore_signal(((struct context*)p)->cancel); }
static void expired(int sig) { (void)sig;_exit(124); }
static int test(int loop,int mode) {
 signal(SIGALRM,expired);alarm(8);
 struct context c={dispatch_semaphore_create(0),dispatch_semaphore_create(0),0};
 dispatch_queue_t q=loop?(dispatch_queue_t)dispatch_workloop_create("ravyn.timer.workloop"):dispatch_queue_create("ravyn.timer.serial",DISPATCH_QUEUE_SERIAL);
 mach_timebase_info_data_t tb={0};kern_return_t kr=mach_timebase_info(&tb);
 uint64_t begin=mach_absolute_time(),continuous=mach_continuous_time();
 struct timeval wall;gettimeofday(&wall,0);
 dispatch_time_t deadline=mode==2?dispatch_walltime(0,200*NSEC_PER_MSEC):dispatch_time(DISPATCH_TIME_NOW,200*NSEC_PER_MSEC);
 printf("TIMER_BEGIN loop=%d mode=%d begin=%llu continuous=%llu wall=%lld.%06d timebase_kr=%d numer=%u denom=%u deadline=0x%llx\n",loop,mode,(unsigned long long)begin,(unsigned long long)continuous,(long long)wall.tv_sec,wall.tv_usec,kr,tb.numer,tb.denom,(unsigned long long)deadline);
 dispatch_source_t source=0;
 if(mode==0)dispatch_after_f(deadline,q,&c,fire);
 else {
  source=dispatch_source_create(DISPATCH_SOURCE_TYPE_TIMER,0,DISPATCH_TIMER_STRICT,q);
  if(!source)return 2;
  dispatch_set_context(source,&c);dispatch_source_set_event_handler_f(source,fire);dispatch_source_set_cancel_handler_f(source,cancelled);
  dispatch_source_set_timer(source,deadline,DISPATCH_TIME_FOREVER,0);dispatch_activate(source);
 }
 int got=0,ticks=0;
 for(;ticks<30;ticks++){if(dispatch_semaphore_wait(c.done,DISPATCH_TIME_NOW)==0){got=1;break;}usleep(100000);}
 uint64_t end=mach_absolute_time(),duration=end-begin;
 printf("TIMER_EVENT loop=%d mode=%d got=%d ticks=%d fired=%llu end=%llu elapsed_ns=%llu\n",loop,mode,got,ticks,(unsigned long long)c.fired,(unsigned long long)end,(unsigned long long)(tb.denom?duration*tb.numer/tb.denom:0));
 if(source){dispatch_source_cancel(source);int done=0;for(int i=0;i<20;i++){if(dispatch_semaphore_wait(c.cancel,DISPATCH_TIME_NOW)==0){done=1;break;}usleep(100000);}printf("TIMER_CANCEL loop=%d mode=%d done=%d\n",loop,mode,done);if(!done)return 3;dispatch_release(source);}
 if(got){dispatch_release(q);dispatch_release(c.done);dispatch_release(c.cancel);}
 return got&&c.fired>=begin&&ticks>0?0:1;
}
int main(void) {
 setvbuf(stdout,0,_IONBF,0);int cases=0,failures=0;
 for(int mode=0;mode<3;mode++)for(int loop=0;loop<2;loop++){
  pid_t p=fork();if(p<0)return 2;if(!p)_exit(test(loop,mode));int status=0,done=0;
  for(int i=0;i<90;i++){pid_t v=waitpid(p,&status,WNOHANG);if(v==p){done=1;break;}if(v<0&&errno!=EINTR)break;usleep(100000);}
  if(!done){kill(p,SIGKILL);waitpid(p,&status,0);}int pass=done&&WIFEXITED(status)&&WEXITSTATUS(status)==0;
  cases++;failures+=!pass;printf("TIMER_TEST loop=%d mode=%d pass=%d status=%d parent_timeout=%d\n",loop,mode,pass,status,!done);
 }
 printf("TIMER_RESULT cases=%d failures=%d\n",cases,failures);return failures?1:0;
}
