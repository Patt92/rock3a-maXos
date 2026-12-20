#!/usr/bin/env python3
"""Exercise actual IOUserClient cache/reserve/free code with explicit host models."""
from pathlib import Path
import argparse, hashlib, json, os, re, subprocess

root = Path('/mnt/build/ravynOS')
parser = argparse.ArgumentParser()
parser.add_argument('--source', type=Path,
    default=root/'src/ravynos/Kernel/xnu/iokit/Kernel/IOUserClient.cpp')
parser.add_argument('--negative-control', action='store_true')
options = parser.parse_args()
source = options.source.read_text()
work = root/'build/monterey-iokit-userclient-lifetime-host'
work.mkdir(exist_ok=True)

def function(name):
    pattern = r'(?m)^(?:bool|void|IOReturn)\s*\n'+re.escape(name)+r'\('
    match = re.search(pattern, source)
    assert match, name
    begin = source.index('{', match.end())
    depth = 0
    for i in range(begin, len(source)):
        if source[i] == '{':
            depth += 1
        elif source[i] == '}':
            depth -= 1
            if depth == 0:
                return source[match.start():i+1]+'\n'
    raise AssertionError(name)

begin = source.index('struct IOUCFilterTaskIdentity {\n') if 'struct IOUCFilterTaskIdentity {\n' in source else source.index('struct IOUCFilterPolicy {\n')
end = source.index('\nvoid\nIOUserClient::free()', begin)
actual = function('IOUserClient::reserve') + source[begin:end] + function('IOUserClient::free')
prefix = r'''
#include <cassert>
#include <cstdint>
#include <cstddef>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <map>
#include <mutex>
using IOReturn=int; using io_filter_policy_t=uintptr_t;
enum io_filter_type_t {io_filter_type_external_method=1,io_filter_type_external_async_method=2,io_filter_type_trap=3};
constexpr int kIOReturnSuccess=0,kIOReturnNoMemory=1,kIOReturnNotReady=2,kIOReturnUnsupported=3,kIOReturnNotPermitted=4;
struct proc {uint64_t uniqueid;int version;};
struct task {proc *process;int refs=1;bool dead=false;int owner_deaths=0;};
using task_t=task*;using proc_t=proc*;
static task_t calling_task;
static int checks,task_retains,task_releases,live_reads,invalid_reads;
static task_t current_task(){return calling_task;}
static void *get_bsdtask_info(task_t t){if(!t||t->dead){invalid_reads++;assert(false);}live_reads++;return t->process;}
static uint64_t proc_uniqueid(proc_t p){assert(p);return p->uniqueid;}
static int proc_pidversion(proc_t p){assert(p);return p->version;}
static void task_reference(task_t t){assert(t&&!t->dead);task_retains++;t->refs++;}
static void task_deallocate(task_t t){assert(t&&!t->dead);task_releases++;if(--t->refs==0){t->dead=true;t->owner_deaths++;}}
static bool fail_expansion,fail_lock,fail_node;
static int allocations,lock_count;
struct IOLock {std::mutex value;};
static IOLock *IOLockAlloc(){if(fail_lock)return nullptr;lock_count++;return new IOLock;}
static void IOLockFree(IOLock*p){assert(p);lock_count--;delete p;}
static void IOLockLock(IOLock*p){assert(p);p->value.lock();}
static void IOLockUnlock(IOLock*p){assert(p);p->value.unlock();}
static std::map<void*,size_t> blocks;
static void *host_alloc(size_t n,bool fail){if(fail)return nullptr;void*p=calloc(1,n);assert(p);blocks[p]=n;allocations++;return p;}
static void host_free(void*p,size_t n){assert(p);auto it=blocks.find(p);assert(it!=blocks.end()&&it->second==n);blocks.erase(it);allocations--;free(p);}
#define IONewZero(T,n) ((T*)host_alloc(sizeof(T)*(n),fail_expansion))
#define IODelete(p,T,n) host_free((p),sizeof(T)*(n))
static void *IOMalloc(size_t n){return host_alloc(n,fail_node);}
static void IOFree(void*p,size_t n){host_free(p,n);}
#define IOStatisticsRegisterCounter() ((void)0)
#define IOStatisticsUnregisterCounter() ((void)0)
struct IOUCFilterPolicy;
struct HostBase {void free(){}};
struct Mapping {void release(){assert(false);}};
class IOUserClient:public HostBase {
public:
 struct ExpansionData {void*iokitstatsReserved;IOLock*filterLock;IOUCFilterPolicy*filterPolicies;};
 ExpansionData *reserved=nullptr;
 IOLock *lock=nullptr;Mapping*mappings=nullptr;
 struct {void*next=nullptr;void*prev=nullptr;} owners;
 bool reserve();
 void setTerminateDefer(void*,bool){}
 io_filter_policy_t filterForTask(task_t);
 IOReturn resolveFilterForTask(task_t,uint32_t);
 IOReturn applyFilterForTask(task_t,io_filter_type_t,uint32_t);
 void free();
};
struct io_filter_callbacks {
 IOReturn(*io_filter_resolver)(task_t,IOUserClient*,uint32_t,io_filter_policy_t*);
 IOReturn(*io_filter_applier)(IOUserClient*,io_filter_policy_t,io_filter_type_t,uint32_t);
 void(*io_filter_release)(io_filter_policy_t);
};
static const io_filter_callbacks *gIOUCFilterCallbacks;
#define super HostBase
'''
tests = r'''
static uintptr_t next_policy=100;
static int resolves,releases,applies,deny,resolve_status,resolve_type;
static io_filter_type_t applied_type;
static uint32_t applied_selector;
static bool zero_policy,change_version,reenter;
static std::map<uintptr_t,bool> policies;
static IOReturn resolver(task_t t,IOUserClient*c,uint32_t type,io_filter_policy_t*out){
 resolves++;resolve_type=type;
 if(resolve_status)return resolve_status;
 if(change_version)t->process->version++;
 if(reenter){reenter=false;assert(c->resolveFilterForTask(t,type)==0);}
 if(zero_policy){*out=0;return 0;}
 *out=++next_policy;policies[*out]=true;return 0;
}
static IOReturn applier(IOUserClient*,io_filter_policy_t p,io_filter_type_t type,uint32_t selector){
 assert(policies.count(p)&&policies[p]);applies++;applied_type=type;applied_selector=selector;
 return deny?kIOReturnNotPermitted:0;
}
static void release_policy(io_filter_policy_t p){assert(policies.count(p)&&policies[p]);policies.erase(p);releases++;}
static io_filter_callbacks callbacks={resolver,applier,release_policy};
#define CHECK(v) do{checks++;if(!(v)){fprintf(stderr,"IOUC_HOST_FAIL line=%d condition=%s\n",__LINE__,#v);return 1;}}while(0)
static void clean(IOUserClient &client){client.free();client.reserved=nullptr;}
int main(){
 proc process{10,20};task owner{&process};calling_task=&owner;gIOUCFilterCallbacks=&callbacks;
 {
  IOUserClient client;CHECK(client.reserve());
  CHECK(client.resolveFilterForTask(&owner,71)==0);
  CHECK(owner.refs>=1);
  auto policy=client.filterForTask(&owner);CHECK(policy!=0);
  CHECK(client.resolveFilterForTask(&owner,99)==0);CHECK(resolves==1&&resolve_type==71);
  for(int kind=1;kind<=3;kind++){CHECK(client.applyFilterForTask(&owner,(io_filter_type_t)kind,93)==0);CHECK(applied_type==kind&&applied_selector==93);}
  deny=1;CHECK(client.applyFilterForTask(&owner,io_filter_type_trap,94)==kIOReturnNotPermitted);deny=0;
  task_deallocate(&owner);CHECK(owner.dead&&owner.owner_deaths==1);
  /* Task address is reused, with just the process generation changed. */
  owner=task{&process};process.uniqueid++;
  CHECK(client.filterForTask(&owner)==0);
  int old_applies=applies;CHECK(client.applyFilterForTask(&owner,io_filter_type_external_method,1)==0);CHECK(applies==old_applies);
  CHECK(client.resolveFilterForTask(&owner,72)==0);CHECK(client.filterForTask(&owner)!=policy);
  /* The same process execs and its task address is reused. */
  process.version++;CHECK(client.filterForTask(&owner)==0);
  CHECK(client.resolveFilterForTask(&owner,73)==0);
  task other{&process};calling_task=&other;CHECK(client.filterForTask(&other)==0);
  CHECK(client.resolveFilterForTask(&other,74)==0);
  calling_task=&owner;CHECK(client.filterForTask(&owner)!=0);
  /* A non-current task is rejected without reading any of its memory. */
  int reads=live_reads;CHECK(client.filterForTask(&other)==0);
  CHECK(client.resolveFilterForTask(&other,0)==kIOReturnNotReady);
  CHECK(client.applyFilterForTask(&other,io_filter_type_trap,0)==kIOReturnNotReady);
  CHECK(live_reads==reads);
  clean(client);CHECK(policies.empty()&&releases==4&&owner.refs==1&&other.refs==1);
 }
 {
  IOUserClient client;int calls=resolves;
  gIOUCFilterCallbacks=nullptr;
  CHECK(client.resolveFilterForTask(&owner,0)==0);CHECK(client.reserved&&client.reserved->filterLock);
  CHECK(resolves==calls&&client.applyFilterForTask(nullptr,io_filter_type_trap,0)==0);
  clean(client);
 }
 {
  IOUserClient client;gIOUCFilterCallbacks=&callbacks;
  fail_expansion=true;CHECK(client.resolveFilterForTask(&owner,0)==kIOReturnNoMemory);CHECK(client.reserved==nullptr);fail_expansion=false;
  fail_lock=true;CHECK(client.resolveFilterForTask(&owner,0)==kIOReturnNoMemory);CHECK(client.reserved==nullptr);fail_lock=false;
  clean(client);CHECK(allocations==0&&lock_count==0);
 }
 {
  IOUserClient client;CHECK(client.reserve());int calls=resolves;
  owner.process=nullptr;
  CHECK(client.filterForTask(&owner)==0);
  CHECK(client.resolveFilterForTask(&owner,0)==kIOReturnNotReady);
  CHECK(client.applyFilterForTask(&owner,io_filter_type_trap,0)==kIOReturnNotReady);
  CHECK(resolves==calls);
  gIOUCFilterCallbacks=nullptr;CHECK(client.resolveFilterForTask(&owner,0)==0);
  owner.process=&process;gIOUCFilterCallbacks=&callbacks;clean(client);
 }
 {
  IOUserClient client;CHECK(client.reserve());int released=releases;
  resolve_status=kIOReturnUnsupported;CHECK(client.resolveFilterForTask(&owner,0)==0);CHECK(client.filterForTask(&owner)==0);
  resolve_status=kIOReturnNotPermitted;CHECK(client.resolveFilterForTask(&owner,0)==kIOReturnNotPermitted);CHECK(client.filterForTask(&owner)==0);
  resolve_status=0;zero_policy=true;CHECK(client.resolveFilterForTask(&owner,0)==0);CHECK(client.filterForTask(&owner)==0);zero_policy=false;
  change_version=true;CHECK(client.resolveFilterForTask(&owner,0)==kIOReturnNotReady);CHECK(client.filterForTask(&owner)==0&&releases==released+1);change_version=false;
  fail_node=true;CHECK(client.resolveFilterForTask(&owner,0)==kIOReturnNoMemory);CHECK(client.filterForTask(&owner)==0&&releases==released+2);fail_node=false;
  reenter=true;CHECK(client.resolveFilterForTask(&owner,0)==0);
  CHECK(client.filterForTask(&owner)!=0&&policies.size()==1&&releases==released+3);
  clean(client);CHECK(releases==released+4&&policies.empty());
 }
 CHECK(task_retains==0&&task_releases==1&&invalid_reads==0);
 CHECK(blocks.empty()&&allocations==0&&lock_count==0);
 printf("IOUC_LIFETIME_HOST_RESULT checks=%d failures=0 task_retains=%d invalid_reads=%d\n",checks,task_retains,invalid_reads);
 return 0;
}
'''
variant='negative' if options.negative_control else 'current'
generated=work/(variant+'.cpp')
generated.write_text(prefix+actual+tests)
binary=work/variant
command=['clang++','-std=c++17','-g','-O1','-fsanitize=address,undefined',
         '-fno-omit-frame-pointer','-pthread',str(generated),'-o',str(binary)]
