#!/usr/bin/env python3
"""Extract actual changed functions; model dependencies, never native acceptance."""
from pathlib import Path
import ast,hashlib,json,re,subprocess
r=Path('/mnt/build/ravynOS');x=r/'src/ravynos/Kernel/xnu';w=r/'build/monterey-endpoint-kpis-host';w.mkdir(exist_ok=True)
def fn(s,name):
    m=re.search(r'(?m)^(?:static )?(?:vm_size_t|uint64_t|int|bool|boolean_t|zone_t|void \*|void)\s*\n'+name+r'\(',s);assert m,name
    a=s.index('{',m.end());depth=0
    for i in range(a,len(s)):
        if s[i]=='{':depth+=1
        elif s[i]=='}':
            depth-=1
            if not depth:return s[m.start():i+1]+'\n'
    raise AssertionError(name)
def read(p):return (x/p).read_text()
def const(name):
    for node in ast.parse((r/'tools/test-monterey-iokit-allocator-host.py').read_text()).body:
        if isinstance(node,ast.Assign) and any(isinstance(t,ast.Name) and t.id==name for t in node.targets):return ast.literal_eval(node.value)
    raise AssertionError(name)
k=read('osfmk/kern/kalloc.c');io=read('iokit/Kernel/IOLib.cpp');osobj=read('libkern/c++/OSObject.cpp');prefix=const('prefix');main=const('main')
prefix=prefix.replace('struct zone {size_t size;int id;};','struct zone {union {size_t size;size_t elem_size;};int id;};')
prefix=prefix.replace('{{16,0},{32,1},{64,2},{8192,3}},default_zone={0,99}','{{{16},0},{{32},1},{{64},2},{{8192},3}},default_zone={{8192},99}')
prefix=prefix.replace('static void *zalloc_canblock_tag(zone_t z,int,size_t,int){','static int zone_calls,last_canblock,last_nopagewait,vm_calls,last_kma;\nstatic void *zalloc_canblock_tag(zone_t z,int canblock,size_t,int){zone_calls++;last_canblock=canblock;last_nopagewait=0;')
old='static int kmem_alloc_flags(vm_map_t,vm_offset_t*out,size_t size,int,int){if(fail_vm||size>ravyn_data_max-vm_next)return 3;*out=vm_next;vm_next+=size;memset((void*)*out,0xcd,size);allocations[(void*)*out]={size,nullptr,true};vm_allocations++;return 0;}'
new='''static int kmem_alloc_flags(vm_map_t map,vm_offset_t*out,size_t size,int,int flags){vm_calls++;last_kma=flags;if(fail_vm||(map==ravyn_data_map&&size>ravyn_data_max-vm_next))return 3;if(map==ravyn_data_map){*out=vm_next;vm_next+=size;}else{*out=(uintptr_t)aligned_alloc(4096,size);}memset((void*)*out,0xcd,size);allocations[(void*)*out]={size,map==ravyn_data_map?nullptr:&default_zone,true};vm_allocations++;return 0;}'''
assert old in prefix;prefix=prefix.replace(old,new)
prefix=prefix.replace('allocations.erase(i);free(p);}', 'if(i->second.vm){vm_frees++;ledger--;}allocations.erase(i);free(p);}')
prefix+='''
using zalloc_flags_t=uint32_t;using vm_tag_t=int;using vm_allocation_site_t=int;
enum{Z_WAITOK=0,Z_NOWAIT=1,Z_NOPAGEWAIT=2,Z_ZERO=4,Z_NOFAIL=0x8000,KMA_NOPAGEWAIT=8,VM_TAG_BT=0};
#define VM_ALLOC_SITE_STATIC(a,b) int site=0
#define DTRACE_VM3(...)
#define MAX_SIZE_ZDLUT 32
#define KASAN_KALLOC 0
#define VM_MAX_TAG_ZONES 0
static int k_zindex_start;
static vm_size_t kalloc_kernmap_size=1024*1024,kalloc_largest_allocated,kalloc_large_total,kalloc_large_max;
unsigned kalloc_large_inuse;uint64_t kalloc_large_sum;static unsigned long kalloc_fallback_count;
static map_ kernel_map_storage,kalloc_map_storage;
static vm_map_t kernel_map=&kernel_map_storage,kalloc_map=&kalloc_map_storage;
static zone_t get_zone_dlut(size_t){return &default_zone;}
static zone_t get_zone_search(size_t,int){return &default_zone;}
static int vm_tag_alloc(vm_allocation_site_t*){return 1;}
static void kalloc_spin_lock(){}static void kalloc_unlock(){}
static void *zalloc_nopagewait_tag(zone_t z,size_t n,int t){void*p=zalloc_canblock_tag(z,1,n,t);last_nopagewait=1;return p;}
void ravyn_kfree_data(void*,vm_size_t);
void *ravyn_kalloc_flags(vm_size_t,zalloc_flags_t);
static long ivar_bytes;
#define OSIVAR_ACCUMSIZE(n) (ivar_bytes+=(long)(n))
#define IOTRACKING 0
static size_t page_size=4096,pageable_calls;
static void *IOMallocPageable(size_t size,size_t){pageable_calls++;return host_default_alloc(size);}
'''
backend='\n'.join(fn(k,n) for n in ['kalloc_canblock_internal','kalloc_canblock','ravyn_kalloc_flags','ravyn_kalloc_data_zone','ravyn_kalloc_data_flags','ravyn_kalloc_data','kalloc_data_external','kfree_data_external','ravyn_kfree_data','ravyn_kalloc_is_data'])
typed=io[io.index('extern vm_size_t kalloc_max_prerounded;\n\nstruct kalloc_type_view {'):]
typed+='\n'+fn(osobj,'OSObject_typed_operator_new')+'\n'+fn(osobj,'OSObject_typed_operator_delete')+'\n'+fn(io,'IOMallocPageableZero')
probe=(r/'src/ravynos/Kernel/Extensions/RavynMacPolicyProbe/RavynMacPolicyProbe.cpp').read_text();a=probe.index('static lab_fixed_descriptor fixed_descriptors[]={');b=probe.index('static bool allocator_zero(',a)
arrays=probe[a:b].replace('lab_fixed_descriptor','kalloc_type_view').replace('lab_variable_descriptor','kalloc_type_var_view')
extra=r'''
 // Public legacy callers still select the exact old flag path.
 for(bool block:{false,true}){size_t n=16;zone_calls=0;void*q=kalloc_canblock(&n,block,nullptr);CHECK(q&&last_canblock==block&&!last_nopagewait);kfree(q,16);}
 // External wrappers mask NOFAIL/private flags, choose wait semantics and zero only on request.
 for(unsigned f=0;f<8;f++)for(size_t n:{size_t(0),size_t(16),size_t(8193),size_t(65553)}){
  zone_calls=vm_calls=0;void*q=kalloc_data_external(n,f|0xffff8000u);
  if(n>=8193&&(f&Z_NOWAIT)){CHECK(!q&&zone_calls==0&&vm_calls==0);}else{
   CHECK(q&&ravyn_kalloc_is_data(q));CHECK((f&Z_ZERO)?zeros(q,n):n==0||((unsigned char*)q)[0]==0xcd);
   if(n<8193){CHECK(last_canblock==!(f&Z_NOWAIT));CHECK(last_nopagewait==!!((f&Z_NOPAGEWAIT)&&!(f&Z_NOWAIT)));}else CHECK(!!(last_kma&KMA_NOPAGEWAIT)==!!(f&Z_NOPAGEWAIT));
   kfree_data_external(q,n);CHECK(allocations.empty());
  }
  zone_calls=vm_calls=0;q=ravyn_kalloc_flags(n,f|0xffff8000u);
  if(n>=8193&&(f&Z_NOWAIT)){CHECK(!q&&zone_calls==0&&vm_calls==0);}else{
   CHECK(q&&!ravyn_kalloc_is_data(q));CHECK((f&Z_ZERO)?zeros(q,n):n==0||((unsigned char*)q)[0]==0xcd);
   if(n<8193){CHECK(last_canblock==!(f&Z_NOWAIT));CHECK(last_nopagewait==!!((f&Z_NOPAGEWAIT)&&!(f&Z_NOWAIT)));}else CHECK(!!(last_kma&KMA_NOPAGEWAIT)==!!(f&Z_NOPAGEWAIT));
   kfree(q,n);CHECK(allocations.empty());
  }
 }
 for(auto desc:fixed_descriptors)for(unsigned f=0;f<8;f++){
  auto compatible=desc;compatible.name="distinct descriptor";zone_calls=vm_calls=0;void*q=kalloc_type_impl_external(&desc,f|0xffff8000u);
  size_t n=desc.size&0xffffffu;
  if(n>=8193&&(f&Z_NOWAIT)){CHECK(!q&&vm_calls==0);}else{CHECK(q&&!ravyn_kalloc_is_data(q));CHECK((f&Z_ZERO)?zeros(q,n):n==0||((unsigned char*)q)[0]==0xcd);kfree_type_impl_external(&compatible,q);CHECK(allocations.empty());}
 }
 for(size_t n:{size_t(0),size_t(15),size_t(16),size_t(17),size_t(16385)}){
  kalloc_type_view desc={};desc.size=16;void*q=OSObject_typed_operator_new(&desc,n);CHECK(q&&zeros(q,n));CHECK(allocations[q].size>=n&&ivar_bytes==(long)n);OSObject_typed_operator_delete(&desc,q,n);CHECK(allocations.empty()&&ivar_bytes==0);
 }
 OSObject_typed_operator_delete(nullptr,nullptr,1ULL<<63);kfree_type_impl_external(nullptr,nullptr);kfree_data_external(nullptr,1ULL<<63);
 CHECK(kalloc_data_external(1ULL<<63,Z_ZERO)==nullptr);CHECK(ravyn_kalloc_flags(1ULL<<63,Z_ZERO)==nullptr);
 for(unsigned f=0;f<8;f++){fail_zone=true;CHECK(kalloc_data_external(16,f)==nullptr);CHECK(ravyn_kalloc_flags(16,f)==nullptr);fail_zone=false;fail_vm=true;CHECK(kalloc_data_external(16384,f)==nullptr);CHECK(ravyn_kalloc_flags(16384,f)==nullptr);fail_vm=false;}
 for(size_t align:{size_t(0),size_t(1),size_t(16),size_t(4096)}){void*q=IOMallocPageableZero(17,align);CHECK(q&&zeros(q,17));kfree(q,17);}
 size_t calls=pageable_calls;CHECK(!IOMallocPageableZero(1,4097));CHECK(!IOMallocPageableZero(1,1ULL<<40));CHECK(pageable_calls==calls);
 fail_default=true;CHECK(!IOMallocPageableZero(32,16));fail_default=false;
 CHECK(allocations.empty()&&vm_allocations==vm_frees&&ledger==0);
'''
needle=' free(arena);printf';assert needle in main;main=main.replace(needle,extra+needle).replace('IOKIT_ALLOC_HOST_RESULT','ENDPOINT_ALLOC_HOST_RESULT')
allocator=prefix+backend+typed+arrays+main

