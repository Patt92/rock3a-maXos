#include <dlfcn.h>
#include <errno.h>
#include <signal.h>
#include <stdio.h>
#include <string.h>
#include <sys/wait.h>
#include <unistd.h>
typedef int (*init_fn)(const char *,unsigned long long,char **);
typedef void (*free_fn)(char *);
static void deadline(int s) {(void)s;_exit(124);}
int main(void) {
 setvbuf(stdout,0,_IONBF,0);
 void *lib=dlopen("/usr/lib/libsandbox.1.dylib",RTLD_NOW|RTLD_LOCAL);
 if(!lib){printf("NOTIFYD_SANDBOX_DLOPEN error=%s\n",dlerror());return 2;}
 init_fn init=(init_fn)dlsym(lib,"sandbox_init");free_fn release=(free_fn)dlsym(lib,"sandbox_free_error");
 if(!init||!release)return 3;
 pid_t p=fork();if(p<0)return 4;
 if(!p){signal(SIGALRM,deadline);alarm(5);char *message=0;errno=0;
  int rc=init("com.apple.notifyd",1,&message),error=errno;
  printf("NOTIFYD_SANDBOX_INIT profile=com.apple.notifyd flags=1 rc=%d errno=%d error=%s message=%s\n",rc,error,strerror(error),message?message:"(none)");
  if(message)release(message);_exit(rc==0?0:71);
 }
 int status=0,done=0;
 for(int i=0;i<60;i++){pid_t got=waitpid(p,&status,WNOHANG);if(got==p){done=1;break;}if(got<0&&errno!=EINTR)break;usleep(100000);}
 if(!done){kill(p,SIGKILL);waitpid(p,&status,0);}
 printf("NOTIFYD_SANDBOX_CHILD status=%d timeout=%d diagnostic_only=1\n",status,!done);
 dlclose(lib);return done?0:5;
}