compiled=subprocess.run(command,text=True,capture_output=True)
(work/(variant+'-compile.txt')).write_text(compiled.stdout+compiled.stderr)
assert compiled.returncode==0, compiled.stderr
environment=os.environ.copy()
environment['ASAN_OPTIONS']='detect_leaks=0' if options.negative_control else 'detect_leaks=1'
run=subprocess.run([str(binary)],text=True,capture_output=True,env=environment)
(work/(variant+'-run.txt')).write_text(run.stdout+run.stderr)
passed=run.returncode!=0 and 'IOUC_HOST_FAIL' in run.stderr if options.negative_control else run.returncode==0
report={'passed':passed,'negative_control':options.negative_control,'source':str(options.source),
 'source_sha256':hashlib.sha256(source.encode()).hexdigest(),'compile':command,
 'compile_exit':compiled.returncode,'run_exit':run.returncode,'output':run.stdout+run.stderr,
 'actual_functions':['IOUserClient::reserve','IOUserClient::filterForTask','IOUserClient::resolveFilterForTask','IOUserClient::applyFilterForTask','IOUserClient::free'],
 'models':['IOLock uses host mutex','allocation failure and balance tracking',
 'task deallocation triggers owner cleanup only at zero refs, matching task.c:1782-1844',
 'current-task BSD process identity','opaque owned callback policy'],
 'limitations':['Host dependency models, not native kernel execution.',
 'Competing resolution uses deterministic resolver reentry, not a kernel race stress test.',
 'No actual driver MIG/trap dispatch, module-unload, profile or service-health acceptance.']}
(root/'logs'/('monterey-iokit-userclient-lifetime-'+variant+'-host.json')).write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps(report,indent=2))
raise SystemExit(0 if passed else 1)
