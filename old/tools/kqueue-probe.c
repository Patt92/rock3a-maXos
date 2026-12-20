#include <sys/event.h>
#include <sys/proc_info.h>
#include <errno.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

/* Private native ABI copied from this kernel's bsd/sys/event.h and
 * bsd/sys/proc_info.h; released SDK strips these definitions. */
struct lab_kevent_qos_s {uint64_t ident;int16_t filter;uint16_t flags;int32_t qos;uint64_t udata;uint32_t fflags,xflags;int64_t data;uint64_t ext[4];};
struct lab_kevent_extinfo {struct lab_kevent_qos_s kqext_kev;uint64_t kqext_sdata;int kqext_status,kqext_sfflags;uint64_t kqext_reserved[2];};
_Static_assert(sizeof(struct lab_kevent_qos_s)==72,"x86_64 native kevent ABI");
_Static_assert(sizeof(struct lab_kevent_extinfo)==104,"x86_64 native extended-note ABI");
#define PROC_PIDDYNKQUEUE_EXTINFO 1
#define PROC_PIDFDKQUEUE_EXTINFO 9
#define PROC_PIDLISTDYNKQUEUES 27
#define PROC_PIDDYNKQUEUE_INFO 0
#define PROC_INFO_CALL_PIDINFO 2
#define PROC_INFO_CALL_PIDFDINFO 3
#define PROC_INFO_CALL_PIDDYNKQUEUEINFO 13
static long query(int call,int pid,unsigned flavor,uint64_t arg,void *buffer,int bytes) {
 errno=0;return syscall(336,call,pid,flavor,arg,buffer,bytes);
}
static void deadline(int s){(void)s;_exit(124);}
static void notes(int pid,int call,int fd,uint64_t id) {
 struct lab_kevent_extinfo info[256];memset(info,0,sizeof(info));
 long n=query(call,pid,call==13?PROC_PIDDYNKQUEUE_EXTINFO:PROC_PIDFDKQUEUE_EXTINFO,call==13?id:(uint64_t)(int64_t)fd,info,sizeof(info));
 int e=errno;printf("KQ_NOTES call=%d pid=%d fd=%d id=0x%llx result_count=%ld errno=%d max=256\n",call,pid,fd,(unsigned long long)id,n,e);
 if(n<0)return;unsigned count=n<256?(unsigned)n:256;
 for(unsigned i=0;i<count;i++) {
  struct lab_kevent_extinfo *x=&info[i];struct lab_kevent_qos_s *k=&x->kqext_kev;
  printf("KQ_NOTE call=%d fd=%d id=0x%llx index=%u ident=0x%llx filter=%d flags=0x%x fflags=0x%x status=0x%x saved_fflags=0x%x data=0x%llx saved_data=0x%llx udata=0x%llx qos=0x%x ext=0x%llx,0x%llx,0x%llx,0x%llx\n",
   call,fd,(unsigned long long)id,i,(unsigned long long)k->ident,k->filter,k->flags,k->fflags,x->kqext_status,x->kqext_sfflags,(unsigned long long)k->data,(unsigned long long)x->kqext_sdata,(unsigned long long)k->udata,k->qos,
   (unsigned long long)k->ext[0],(unsigned long long)k->ext[1],(unsigned long long)k->ext[2],(unsigned long long)k->ext[3]);
 }
}
int main(int argc,char **argv) {
 int pid=argc>1?atoi(argv[1]):1;if(pid<=0)return 2;
 setvbuf(stdout,NULL,_IONBF,0);signal(SIGALRM,deadline);alarm(10);
 printf("KQ_BEGIN pid=%d live_snapshot=1 target_changes=none sizeof_extinfo=%zu sizeof_dyninfo=%zu\n",pid,sizeof(struct lab_kevent_extinfo),sizeof(struct kqueue_dyninfo));
 struct proc_fdinfo fds[128];memset(fds,0,sizeof(fds));
 long n=query(PROC_INFO_CALL_PIDINFO,pid,PROC_PIDLISTFDS,0,fds,sizeof(fds));int e=errno;
 printf("KQ_FDS bytes=%ld errno=%d max=128\n",n,e);
 if(n>=0) {
  unsigned count=(unsigned)n/sizeof(*fds);if(count>128)count=128;
  for(unsigned i=0;i<count;i++) if(fds[i].proc_fdtype==PROX_FDTYPE_KQUEUE)notes(pid,PROC_INFO_CALL_PIDFDINFO,fds[i].proc_fd,0);
 }
 notes(pid,PROC_INFO_CALL_PIDFDINFO,-1,0);
 uint64_t ids[16];memset(ids,0,sizeof(ids));
 n=query(PROC_INFO_CALL_PIDINFO,pid,PROC_PIDLISTDYNKQUEUES,0,ids,sizeof(ids));e=errno;
 printf("KQ_DYNAMIC_IDS count=%ld errno=%d max=16\n",n,e);
 if(n>=0) {
  unsigned count=n<16?(unsigned)n:16;
  for(unsigned i=0;i<count;i++) {
   struct kqueue_dyninfo info;memset(&info,0,sizeof(info));
   long got=query(PROC_INFO_CALL_PIDDYNKQUEUEINFO,pid,PROC_PIDDYNKQUEUE_INFO,ids[i],&info,sizeof(info));int err=errno;
   printf("KQ_DYNAMIC id=0x%llx bytes=%ld errno=%d state=0x%x servicer=%llu owner=%llu sync_waiters=%u request_state=0x%x async_qos=%u event_qos=%u pri=%u policy=%u\n",
    (unsigned long long)ids[i],got,err,info.kqdi_info.kq_state,(unsigned long long)info.kqdi_servicer,(unsigned long long)info.kqdi_owner,info.kqdi_sync_waiters,info.kqdi_request_state,info.kqdi_async_qos,info.kqdi_events_qos,info.kqdi_pri,info.kqdi_pol);
   notes(pid,PROC_INFO_CALL_PIDDYNKQUEUEINFO,-2,ids[i]);
  }
 }
 puts("KQ_END");return 0;
}
