/* Diagnostic capture through XNU's existing stackshot syscall. */
#include "sys/stackshot.h"
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>
#include <errno.h>
int main(int argc,char **argv) {
 stackshot_config_t c={0};c.sc_pid=argc>1?atoi(argv[1]):76;
 c.sc_flags=0x10000|0x1000000|2;
 c.sc_out_buffer_addr=(uintptr_t)&c.sc_buffer;c.sc_out_size_addr=(uintptr_t)&c.sc_size;
 int ret=syscall(491,1,&c,sizeof(c));
 printf("stackshot ret=%d errno=%d size=%u\n",ret,errno,c.sc_size);
 if(ret || !c.sc_buffer || c.sc_size>262144) return 1;
 unsigned char *b=(void*)(uintptr_t)c.sc_buffer;
 FILE *f=fopen("/tmp/ravyn-stackshot.kcdata","wb");
 if(f){fwrite(b,1,c.sc_size,f);fclose(f);}
 for(unsigned i=0;i<c.sc_size;i+=32){printf("KC ");for(unsigned j=i;j<c.sc_size && j<i+32;j++)printf("%02x",b[j]);printf("\n");}
 return 0;
}
