from pathlib import Path
import re,json,subprocess,hashlib
r=Path("/mnt/build/ravynOS");x=r/"src/ravynos/Kernel/xnu";w=r/"build/monterey-iokit-allocator-host";w.mkdir()
def fn(s,name):
 m=re.search(r"(?m)^(?:static )?(?:vm_size_t|bool|boolean_t|zone_t|void \*|void)\s*\n"+name+r"\(",s);assert m,name
 a=s.index("{",m.end());depth=0
 for i in range(a,len(s)):
  if s[i]=="{":depth+=1
  elif s[i]=="}":
   depth-=1
   if depth==0:return s[m.start():i+1]+"\n"
 raise AssertionError(name)
k=(x/"osfmk/kern/kalloc.c").read_text();io=(x/"iokit/Kernel/IOLib.cpp").read_text()
prefix=r'''
#include <cassert>
#include <cstdint>
#include <cstddef>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <cstdarg>
#include <map>
#include <stdexcept>
#include <functional>
using vm_size_t=uintptr_t;using vm_offset_t=uintptr_t;using boolean_t=int;
using kern_return_t=int;using vm_map_offset_t=uintptr_t;
#define TRUE 1
#define FALSE 0
#define KERN_SUCCESS 0
#define VM_KERN_MEMORY_KALLOC 1
#define KMA_ATOMIC 1
#define VM_MAP_REMOVE_KUNWIRE 1
#define VM_KERNEL_POINTER_SIGNIFICANT_BITS 39
#define ZONE_NULL nullptr
#define MAX_K_ZONE 4
#define round_page(n) (((n)+4095u)&~4095ULL)
struct zone {size_t size;int id;};using zone_t=zone*;
struct map_ {};using vm_map_t=map_*;
static map_ data_map;
static zone data_zone_storage[]={{16,0},{32,1},{64,2},{8192,3}},default_zone={0,99};
static zone_t ravyn_data_zones[]={&data_zone_storage[0],&data_zone_storage[1],&data_zone_storage[2],&data_zone_storage[3]};
static struct {size_t kzc_size;} k_zone_config[]={{16},{32},{64},{8192}};
static vm_map_t ravyn_data_map=&data_map;
static vm_offset_t ravyn_data_min,ravyn_data_max,vm_next;
vm_size_t kalloc_max_prerounded=8193;
static int checks,vm_locks=0,vm_allocations=0,vm_frees=0,ledger=0;
static bool fail_default=false,fail_zone=false,fail_vm=false;
struct allocation {size_t size;zone_t owner;bool vm;};
static std::map<void*,allocation> allocations;
[[noreturn]] static void panic(const char *fmt,...){(void)fmt;throw std::runtime_error("kernel panic");}
static void *zalloc_canblock_tag(zone_t z,int,size_t,int){if(fail_zone)return nullptr;void*p=malloc(z->size);memset(p,0xcd,z->size);allocations[p]={z->size,z,false};return p;}
static size_t zone_element_size(void*p,zone_t*z){auto i=allocations.find(p);if(i==allocations.end()||i->second.vm)return 0;if(z)*z=i->second.owner;return i->second.size;}
static void zone_require(void*p,zone_t z){auto i=allocations.find(p);if(i==allocations.end()||i->second.owner!=z)panic("zone mismatch");}
static void zfree(zone_t z,void*p){zone_require(p,z);allocations.erase(p);free(p);}
static int kmem_alloc_flags(vm_map_t,vm_offset_t*out,size_t size,int,int){if(fail_vm||size>ravyn_data_max-vm_next)return 3;*out=vm_next;vm_next+=size;memset((void*)*out,0xcd,size);allocations[(void*)*out]={size,nullptr,true};vm_allocations++;return 0;}
static void vm_map_lock(vm_map_t){vm_locks++;}
static void vm_map_unlock(vm_map_t){assert(vm_locks==1);vm_locks--;}
static size_t vm_map_lookup_kalloc_entry_locked(vm_map_t,void*p){auto i=allocations.find(p);if(i==allocations.end()||!i->second.vm)panic("invalid map entry");return i->second.size;}
static int vm_map_remove_locked(vm_map_t,uintptr_t start,uintptr_t end,int){auto i=allocations.find((void*)start);if(i==allocations.end()||end-start!=i->second.size)panic("bad remove");allocations.erase(i);vm_frees++;return 0;}
static void KALLOC_ZINFO_SALLOC(size_t){ledger++;}
static void KALLOC_ZINFO_SFREE(size_t){ledger--;}
static void *host_default_alloc(size_t size){if(fail_default)return nullptr;size_t actual=size?size:16;void*p=malloc(actual);if(p){memset(p,0xcd,actual);allocations[p]={actual,&default_zone,false};}return p;}
#define kalloc_tag_bt(size,tag) host_default_alloc(size)
static void kfree(void*p,size_t size){auto i=allocations.find(p);if(i==allocations.end()||i->second.owner!=&default_zone||size>i->second.size)panic("bad default free");allocations.erase(i);free(p);}
struct kalloc_type_view;struct kalloc_type_var_view;
using kalloc_type_view_t=kalloc_type_view*;using kalloc_type_var_view_t=kalloc_type_var_view*;
'''
backend="\n".join(fn(k,n) for n in ["ravyn_kalloc_data_zone","ravyn_kalloc_data","ravyn_kfree_data","ravyn_kalloc_is_data"])
a=io.index("extern vm_size_t kalloc_max_prerounded;\n\nstruct kalloc_type_view {");typed=io[a:]
# Lab arrays retain all donor metadata, with pointers relocated to host strings.
probe=(r/"src/ravynos/Kernel/Extensions/RavynMacPolicyProbe/RavynMacPolicyProbe.cpp").read_text()
a=probe.index("static lab_fixed_descriptor fixed_descriptors[]={");b=probe.index("static bool allocator_zero(",a)
arrays=probe[a:b].replace("lab_fixed_descriptor","kalloc_type_view").replace("lab_variable_descriptor","kalloc_type_var_view")
main=r'''
#define CHECK(c) do{checks++;if(!(c)){fprintf(stderr,"failed line %d: %s\n",__LINE__,#c);return 1;}}while(0)
static bool zeros(void*p,size_t n){if(!p)return false;for(size_t i=0;i<n;i++)if(((unsigned char*)p)[i])return false;return true;}
static bool panics(std::function<void()> fn){try{fn();}catch(const std::runtime_error&){vm_locks=0;return true;}return false;}
int main(){
 void*arena=aligned_alloc(4096,16*1024*1024);assert(arena);ravyn_data_min=(uintptr_t)arena;ravyn_data_max=ravyn_data_min+16*1024*1024;vm_next=ravyn_data_min;
 for(auto &d:fixed_descriptors){void*p=IOMallocTypeImpl(&d);CHECK(zeros(p,d.size));CHECK(!ravyn_kalloc_is_data(p));memset(p,0x5a,d.size);auto free_d=d;free_d.name="different free";IOFreeTypeImpl(&free_d,p);CHECK(allocations.empty());}
 size_t sizes[]={0,1,15,16,17,31,32,33,63,64,65,113,8192,8193,16385,65553};
 for(auto &d:variable_descriptors){for(size_t n:sizes){void*p=IOMallocTypeVarImpl(&d,n);CHECK(zeros(p,n));CHECK(!!ravyn_kalloc_is_data(p)==!!(d.flags&8));memset(p,0x5a,n);auto free_d=d;free_d.name="different free";IOFreeTypeVarImpl(&free_d,p,n);CHECK(allocations.empty());}CHECK(IOMallocTypeVarImpl(&d,1ULL<<63)==nullptr);CHECK(IOMallocTypeVarImpl(&d,1ULL<<39)==nullptr);IOFreeTypeVarImpl(&d,nullptr,1ULL<<63);}
 for(size_t n:sizes){void*p=IOMallocData(n);CHECK(p&&ravyn_kalloc_is_data(p));memset(p,0x5a,n);IOFreeData(p,n);CHECK(allocations.empty());}
 CHECK(IOMallocData(1ULL<<63)==nullptr);CHECK(IOMallocData(1ULL<<39)==nullptr);CHECK(IOMallocData(32*1024*1024)==nullptr);
 IOFreeData(nullptr,1ULL<<63);IOFreeTypeImpl(nullptr,nullptr);IOFreeTypeVarImpl(nullptr,nullptr,1ULL<<63);CHECK(allocations.empty());
 auto d=fixed_descriptors[0];auto v=variable_descriptors[0];auto data=v;data.flags|=8;
 fail_default=true;CHECK(panics([&]{IOMallocTypeImpl(&d);}));CHECK(IOMallocTypeVarImpl(&v,16)==nullptr);fail_default=false;
 fail_zone=true;CHECK(IOMallocData(16)==nullptr);CHECK(IOMallocTypeVarImpl(&data,16)==nullptr);fail_zone=false;
 fail_vm=true;CHECK(IOMallocData(16384)==nullptr);CHECK(IOMallocTypeVarImpl(&data,16384)==nullptr);fail_vm=false;
 d.flags|=0x8000;CHECK(panics([&]{IOMallocTypeImpl(&d);}));d=fixed_descriptors[0];d.zone=(void*)1;CHECK(panics([&]{IOMallocTypeImpl(&d);}));
 v.version=2;CHECK(panics([&]{IOMallocTypeVarImpl(&v,16);}));v=variable_descriptors[0];v.flags|=0x8000;CHECK(panics([&]{IOMallocTypeVarImpl(&v,16);}));
 v=variable_descriptors[0];v.zones[19]=1;CHECK(panics([&]{IOMallocTypeVarImpl(&v,16);}));
 void*p=IOMallocData(16);CHECK(panics([&]{IOFreeTypeImpl(&fixed_descriptors[0],p);}));CHECK(panics([&]{IOFreeTypeVarImpl(&variable_descriptors[0],p,16);}));CHECK(panics([&]{IOFreeData(p,1ULL<<63);}));IOFreeData(p,16);
 p=IOMallocTypeVarImpl(&variable_descriptors[0],16);CHECK(panics([&]{IOFreeData(p,16);}));IOFreeTypeVarImpl(&variable_descriptors[0],p,16);
 p=IOMallocData(16);CHECK(panics([&]{IOFreeData(p,33);}));IOFreeData(p,16);
 p=IOMallocData(8193);CHECK(panics([&]{IOFreeData(p,65536);}));CHECK(panics([&]{IOFreeData((char*)p+4096,8193);}));IOFreeData(p,8193);
 CHECK(allocations.empty());CHECK(vm_allocations==vm_frees);CHECK(ledger==0&&vm_locks==0);
 free(arena);printf("IOKIT_ALLOC_HOST_RESULT checks=%d failures=0\n",checks);return 0;
}
'''
p=w/"test.cpp";p.write_text(prefix+backend+typed+arrays+main)
cmd=["c++","-std=c++17","-O1","-g","-Wall","-Wextra","-Werror","-fsanitize=undefined","-fno-sanitize-recover=all",str(p),"-o",str(w/"test")]
b=subprocess.run(cmd,capture_output=True,text=True);j={"command":cmd,"build_exit":b.returncode,"build_stdout":b.stdout,"build_stderr":b.stderr,"source_sha256":hashlib.sha256(p.read_bytes()).hexdigest(),"limitations":["Extracted real functions with modeled allocator/VM/zone/lock/panic dependencies","Not native OOM, malformed-free panic or concurrency coverage","Exact raw donor descriptors reproduced as lab objects; actual donor remains unloaded"]}
if b.returncode==0:
 t=subprocess.run([str(w/"test")],capture_output=True,text=True);j.update(runtime_exit=t.returncode,stdout=t.stdout,stderr=t.stderr)
(r/"logs/monterey-iokit-allocator-host-tests.json").write_text(json.dumps(j,indent=2)+"\n");print(json.dumps(j,indent=2));raise SystemExit(b.returncode or j.get("runtime_exit",1))