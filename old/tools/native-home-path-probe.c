#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <pwd.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/attr.h>
#include <unistd.h>
typedef int (*sandbox_check_fn)(pid_t,const char *,int,...);
int main(int argc,char **argv) {
    setbuf(stdout,NULL);alarm(15);struct passwd *pw=getpwuid(getuid());
    printf("HOME_PATH uid=%u pw_dir=%s env_home=%s\n",getuid(),pw?pw->pw_dir:"missing",getenv("HOME")?getenv("HOME"):"unset");
    const char *paths[]={"/var/root","/private/var/root","/System/Volumes/Data/private/var/root","/var/root/Library/Keychains","/Library/Keychains"};
    for(unsigned i=0;i<sizeof paths/sizeof paths[0];i++) {
        char out[PATH_MAX]={0};errno=0;char *resolved=realpath(paths[i],out);
        printf("HOME_PATH input=%s realpath=%s errno=%d\n",paths[i],resolved?out:"failed",errno);
        int fd=open(paths[i],O_RDONLY);if(fd>=0){memset(out,0,sizeof out);errno=0;int rc=fcntl(fd,F_GETPATH,out);printf("HOME_PATH F_GETPATH=%s rc=%d errno=%d\n",out,rc,errno);close(fd);}
        struct attrlist attrs={.bitmapcount=ATTR_BIT_MAP_COUNT,.commonattr=ATTR_CMN_FULLPATH};
        struct {uint32_t length;attrreference_t ref;char text[PATH_MAX];} result={0};errno=0;
        int rc=getattrlist(paths[i],&attrs,&result,sizeof result,0);
        if(rc==0 && result.ref.attr_dataoffset>=0 && (size_t)result.ref.attr_dataoffset+result.ref.attr_length<=sizeof result-sizeof(uint32_t))printf("HOME_PATH FULLPATH=%s\n",(char *)&result.ref+result.ref.attr_dataoffset);
        else printf("HOME_PATH FULLPATH rc=%d errno=%d\n",rc,errno);
    }
    if(argc==2) {
        void *lib=dlopen("/usr/lib/libsandbox.1.dylib",RTLD_NOW|RTLD_LOCAL);sandbox_check_fn query=lib?(sandbox_check_fn)dlsym(lib,"sandbox_check"):NULL;
        if(!query){puts("HOME_PATH sandbox query unavailable");return 2;}
        const char *checks[]={"/private/var/root/Library/Keychains/RavynPathQueryOnly","/System/Volumes/Data/private/var/root/Library/Keychains/RavynPathQueryOnly","/var/root/Library/Keychains/RavynPathQueryOnly","/private/var/db/mds/RavynPathQueryOnly","/private/var/root/Library/Preferences/RavynPathQueryOnly"};
        for(unsigned i=0;i<sizeof checks/sizeof checks[0];i++)for(unsigned who=0;who<2;who++) {
            pid_t pid=who?atoi(argv[1]):getpid();errno=0;int rc=query(pid,"file-write-create",1,checks[i]);
            printf("HOME_SANDBOX_QUERY pid=%d filter=PATH1 path=%s rc=%d errno=%d\n",pid,checks[i],rc,errno);
        }
        dlclose(lib);
    }
    return 0;
}
