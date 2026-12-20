from pathlib import Path
import hashlib
import json
import subprocess

r = Path('/mnt/build/ravynOS')
source = (r/'src/ravynos/Kernel/xnu/pexpert/gen/device_tree.c').read_text()
source = source[source.index('/* Bounded read-only Intel DT APIs'):]
out = r/'build/secure-dt-host-tests-20261026'
out.mkdir(exist_ok=True)
prefix = r'''
#include <assert.h>
#include <stdint.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define os_add_overflow __builtin_add_overflow
#define panic(...) abort()
enum {kSuccess=0,kError=-1,kDTMaxEntryNameLength=63};
typedef struct {char name[32];uint32_t length;} DeviceTreeNodeProperty;
typedef struct OpaqueDTEntry {uint32_t nProperties,nChildren;} DeviceTreeNode;
typedef struct OpaqueDTEntry *DTEntry;
static void DTInit(void *base) {(void)base;}
int SecureDTLookupEntry(const DTEntry,const char *,DTEntry *);
int SecureDTGetProperty(const DTEntry,const char *,const void **,unsigned int *);
'''
tests = r'''
static _Alignas(8) unsigned char buffer[16384];
static size_t used;
static unsigned checks;
#define CHECK(x) do {assert(x);checks++;} while(0)
static size_t property(const char *name,const char *value) {
 size_t at=used,n=strlen(value)+1;
 DeviceTreeNodeProperty p={0};strcpy(p.name,name);p.length=(uint32_t)n;
 memcpy(buffer+used,&p,sizeof p);used+=sizeof p;
 memcpy(buffer+used,value,n);used+=(n+3)&~(size_t)3;
 return at;
}
static size_t node(const char *name,unsigned children,int probe) {
 size_t at=used;DeviceTreeNode n={(uint32_t)(probe?2:1),children};
 memcpy(buffer+used,&n,sizeof n);used+=sizeof n;
 property("name",name);if(probe)property("probe","avx-on");return at;
}
int main(void) {
 DTEntry found=NULL,root,chosen,nested,options;const void *value=NULL;unsigned size=0;
 CHECK(SecureDTLookupEntry(NULL,"/",&found)==kError);
 memset(buffer,0,sizeof buffer);used=0;
 size_t ro=node("/",2,0),ch=node("chosen",1,1),ne=node("nested",0,0),op=node("options",0,0),total=used;
 root=(DTEntry)(buffer+ro);chosen=(DTEntry)(buffer+ch);nested=(DTEntry)(buffer+ne);options=(DTEntry)(buffer+op);
 DTSecureInit(buffer,(unsigned)used);
 CHECK(SecureDTLookupEntry(NULL,"/",&found)==0&&found==root);
 CHECK(SecureDTLookupEntry(NULL,"",&found)==0&&found==root);
 CHECK(SecureDTLookupEntry(NULL,"/chosen",&found)==0&&found==chosen);
 CHECK(SecureDTLookupEntry(NULL,"/chosen/nested",&found)==0&&found==nested);
 CHECK(SecureDTLookupEntry(chosen,"nested",&found)==0&&found==nested);
 CHECK(SecureDTLookupEntry(NULL,"/options",&found)==0&&found==options);
 CHECK(SecureDTGetProperty(chosen,"probe",&value,&size)==0&&size==7&&!memcmp(value,"avx-on",7));
 CHECK(SecureDTGetProperty(chosen,"absent",&value,&size)==kError);
 CHECK(SecureDTGetProperty((DTEntry)(buffer+1),"name",&value,&size)==kError);
 CHECK(SecureDTGetProperty((DTEntry)(uintptr_t)(UINTPTR_MAX-3),"name",&value,&size)==kError);
 CHECK(SecureDTLookupEntry(NULL,"/absent",&found)==kError);
 CHECK(SecureDTLookupEntry(NULL,"//chosen",&found)==kError);
 CHECK(SecureDTLookupEntry(NULL,NULL,&found)==kError);
 CHECK(SecureDTLookupEntry(NULL,"/",NULL)==kError);
 CHECK(SecureDTGetProperty(chosen,"name",NULL,&size)==kError);
 CHECK(SecureDTGetProperty(chosen,"name",&value,NULL)==kError);
 for(size_t n=sizeof(DeviceTreeNode);n<total;n++) {
  DTSecureInit(buffer,(unsigned)n);
  CHECK(SecureDTLookupEntry(NULL,"/options",&found)==kError);
 }
 DTSecureInit(buffer,(unsigned)total);
 DeviceTreeNodeProperty *p=(DeviceTreeNodeProperty *)(buffer+sizeof(DeviceTreeNode));
 uint32_t saved=p->length;p->length=UINT32_MAX;
 CHECK(SecureDTGetProperty(root,"name",&value,&size)==kError);p->length=saved;
 char oldname[32];memcpy(oldname,p->name,32);memset(p->name,'x',32);
 CHECK(SecureDTLookupEntry(NULL,"/chosen",&found)==kError);memcpy(p->name,oldname,32);
 unsigned props=root->nProperties;root->nProperties=UINT32_MAX;
 CHECK(SecureDTLookupEntry(NULL,"/chosen",&found)==kError);root->nProperties=props;
 memset(buffer,0,sizeof buffer);used=0;node("/",2,0);
 for(unsigned i=0;i<130;i++)node("a",i==129?0:1,0);
 node("options",0,0);DTSecureInit(buffer,(unsigned)used);
 CHECK(SecureDTLookupEntry(NULL,"/options",&found)==kError);
 uint32_t random=0x194621ab;
 for(unsigned i=0;i<2000;i++) {
  for(size_t j=0;j<2048;j++){random=random*1664525u+1013904223u;buffer[j]=(unsigned char)(random>>24);}
  DTSecureInit(buffer,2048);
  (void)SecureDTLookupEntry(NULL,"/chosen",&found);
  (void)SecureDTGetProperty((DTEntry)buffer,"name",&value,&size);checks++;
 }
 printf("SECURE_DT_HOST checks=%u failures=0\n",checks);return 0;
}
'''
file = out/'test.c'
file.write_text(prefix+source+tests)
command = ['/usr/bin/clang', '-std=c11', '-O1', '-g', '-Wall', '-Wextra', '-Werror', '-fsanitize=address,undefined', str(file), '-o', str(out/'test')]
build = subprocess.run(command, capture_output=True, text=True)
assert build.returncode == 0, build.stderr
result = subprocess.run([str(out/'test')], capture_output=True, text=True, timeout=30)
report = {'command':command,'exit':result.returncode,'stdout':result.stdout,'stderr':result.stderr,'actual_source_sha256':hashlib.sha256(source.encode()).hexdigest(),'scope':'Actual bounded parser source under ASan/UBSan; synthetic EFI buffers, not native boot acceptance'}
for base in [r,Path('/mnt/c/Users/Whoever/Documents/ravynOS')]:
    (base/'logs/secure-dt-host-tests-20261026.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps(report,indent=2))
raise SystemExit(result.returncode)
