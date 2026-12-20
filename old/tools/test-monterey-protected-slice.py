from pathlib import Path
import hashlib,json,subprocess
r=Path('/mnt/build/ravynOS');w=r/'build/monterey-protected-slice-test';w.mkdir(exist_ok=True)
prefix=r'''
#include <stdint.h>
#include <stddef.h>
#include <stdio.h>
typedef int load_return_t;
typedef int kern_return_t;
typedef uint64_t vm_map_offset_t;
typedef uint64_t vm_map_size_t;
typedef int64_t off_t;
typedef void *vm_map_t;
struct vnode { int unused; };
struct cs_blob { int csb_platform_binary,csb_platform_path; };
struct pager_crypt_info { int (*page_decrypt)(void);void *crypt_ops;void *crypt_end; };
#define APPLE_UNPROTECTED_HEADER_SIZE (3*4096)
#define KERN_SUCCESS 0
#define LOAD_SUCCESS 0
#define LOAD_FAILURE 1
#define LOAD_BADMACHO 2
#define VM_MAP_DEBUG_APPLE_PROTECT 0
#define os_convert_overflow(a,p) ((*(p)=(a)),0)
#define os_add_overflow __builtin_add_overflow
#define os_sub_overflow __builtin_sub_overflow
static struct cs_blob blob={1,0};
static int calls, pager_result;
static uint64_t actual_start,actual_end;
static int dsmos_page_transform(void){return 0;}
static struct cs_blob *csvnode_get_blob(struct vnode *v,uint64_t offset){(void)v;(void)offset;return &blob;}
static int vm_map_apple_protected(vm_map_t m,uint64_t start,uint64_t end,uint64_t off,struct pager_crypt_info *info) {
 (void)m;(void)off;
 if(info->page_decrypt!=dsmos_page_transform || info->crypt_ops!=(void*)0x2e69cf40) return 8;
 ++calls;actual_start=start;actual_end=end;return pager_result;
}
'''
suffix=r'''
static int failures,checks;
static void test(const char *name,uint64_t off,uint64_t size,int64_t slice,uint64_t addr,uint64_t mapsize,int platform,int path,int pager,int want,int want_calls,uint64_t start,uint64_t end) {
 calls=0;actual_start=actual_end=0;blob.csb_platform_binary=platform;blob.csb_platform_path=path;pager_result=pager;
 int rc=unprotect_dsmos_segment(off,size,NULL,slice,NULL,addr,mapsize);
 int ok=rc==want && calls==want_calls && (!calls || (actual_start==start&&actual_end==end));
 ++checks;failures+=!ok;
 printf("SLICE_TEST %s pass=%d rc=%d calls=%d map=0x%llx..0x%llx\n",name,ok,rc,calls,(unsigned long long)actual_start,(unsigned long long)actual_end);
}
int main(void) {
 const uint64_t base=0x100000000ULL;
 test("fat_mds_skip_header",0x4000,0x1ac000,0x4000,base,0x1ac000,1,0,0,0,1,base+0x3000,base+0x1ac000);
 test("thin_same_mapping",0,0x1ac000,0,base,0x1ac000,1,0,0,0,1,base+0x3000,base+0x1ac000);
 test("fat_header_only",0x4000,0x3000,0x4000,base,0x3000,1,0,0,0,0,0,0);
 test("fat_header_subrange",0x5000,0x1000,0x4000,base,0x1000,1,0,0,0,0,0,0);
 test("after_header_unchanged",0x8000,0x4000,0x4000,base,0x4000,1,0,0,0,1,base,base+0x4000);
 test("thin_header_only",0,0x3000,0,base,0x3000,1,0,0,0,0,0,0);
 test("map_add_overflow",0x4000,0x4000,0x4000,UINT64_MAX-0x1000,0x4000,1,0,0,2,0,0,0);
 test("map_sub_underflow",0x4000,0x4000,0x4000,base,0x1000,1,0,0,2,0,0,0);
 test("platform_check_preserved",0x4000,0x1ac000,0x4000,base,0x1ac000,0,0,0,1,0,0,0);
 test("platform_path_denied",0x4000,0x1ac000,0x4000,base,0x1ac000,1,1,0,1,0,0,0);
 test("pager_error_propagates",0x4000,0x1ac000,0x4000,base,0x1ac000,1,0,4,1,1,base+0x3000,base+0x1ac000);
 printf("SLICE_RESULT checks=%d failures=%d\n",checks,failures);
 return failures?1:0;
}
'''
results={}
for name,path in [('before',r/'build/monterey-protected-slice-before/mach_loader.c'),('after',r/'src/ravynos/Kernel/xnu/bsd/kern/mach_loader.c')]:
 s=path.read_text();a=s.index('static load_return_t\nunprotect_dsmos_segment(');b=s.index('\n#else   /* CONFIG_CODE_DECRYPTION */',a)
 source=w/(name+'.c');source.write_text(prefix+s[a:b]+suffix);binary=w/name
 subprocess.run(['cc','-std=c11','-O2','-Wall','-Wextra','-Wno-unknown-pragmas',str(source),'-o',str(binary)],check=True)
 run=subprocess.run([str(binary)],text=True,capture_output=True)
 log=r/'logs'/('monterey-protected-slice-'+name+'-host-test.txt');log.write_text(run.stdout+run.stderr)
 results[name]={'exit':run.returncode,'evidence':str(log),'source_sha256':hashlib.sha256(source.read_bytes()).hexdigest()}
 print(name,run.stdout)
assert results['before']['exit']==1 and results['after']['exit']==0
(r/'logs/monterey-protected-slice-host-test.json').write_text(json.dumps({'scope':'Host-executed exact extracted loader function with pager/signing stubs; verifies offset/bounds math and preserved gating only, not actual decryption or guest acceptance.','results':results},indent=2)+'\n')
