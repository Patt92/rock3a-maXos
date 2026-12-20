#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>
#include <sys/stat.h>
int main(void) {
 const char *paths[]={"/Library/Keychains/System.keychain","/System/Volumes/Data/Library/Keychains/System.keychain","/private/var/db/SystemKey","/System/Volumes/Data/private/var/db/SystemKey"};
 setbuf(stdout,NULL); alarm(15);
 for (unsigned i=0;i<sizeof paths/sizeof paths[0];i++) {
  char buf[PATH_MAX]={0};errno=0;char *p=realpath(paths[i],buf);
  printf("KEY_PATH input=%s realpath=%s errno=%d\n",paths[i],p?buf:"FAIL",errno);
  int fd=open(paths[i],O_RDONLY);if(fd<0){printf("KEY_OPEN errno=%d\n",errno);continue;}
  struct stat st; if(fstat(fd,&st)==0)printf("KEY_ID dev=%llu ino=%llu bytes=%lld uid=%u mode=%o\n",(unsigned long long)st.st_dev,(unsigned long long)st.st_ino,(long long)st.st_size,st.st_uid,st.st_mode);
  errno=0;int rc=fcntl(fd,F_GETPATH,buf);printf("KEY_GETPATH rc=%d errno=%d path=%s\n",rc,errno,rc==0?buf:"FAIL");close(fd);
 }
 return 0;
}
