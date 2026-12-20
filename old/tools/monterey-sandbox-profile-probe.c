#include <dlfcn.h>
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/wait.h>
#include <unistd.h>
/* ABI recovered from the exact Monterey compile/apply/free routines. */
struct profile { char *builtin; unsigned char *data; size_t length; };
typedef struct profile *(*compile_fn)(const char *, void *, char **);
typedef int (*apply_fn)(struct profile *);
typedef void (*free_fn)(struct profile *);
int main(void) {
 setvbuf(stdout,NULL,_IONBF,0);
 void *lib=dlopen("/usr/lib/libsandbox.1.dylib",RTLD_NOW|RTLD_LOCAL);
 if(!lib) { printf("SANDBOX_DLOPEN_FAILED %s\n",dlerror()); return 2; }
 compile_fn compile=(compile_fn)dlsym(lib,"sandbox_compile_string");
 apply_fn apply=(apply_fn)dlsym(lib,"sandbox_apply");
 free_fn release=(free_fn)dlsym(lib,"sandbox_free_profile");
 if(!compile||!apply||!release) return 3;
 char *error=NULL;
 struct profile *p=compile("(version 1)(allow default)",NULL,&error);
 if(!p) { printf("SANDBOX_COMPILE_FAILED %s\n",error?error:"no reason"); free(error); return 4; }
 printf("SANDBOX_PROFILE builtin=%d bytes=%zu header=",p->builtin!=NULL,p->length);
 if(!p->builtin&&p->data) {
  for(size_t i=0;i<p->length&&i<32;++i) printf("%02x",p->data[i]);
  if(p->length>4) printf(" opcount_byte=%u catalina_expected=146",p->data[4]);
 }
 putchar('\n');
 pid_t child=fork(); if(child<0) return 5;
 if(child==0) {
  errno=0; int rc=apply(p),err=errno;
  printf("SANDBOX_PROFILE_APPLY rc=%d errno=%d\n",rc,err);
  _exit(rc==0?0:71);
 }
 int status=0; if(waitpid(child,&status,0)!=child) return 6;
 printf("SANDBOX_CHILD_STATUS raw=%d exited=%d code=%d\n",status,WIFEXITED(status),WIFEXITED(status)?WEXITSTATUS(status):-1);
 release(p); dlclose(lib); puts("SANDBOX_DIAGNOSTIC_COMPLETE"); return 0;
}
