/* Observe actual cache mappings and library loading; do not alter target state. */
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <mach/mach.h>
#include <mach/mach_vm.h>
#include <mach-o/dyld_images.h>
#include <signal.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/wait.h>
#include <unistd.h>
struct cache_mapping {uint64_t address,size,offset;uint32_t maxprot,prot;};
static uint64_t slide;
static void check(uint64_t preferred,int fd,struct cache_mapping *m,unsigned n) {
    uint64_t addr=preferred+slide;
    mach_vm_address_t region=addr;
    mach_vm_size_t size=0;
    natural_t depth=0;
    vm_region_submap_info_data_64_t info={0};
    kern_return_t kr;
    do {
        mach_msg_type_number_t count=VM_REGION_SUBMAP_INFO_COUNT_64;
        kr=mach_vm_region_recurse(mach_task_self(),&region,&size,&depth,(vm_region_recurse_info_t)&info,&count);
        if (kr || !info.is_submap) break;
        depth++;
    } while(depth<16);
    printf("CACHE_REGION preferred=0x%"PRIx64" address=0x%"PRIx64" kr=%u start=0x%"PRIx64" size=0x%"PRIx64" prot=%u maxprot=%u\n",preferred,addr,kr,region,size,info.protection,info.max_protection);
    unsigned char actual[64]={0},disk[64]={0};mach_vm_size_t copied=0;
    kr=mach_vm_read_overwrite(mach_task_self(),addr,sizeof actual,(mach_vm_address_t)actual,&copied);
    printf("CACHE_READ preferred=0x%"PRIx64" kr=%u bytes=%"PRIu64"",preferred,kr,copied);
    for(unsigned i=0;i<n;i++) if(preferred>=m[i].address && preferred-m[i].address<m[i].size) {
        uint64_t off=m[i].offset+preferred-m[i].address;
        ssize_t got=pread(fd,disk,sizeof disk,(off_t)off);
        printf(" disk_offset=0x%"PRIx64" disk_read=%zd equal=%d",off,got,!kr && copied==sizeof actual && got==sizeof disk && !memcmp(disk,actual,sizeof disk));
        break;
    }
    printf(" data=");for(unsigned i=0;i<16 && i<copied;i++) printf("%02x",actual[i]);puts("");
}
static void load_library(const char *path,const char *symbol) {
    pid_t child=fork();
    if(child==0) {
        alarm(12);
        printf("LIBRARY_BEGIN %s\n",path);
        void *handle=dlopen(path,RTLD_NOW|RTLD_LOCAL);
        const char *err=handle?NULL:dlerror();
        printf("LIBRARY_OPEN handle=%p error=%s\n",handle,err?err:"none");
        if(!handle)_exit(1);
        void *sym=dlsym(handle,symbol);
        printf("LIBRARY_SYMBOL name=%s ptr=%p\n",symbol,sym);
        _exit(sym?0:2);
    }
    int status=0;pid_t waited=waitpid(child,&status,0);
    printf("LIBRARY_RESULT path=%s child=%d waited=%d status=0x%x signal=%d exit=%d\n",path,child,waited,status,WIFSIGNALED(status)?WTERMSIG(status):0,WIFEXITED(status)?WEXITSTATUS(status):-1);
}
int main(void) {
    setbuf(stdout,NULL);alarm(45);
    struct task_dyld_info d={0};mach_msg_type_number_t count=TASK_DYLD_INFO_COUNT;
    kern_return_t kr=task_info(mach_task_self(),TASK_DYLD_INFO,(task_info_t)&d,&count);
    if(kr)return 1;
    mach_vm_size_t copied=0;uint64_t base=0;unsigned char uuid[16]={0};
#define READ_INFO(member,out) mach_vm_read_overwrite(mach_task_self(),d.all_image_info_addr+offsetof(struct dyld_all_image_infos,member),sizeof(out),(mach_vm_address_t)&out,&copied)
    kr=READ_INFO(sharedCacheSlide,slide);if(kr)return 1;
    kr=READ_INFO(sharedCacheBaseAddress,base);if(kr)return 1;
    kr=READ_INFO(sharedCacheUUID,uuid);if(kr)return 1;
    printf("CACHE_LAYOUT pid=%d slide=0x%"PRIx64" base=0x%"PRIx64" uuid=",getpid(),slide,base);
    for(unsigned i=0;i<16;i++)printf("%02x",uuid[i]);puts("");
    const char *paths[]={"/System/Library/dyld/dyld_shared_cache_x86_64h","/System/Library/dyld/dyld_shared_cache_x86_64"};
    int fd=-1;unsigned char header[256];
    for(unsigned i=0;i<2;i++) {
        int candidate=open(paths[i],O_RDONLY);
        if(candidate<0)continue;
        if(pread(candidate,header,sizeof header,0)==sizeof header && !memcmp(header+88,uuid,16)){fd=candidate;printf("CACHE_FILE path=%s\n",paths[i]);break;}
        close(candidate);
    }
    if(fd<0){puts("CACHE_FILE no matching UUID");return 1;}
    uint32_t mapping_offset,mapping_count;
    memcpy(&mapping_offset,header+16,4);memcpy(&mapping_count,header+20,4);
    struct cache_mapping m[16];
    if(mapping_count>16 || pread(fd,m,mapping_count*sizeof m[0],mapping_offset)!=(ssize_t)(mapping_count*sizeof m[0]))return 1;
    const uint64_t preferred[]={0x7ff8800a8000ULL,0x7ff881fcfdb8ULL,0x7ff881ffd6d8ULL,0x7ff882003ae8ULL};
    for(unsigned i=0;i<sizeof preferred/sizeof preferred[0];i++)check(preferred[i],fd,m,mapping_count);
    close(fd);
    load_library("/System/Library/Frameworks/QuartzCore.framework/QuartzCore","QuartzCoreVersionNumber");
    load_library("/System/Library/Frameworks/OpenGL.framework/OpenGL","CGLQueryRendererInfo");
    puts("CACHE_LAYOUT_PROBE_DONE");
    return 0;
}
