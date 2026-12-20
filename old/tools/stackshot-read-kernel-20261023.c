/* Read-only stackshot diagnostic for this project's Darwin 19 kernel.
 * Layouts/tags are from xnu/bsd/sys/stackshot.h and osfmk/kern/kcdata.h.
 * Uses the root-authorized native stackshot syscall, without Mach task ports. */
#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <mach/mach.h>
#include <mach/mach_vm.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

struct stackshot_config19 {
    int32_t pid;
    uint32_t flags;
    uint64_t delta, buffer;
    uint32_t size;
    uint64_t out_buffer, out_size;
};
_Static_assert(sizeof(struct stackshot_config19) == 48, "Darwin 19 config ABI");
struct item { uint32_t type, size; uint64_t flags; };
_Static_assert(sizeof(struct item) == 16, "kcdata header ABI");
static uint64_t u64(const void *p) { uint64_t n; memcpy(&n,p,8); return n; }
static uint32_t u32(const void *p) { uint32_t n; memcpy(&n,p,4); return n; }

static int describe(const unsigned char *data, size_t length) {
    size_t off=0, records=0;
    uint64_t tid=0;
    while (off <= length && length-off >= sizeof(struct item)) {
        struct item h;
        memcpy(&h,data+off,sizeof h);
        if (h.size > length-off-sizeof h) return 1;
        const unsigned char *p=data+off+sizeof h;
        if (h.type==0x905 && h.size>=120) {
            printf("TASK pid=%d name=%.32s suspend=%u\n",(int32_t)u32(p+84),p+88,u32(p+56));
        } else if (h.type==0x906 && h.size>=104) {
            tid=u64(p);
            printf("THREAD tid=%" PRIu64 " state=0x%x wait=0x%" PRIx64 " continuation=0x%" PRIx64 " syscalls=%" PRIu64 "\n",
                   tid,u32(p+88),u64(p+8),u64(p+16),u64(p+24));
        } else if (h.type==0x909) {
            printf("NAME tid=%" PRIu64 " %.*s\n",tid,(int)h.size,p);
        } else if (h.type==0x908 && h.size>=24) {
            printf("SHAREDCACHE address=0x%" PRIx64 " uuid=",u64(p));
            for (unsigned i=8;i<24;i++) printf("%02x",p[i]);
            putchar('\n');
        } else if (h.type==0x11 || (h.type>=0x20 && h.type<=0x2f)) {
            uint32_t type=(uint32_t)(h.flags>>32), count=(uint32_t)h.flags;
            uint32_t stride=(type==0x90d || type==0x90b)?16:(type==0x916?8:0);
            if (stride && count<=h.size/stride) {
                printf("%s tid=%" PRIu64 " count=%u",type==0x90b?"KERNELSTACK":"USERSTACK",tid,count);
                for (uint32_t i=0;i<count && i<48;i++) printf(" 0x%" PRIx64,u64(p+i*stride));
                putchar('\n');
            }
            if (type==0x31 && count<=h.size/24) {
                for (uint32_t i=0;i<count && i<16;i++) {
                    printf("IMAGE tid=%" PRIu64 " base=0x%" PRIx64 " uuid=",tid,u64(p+i*24));
                    for (unsigned j=8;j<24;j++) printf("%02x",p[i*24+j]);
                    putchar('\n');
                }
            }
            if (type==0x91d && count) {
                printf("WAITINFO count=%u payload=",count);
                for (uint32_t i=0;i<h.size && i<256;i++) printf("%02x",p[i]);
                putchar('\n');
            }
        }
        off+=sizeof h+h.size;
        records++;
    }
    printf("KCDATA records=%zu parsed=%zu bytes=%zu\n",records,off,length);
    return off!=length;
}

int main(int argc,char **argv) {
    if (argc!=3) { fprintf(stderr,"usage: stackshot-read PID OUTPUT\n"); return 2; }
    char *end=NULL;
    long target=strtol(argv[1],&end,10);
    if (!end || *end || target<1 || target>INT32_MAX) return 2;
    struct stackshot_config19 c={0};
    c.pid=(int32_t)target;
    c.flags=0x02|0x10000|0x20000|0x200000|0x800000|0x1000000;
    c.out_buffer=(uint64_t)(uintptr_t)&c.buffer;
    c.out_size=(uint64_t)(uintptr_t)&c.size;
    errno=0;
    /* Darwin 19's private stackshot ABI has no public SDK wrapper. */
#pragma clang diagnostic push
#pragma clang diagnostic ignored "-Wdeprecated-declarations"
    long result=syscall(491,1,&c,sizeof c);
#pragma clang diagnostic pop
    printf("STACKSHOT pid=%ld ret=%ld errno=%d bytes=%u address=0x%" PRIx64 "\n",target,result,errno,c.size,c.buffer);
    fflush(stdout);
    if (result || !c.buffer || !c.size) return 1;
    int fd=open(argv[2],O_WRONLY|O_CREAT|O_EXCL,0600);
    if (fd<0) { perror("open output"); return 1; }
    const unsigned char *data=(const unsigned char *)(uintptr_t)c.buffer;
    size_t written=0;
    while (written<c.size) {
        ssize_t n=write(fd,data+written,c.size-written);
        if (n<0 && errno==EINTR) continue;
        if (n<=0) { perror("write output"); close(fd); return 1; }
        written+=(size_t)n;
    }
    if (close(fd)) { perror("close output"); return 1; }
    int bad=describe(data,c.size);
    mach_vm_deallocate(mach_task_self(),(mach_vm_address_t)c.buffer,c.size);
    return bad;
}
