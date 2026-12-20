#include <sys/types.h>
#include <sys/stat.h>
#include <sys/attr.h>
#include <unistd.h>
#include <stdlib.h>
#include <stdint.h>
#include <stdio.h>
#include <errno.h>
int main(void) {
 char path[]="/cores/hfs-class-test-XXXXXX";
 if(!mkdtemp(path)){perror("mkdtemp");return 1;}
 struct attrlist a={0};a.bitmapcount=5;a.commonattr=ATTR_CMN_OWNERID|ATTR_CMN_DATA_PROTECT_FLAGS;
 uint32_t values[2]={0,0};struct stat st;int failed=0;
 int z=setattrlist(path,&a,values,sizeof(values),0);int ze=errno;
 values[0]=501;values[1]=1;errno=0;int n=setattrlist(path,&a,values,sizeof(values),0);int ne=errno;
 if(lstat(path,&st)){perror("lstat");return 2;}
 printf("HFS_CLASS_SET zero_rc=%d zero_errno=%d nonzero_rc=%d nonzero_errno=%d uid=%u mode=%o\n",z,ze,n,ne,st.st_uid,st.st_mode&07777);
 if(z!=0 || n!=-1 || ne!=ENOTSUP || st.st_uid!=0 || (st.st_mode&07777)!=0700)failed++;
 a.commonattr=ATTR_CMN_DATA_PROTECT_FLAGS;uint32_t got[2]={0xffffffff,0xffffffff};errno=0;int g=getattrlist(path,&a,got,sizeof(got),0);
 printf("HFS_CLASS_GET rc=%d errno=%d bytes=%u class=%u\n",g,errno,got[0],got[1]);
 if(g!=0||got[0]!=8||got[1]!=0)failed++;
 if(rmdir(path)){perror("rmdir");failed++;}
 printf("HFS_CLASS_NATIVE failures=%d\n",failed);return failed?1:0;
}
