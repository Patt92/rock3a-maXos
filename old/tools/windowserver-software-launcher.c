/* Compatibility entry for the pinned Monterey SkyLight/CoreDisplay build.
 * Reproduce the observed WindowServer main's credential/sandbox setup, select
 * the genuine CoreDisplay safe-display path, then run the unchanged SLXServer.
 * This is an explicit replacement launcher, not an unmodified Apple main.
 */
#include <dlfcn.h>
#include <errno.h>
#include <pwd.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/sysctl.h>
#include <unistd.h>

static void fail(const char *stage) {
    fprintf(stderr,"RAVYN-WS-LAUNCHER ERROR stage=%s errno=%d\n",stage,errno);
    exit(1);
}
static void *required(void *handle,const char *name) {
    void *symbol=dlsym(handle,name);
    if(!symbol) {fprintf(stderr,"RAVYN-WS-LAUNCHER missing=%s error=%s\n",name,dlerror());exit(1);}
    return symbol;
}
int main(int argc,char **argv) {
    setbuf(stderr,NULL);
    unsetenv("DYLD_INSERT_LIBRARIES");
    void *sky=dlopen("/System/Library/PrivateFrameworks/SkyLight.framework/SkyLight",RTLD_NOW|RTLD_GLOBAL);
    if(!sky){fprintf(stderr,"SkyLight load failed: %s\n",dlerror());return 1;}
    void *cd=dlopen("/System/Library/Frameworks/CoreDisplay.framework/CoreDisplay",RTLD_NOW|RTLD_GLOBAL);
    if(!cd){fprintf(stderr,"CoreDisplay load failed: %s\n",dlerror());return 1;}
    void *sb=dlopen("/usr/lib/libsandbox.1.dylib",RTLD_NOW|RTLD_LOCAL);
    if(!sb){fprintf(stderr,"Sandbox load failed: %s\n",dlerror());return 1;}
    typedef void (*server_fn)(int,char **);
    typedef void (*mode_fn)(unsigned char);
    typedef bool (*suffix_fn)(const char *);
    typedef int (*sandbox_fn)(const char *,uint64_t,const char *const *,char **);
    server_fn server=(server_fn)required(sky,"SLXServer");
    mode_fn mode=(mode_fn)required(cd,"CGXSetServerRunningInSafeMode");
    suffix_fn suffix=(suffix_fn)required(RTLD_DEFAULT,"_set_user_dir_suffix");
    sandbox_fn sandbox=(sandbox_fn)required(sb,"sandbox_init_with_parameters");
    if(setegid(88))fail("setegid88");
    if(seteuid(88))fail("seteuid88");
    const char *home=getenv("HOME");
    if(!home){struct passwd *pw=getpwuid(getuid());if(!pw)fail("getpwuid");home=pw->pw_dir;}
    char *resolved_home=realpath(home,NULL);
    if(!resolved_home)fail("home_realpath");
    if(!suffix("WindowServer"))fail("user_directory_suffix");
    char path[1024];
    if(!confstr(0x10001,path,sizeof path))fail("temp_confstr");
    if(mkdir(path,0700) && errno!=EEXIST)fail("temp_mkdir");
    char *temp=realpath(path,NULL);if(!temp)fail("temp_realpath");
    if(!confstr(0x10002,path,sizeof path))fail("cache_confstr");
    char *cache=realpath(path,NULL);if(!cache)fail("cache_realpath");
    const char *parameters[]={"HOME",resolved_home,"TMPDIR",temp,"DARWIN_CACHE_DIR",cache,NULL};
    char *error=NULL;
    if(sandbox("com.apple.WindowServer",1,parameters,&error)) {
        fprintf(stderr,"RAVYN-WS-LAUNCHER sandbox rejected: %s\n",error?error:"unknown");return 1;
    }
    free(resolved_home);free(temp);free(cache);
    mode(1);
    int avx=-1,avx2=-1;size_t n=sizeof avx;
    sysctlbyname("hw.optional.avx1_0",&avx,&n,NULL,0);
    n=sizeof avx2;sysctlbyname("hw.optional.avx2_0",&avx2,&n,NULL,0);
    fprintf(stderr,"RAVYN-WS-LAUNCHER pid=%d euid=%d egid=%d sandbox=1 CoreDisplaySafeMode=1 AVX=%d AVX2=%d\n",getpid(),geteuid(),getegid(),avx,avx2);
    server(argc,argv);
    fail("SLXServer_returned");
    return 1;
}