proc_prefix=r'''
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <sys/time.h>
#include <cerrno>
struct cred{struct{struct auditinfo*as_aia_p;}cr_audit;unsigned cr_uid,cr_gid,cr_ruid,cr_rgid;int refs;};struct auditinfo{unsigned ai_auid,ai_asid;};using kauth_cred_t=cred*;using posix_cred_t=cred*;
struct audit_token_t{unsigned val[8];};struct fileglob{int type;void*fg_data;};struct fileproc{fileglob*f_fglob;int refs;};struct filedesc{int fd_lastfile,fd_nfiles;fileproc**fd_ofiles;unsigned char*fd_ofileflags;};struct proc{timeval p_start;proc*p_pptr;filedesc*p_fd;cred*credentials;int p_pid,p_idversion;};using proc_t=proc*;using file_type_t=int;
struct proc_fdinfo{int32_t proc_fd;uint32_t proc_fdtype;};
#define PROC_NULL nullptr
#define UF_RESERVED 1
#define DTYPE_PIPE 6
#define DTYPE_ATALK 7
#define PROX_FDTYPE_ATALK 100
#define FILEGLOB_DTYPE(fg) ((fg)->type)
static int fdlocks,listlocks,lookups,drops;
static void proc_fdlock(proc_t){assert(fdlocks++==0);}static void proc_fdunlock(proc_t){assert(--fdlocks==0);}
static void proc_list_lock(){assert(listlocks++==0);}static void proc_list_unlock(){assert(--listlocks==0);}
static cred*posix_cred_get(cred*c){return c;}static cred*kauth_cred_proc_ref(proc_t p){assert(listlocks==1);p->credentials->refs++;return p->credentials;}static void kauth_cred_unref(cred**c){assert(listlocks==1&&(*c)->refs>0);(*c)->refs--;*c=nullptr;}
static int fp_lookup(proc_t p,int fd,fileproc**fp,int locked){assert(fdlocks==1&&locked==1);lookups++;if(fd<0||fd>=p->p_fd->fd_nfiles||!p->p_fd->fd_ofiles[fd]||(p->p_fd->fd_ofileflags[fd]&UF_RESERVED))return EBADF;*fp=p->p_fd->fd_ofiles[fd];(*fp)->refs++;return 0;}
static void fp_drop(proc_t,int,fileproc*fp,int locked){assert(fdlocks==1&&locked==1&&fp->refs>0);fp->refs--;drops++;}
using lck_mtx_t=int;struct pipe{int*pipe_mtxp;struct{size_t size;}pipe_buffer;int pipe_evlist;};struct pipepair{lck_mtx_t pp_mtx;pipe pp_rpipe,pp_wpipe;uint64_t pp_pipe_id;};
#define PIPE_PAIR(p) ((pipepair*)((p)->pipe_mtxp))
#define _Atomic
static uint64_t pipe_unique_id=1;
#define os_atomic_inc_orig(p,o) __atomic_fetch_add(p,1,__ATOMIC_RELAXED)
#define TAILQ_INIT(p) (*(p)=0)
#define __improbable(p) (p)
#define CONFIG_EMBEDDED 1
static pipepair pipe_storage;static int pipe_zone,pipe_mtx_grp,pipe_mtx_attr,pipe_fail;static bool zone_fail;
static pipepair*zalloc(int){if(zone_fail)return nullptr;return &pipe_storage;}static void zfree(int,void*){}
static void lck_mtx_init(int*p,int,int){*p=0;}static void lck_mtx_destroy(int*,int){}
static size_t choose_pipespace(size_t,int){return 4096;}static int pipespace(pipe*,size_t){return pipe_fail;}
#define bzero(p,n) memset(p,0,n)
static int checks;
#define CHECK(c) do{checks++;if(!(c)){fprintf(stderr,"failed %d: %s\n",__LINE__,#c);return 1;}}while(0)
'''
proc_functions='\n'.join([fn(read('bsd/kern/kern_proc.c'),'proc_starttime'),fn(read('bsd/kern/kern_prot.c'),'proc_calc_audit_token'),fn(read('bsd/kern/kern_prot.c'),'proc_parent_audit_token'),fn(read('bsd/kern/proc_info.c'),'proc_fdlist'),fn(read('bsd/kern/sys_pipe.c'),'pipepair_alloc'),fn(read('bsd/kern/sys_pipe.c'),'pipe_id'),fn(read('bsd/kern/kern_descrip.c'),'fp_get_pipe_id')])
proc_main=r'''
int main(){
 fileproc*slots[100]={};unsigned char flags[100]={};filedesc fds={0,100,slots,flags};auditinfo ai={91,92};cred cr={{&ai},11,12,13,14,0};proc parent={{1,2},nullptr,&fds,&cr,101,7};proc child={{123456,654321},&parent,&fds,&cr,202,8};
 timeval tv={9,9};CHECK(proc_starttime(nullptr,&tv)==EINVAL&&tv.tv_sec==9);CHECK(proc_starttime(&child,nullptr)==EINVAL);CHECK(proc_starttime(&child,&tv)==0&&tv.tv_sec==123456&&tv.tv_usec==654321);
 audit_token_t tok={};proc_parent_audit_token(&child,&tok);unsigned expected[]={91,11,12,13,14,101,92,7};CHECK(!memcmp(tok.val,expected,sizeof(expected)));CHECK(!cr.refs&&!listlocks);
 parent.p_pid=303;parent.p_idversion=9;cr.cr_uid=51;proc_parent_audit_token(&child,&tok);CHECK(tok.val[1]==51&&tok.val[5]==303&&tok.val[7]==9);
 size_t count=77;CHECK(proc_fdlist(nullptr,nullptr,&count)==EINVAL&&count==77);CHECK(proc_fdlist(&child,nullptr,nullptr)==EINVAL);CHECK(proc_fdlist(&child,nullptr,&count)==0&&count==0);
 fileglob glob1={1,nullptr},glob2={DTYPE_ATALK,nullptr};fileproc fp1={&glob1,0},fp2={&glob2,0};slots[5]=&fp1;slots[90]=&fp2;fds.fd_lastfile=90;proc_fdinfo buf[3]={{-1,0},{-1,0},{-1,0}};
 CHECK(proc_fdlist(&child,nullptr,&count)==0&&count==91);count=1;CHECK(proc_fdlist(&child,buf,&count)==0&&count==1&&buf[0].proc_fd==5&&buf[1].proc_fd==-1);
 count=3;CHECK(proc_fdlist(&child,buf,&count)==0&&count==2&&buf[1].proc_fd==90&&buf[1].proc_fdtype==PROX_FDTYPE_ATALK&&buf[2].proc_fd==-1);
 flags[5]=UF_RESERVED;count=1;CHECK(proc_fdlist(&child,buf,&count)==0&&count==1&&buf[0].proc_fd==90);flags[5]=0;count=0;buf[0].proc_fd=-8;CHECK(proc_fdlist(&child,buf,&count)==0&&count==0&&buf[0].proc_fd==-8);
 pipe*rp=nullptr,*wp=nullptr;uint64_t old=0;
 for(int i=0;i<1000;i++){CHECK(pipepair_alloc(&rp,&wp)==0);CHECK(pipe_id(rp)==pipe_id(wp)&&pipe_id(rp)>old);old=pipe_id(rp);}
 zone_fail=true;CHECK(pipepair_alloc(&rp,&wp)==ENOMEM);zone_fail=false;pipe_fail=ENOMEM;CHECK(pipepair_alloc(&rp,&wp)==ENOMEM);pipe_fail=0;CHECK(pipepair_alloc(&rp,&wp)==0&&pipe_id(rp)>old);
 fileglob rg={DTYPE_PIPE,rp},wg={DTYPE_PIPE,wp};fileproc rfp={&rg,0},wfp={&wg,0};slots[5]=&rfp;slots[90]=&wfp;uint64_t id=99;
 CHECK(fp_get_pipe_id(nullptr,5,&id)==EINVAL&&id==99);CHECK(fp_get_pipe_id(&child,5,nullptr)==EINVAL);CHECK(fp_get_pipe_id(&child,-1,&id)==EBADF&&id==99);CHECK(fp_get_pipe_id(&child,99,&id)==EBADF&&id==99);
 CHECK(fp_get_pipe_id(&child,5,&id)==0&&id==pipe_id(wp));uint64_t saved=id;CHECK(fp_get_pipe_id(&child,90,&id)==0&&id==saved);slots[90]=nullptr;CHECK(fp_get_pipe_id(&child,5,&id)==0&&id==saved);
 slots[90]=&fp1;CHECK(fp_get_pipe_id(&child,90,&id)==ENOTSUP&&id==saved);flags[5]=UF_RESERVED;CHECK(fp_get_pipe_id(&child,5,&id)==EBADF);CHECK(!rfp.refs&&!wfp.refs&&!fp1.refs&&!fdlocks&&drops==4&&lookups==7);
 printf("ENDPOINT_PROC_PIPE_HOST_RESULT checks=%d failures=0\n",checks);return 0;
}
'''
results=[]
for name,source in [('allocator',allocator),('proc-pipe',proc_prefix+proc_functions+proc_main)]:
    p=w/(name+'.cpp');p.write_text(source);binary=w/name
    cmd=['clang++','-std=c++17','-O1','-g','-Wall','-Wextra','-Werror','-fsanitize=address,undefined','-fno-sanitize-recover=all',str(p),'-o',str(binary)]
    b=subprocess.run(cmd,capture_output=True,text=True);item={'name':name,'command':cmd,'source_sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'compile_exit':b.returncode,'compile_stderr':b.stderr}
    if not b.returncode:
        t=subprocess.run([str(binary)],capture_output=True,text=True);item.update(runtime_exit=t.returncode,stdout=t.stdout,stderr=t.stderr)
    results.append(item)
report={'passed':all(i.get('runtime_exit')==0 for i in results),'results':results,'limits':['Extracted actual source; dependencies modeled','No native OOM/memory pressure/concurrency/ABI runtime acceptance','Existing donor arrays refer to Sandbox diagnostic metadata, not an independently extracted EndpointSecurity type inventory']}
(r/'logs/monterey-endpoint-kpis-host.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2));raise SystemExit(not report['passed'])
