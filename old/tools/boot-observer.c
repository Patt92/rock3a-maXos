/* Temporary read-only process/stack diagnostic. Output files only; no service control. */
#include <sys/types.h>
#include <sys/sysctl.h>
#include <sys/proc.h>
#include "../src/ravynos/Kernel/xnu/bsd/sys/stackshot.h"
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>
#include <errno.h>
#include <string.h>
static void capture(unsigned sequence) {
 char path[160];snprintf(path,sizeof(path),"/private/var/log/ravyn-boot-%u.txt",sequence);
 FILE *f=fopen(path,"w");if(!f)return;
 stackshot_config_t c={0};c.sc_pid=-1;c.sc_flags=0x10000|0x1000000|2;
 c.sc_out_buffer_addr=(uintptr_t)&c.sc_buffer;c.sc_out_size_addr=(uintptr_t)&c.sc_size;
 int result=syscall(491,1,&c,sizeof(c));
 fprintf(f,"stackshot result=%d errno=%d bytes=%u\n",result,errno,c.sc_size);fflush(f);fsync(fileno(f));
 if(!result && c.sc_buffer && c.sc_size && c.sc_size<=8*1024*1024) {
  snprintf(path,sizeof(path),"/private/var/log/ravyn-boot-%u.kcdata",sequence);
  FILE *out=fopen(path,"wb");if(out){fwrite((void*)(uintptr_t)c.sc_buffer,1,c.sc_size,out);fflush(out);fsync(fileno(out));fclose(out);}
 }
 int mib[4]={CTL_KERN,KERN_PROC,KERN_PROC_ALL,0};size_t size=0;
 if(sysctl(mib,4,NULL,&size,NULL,0)==0) {
  size+=sizeof(struct kinfo_proc)*64;struct kinfo_proc *list=malloc(size);
  if(list && sysctl(mib,4,list,&size,NULL,0)==0) {
   for(size_t i=0;i<size/sizeof(*list);++i)fprintf(f,"pid=%d ppid=%d state=%d comm=%s\n",list[i].kp_proc.p_pid,list[i].kp_eproc.e_ppid,list[i].kp_proc.p_stat,list[i].kp_proc.p_comm);
  }else fprintf(f,"sysctl list errno=%d\n",errno);
  free(list);
 }else fprintf(f,"sysctl size errno=%d\n",errno);
 fflush(f);fsync(fileno(f));

 fclose(f);
}
int main(void) {sleep(15);capture(0);sleep(45);capture(1);return 0;}
