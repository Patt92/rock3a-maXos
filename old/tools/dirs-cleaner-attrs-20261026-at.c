#include <sys/types.h>
#include <unistd.h>
#include <sys/attr.h>
#include <stdint.h>
#include <stdio.h>
#include <errno.h>
#include <string.h>
int main(void) {
 const char *paths[]={"/private/var/run","/private/tmp","/private/var/dirs_cleaner"};
 for(unsigned i=0;i<3;i++) for(unsigned dp=0;dp<2;dp++) {
  struct attrlist a={0}; uint32_t b[6]={0};
  a.bitmapcount=5; a.commonattr=0x00038008U|(dp?0x40000000U:0);
  errno=0; int rc=getattrlist(paths[i],&a,b,sizeof(b),0); int e=errno;
  printf("ATTR path=%s mask=0x%x rc=%d errno=%d error=%s len=%u type=%u uid=%u gid=%u mode=%o dp=%u\n",paths[i],a.commonattr,rc,e,strerror(e),b[0],b[1],b[2],b[3],b[4],b[5]);
 }
 return 0;
}
