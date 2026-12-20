"""Compile actual filter backend functions into a bounded host harness with UBSan."""
from pathlib import Path
import re,json,subprocess,hashlib
r=Path("/mnt/build/ravynOS");x=r/"src/ravynos/Kernel/xnu";out=r/"build/monterey-mach-filter-host";out.mkdir(exist_ok=True)
def function(s,name):
 m=re.search(r"(?m)^(?:static )?(?:inline )?(?:int|void|size_t|uint8_t \*|kern_return_t|boolean_t)\s*\n"+name+r"\(",s);assert m,name
 start=s.index("{",m.end());i=start;depth=0
 while i<len(s):
  if s[i]=="{":depth+=1
  elif s[i]=="}":
   depth-=1
   if depth==0:return s[m.start():i+1]+"\n"
  i+=1
 raise AssertionError(name)
t=(x/"osfmk/kern/task.c").read_text();p=(x/"bsd/kern/kern_proc.c").read_text();k=(x/"osfmk/kern/ipc_kobject.c").read_text();sw=(x/"osfmk/kern/syscall_sw.c").read_text()
names=["task_get_filter_msg_flag","task_get_mach_trap_filter_mask","task_get_mach_kobj_filter_mask","mac_task_set_mach_filter_mask","mac_task_set_kobj_filter_mask","task_copy_filter_masks","mac_task_register_filter_callbacks","mac_task_check_mach_filter","mac_task_check_kobj_filter"]
code="\n".join(function(t,n) for n in names)
code+="\n"+function(k,"ipc_kobject_set_kobjidx")
for n in ["proc_get_syscall_filter_mask_size","proc_set_syscall_filter_mask","proc_set_syscall_filter_callbacks","proc_set_syscall_filter_index"]:code+=function(p,n)
code+=function(sw,"mac_mach_trap_returns_port")
prefix=r'''
#include <assert.h>
#include <stdint.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdio.h>
#include <string.h>
#include <errno.h>
#include <pthread.h>
#define CONFIG_MACF 1
#define DEVELOPMENT 0
#define DEBUG 0
#define KERN_SUCCESS 0
#define KERN_FAILURE 5
#define KERN_NO_ACCESS 8
#define KERN_INVALID_ARGUMENT 4
#define TASK_NULL NULL
#define PROC_NULL NULL
#define SYSCALL_MASK_UNIX 0
#define SYSCALL_MASK_MACH 1
#define SYSCALL_MASK_KOBJ 2
#define SYSCALL_FILTER_CALLBACK_VERSION 1
#define os_atomic_load(p,order) __atomic_load_n(p,__ATOMIC_ACQUIRE)
#define os_atomic_store(p,v,order) __atomic_store_n(p,v,__ATOMIC_RELEASE)
typedef int boolean_t;
typedef int kern_return_t;
#define TF_FILTER_MSG 0x00008000
struct task {uint32_t t_flags;uint8_t *ravyn_mach_trap_filter_mask,*ravyn_mach_kobj_filter_mask;};
typedef struct task *task_t;
struct proc { task_t task;uint8_t *syscall_filter_mask; };
typedef struct proc *proc_t;
typedef int (*mac_task_mach_filter_cbfunc_t)(proc_t,int);
typedef int (*mac_task_kobj_filter_cbfunc_t)(proc_t,int,int);
struct syscall_filter_callbacks {int version;mac_task_mach_filter_cbfunc_t const unix_filter_cbfunc,mach_filter_cbfunc;mac_task_kobj_filter_cbfunc_t const kobj_filter_cbfunc;};
typedef struct syscall_filter_callbacks *syscall_filter_cbs_t;
struct ravyn_filter_callbacks {mac_task_mach_filter_cbfunc_t mach;mac_task_kobj_filter_cbfunc_t kobj;};
static struct ravyn_filter_callbacks mac_filter_configs[3];
static const struct ravyn_filter_callbacks *mac_filter_active;
static unsigned int mac_filter_generation;
static pthread_mutex_t mac_filter_registration_lock=PTHREAD_MUTEX_INITIALIZER;
#define lck_mtx_lock pthread_mutex_lock
#define lck_mtx_unlock pthread_mutex_unlock
const int mach_trap_count=128;
int mach_kobj_count=391,nsysent=546;
#define MAX_MIG_ENTRIES 1031
#define MIG_HASH(x) (x)
typedef struct {int num;void *routine;int size;int kobjidx;} mig_hash_t;
static mig_hash_t mig_buckets[MAX_MIG_ENTRIES];
static int mig_table_max_displ=2;
static int checks;
#define CHECK(c) do{checks++;if(!(c)){fprintf(stderr,"failed line %d: %s\n",__LINE__,#c);return 1;}}while(0)
static int mach_calls,kobj_calls,result=8,last_number,last_id,last_index;
static int mach_cb(proc_t p,int n){assert(p);mach_calls++;last_number=n;return result;}
static int kobj_cb(proc_t p,int n,int i){assert(p);kobj_calls++;last_id=n;last_index=i;return result;}
'''
main=r'''
static void reset_registration(void){memset(mac_filter_configs,0,sizeof(mac_filter_configs));mac_filter_active=NULL;mac_filter_generation=0;}
static void *registration_racer(void *unused){(void)unused;return (void *)(uintptr_t)mac_task_register_filter_callbacks(mach_cb,kobj_cb);}
int main(void){
 struct task task={.t_flags=TF_FILTER_MSG},child={0};struct proc p={&task,NULL},notask={0};
 uint8_t mach[16],kobj[49],unixmask[69];memset(mach,0xff,sizeof(mach));memset(kobj,0xff,sizeof(kobj));
 CHECK(proc_get_syscall_filter_mask_size(0)==546);CHECK(proc_get_syscall_filter_mask_size(1)==128);CHECK(proc_get_syscall_filter_mask_size(2)==391);CHECK(proc_get_syscall_filter_mask_size(3)==0);CHECK(proc_get_syscall_filter_mask_size(-1)==0);
 CHECK(proc_set_syscall_filter_mask(NULL,0,unixmask,546)==EINVAL);
 CHECK(proc_set_syscall_filter_mask(&p,99,mach,128)==EINVAL);
 CHECK(proc_set_syscall_filter_mask(&p,0,unixmask,69)==EINVAL);
 CHECK(proc_set_syscall_filter_mask(&p,0,unixmask,546)==0&&p.syscall_filter_mask==unixmask);
 CHECK(proc_set_syscall_filter_mask(&p,0,NULL,123)==0&&!p.syscall_filter_mask);
 CHECK(proc_set_syscall_filter_mask(&notask,1,mach,128)==EINVAL);CHECK(proc_set_syscall_filter_mask(&notask,2,kobj,391)==EINVAL);
 CHECK(proc_set_syscall_filter_mask(&p,1,mach,16)==EINVAL);CHECK(proc_set_syscall_filter_mask(&p,2,kobj,49)==EINVAL);
 CHECK(mac_task_check_mach_filter(&task,&p,-1)==4);CHECK(mac_task_check_mach_filter(&task,&p,128)==4);
 CHECK(mac_task_check_mach_filter(&task,&p,33)==0);CHECK(mac_task_check_kobj_filter(&task,&p,200,-1)==0);
 CHECK(proc_set_syscall_filter_mask(&p,1,mach,128)==0);CHECK(proc_set_syscall_filter_mask(&p,2,kobj,391)==0);
 CHECK(mac_task_check_mach_filter(&task,&p,33)==0&&mach_calls==0);
 CHECK(mac_task_check_kobj_filter(&task,&p,200,7)==0&&kobj_calls==0);
 mach[4]&=~2u;kobj[0]&=~128u;
 CHECK(mac_task_check_mach_filter(&task,&p,33)==8);CHECK(mac_task_check_kobj_filter(&task,&p,200,7)==8);
 CHECK(mac_task_check_kobj_filter(&task,&p,200,-1)==8);CHECK(mac_task_check_kobj_filter(&task,&p,200,391)==8);
 struct syscall_filter_callbacks wrong={2,NULL,mach_cb,kobj_cb},unsupported={1,mach_cb,NULL,NULL},empty={1,NULL,NULL,NULL},first={1,NULL,NULL,kobj_cb},both={1,NULL,mach_cb,kobj_cb},second={1,NULL,mach_cb,NULL};
 CHECK(proc_set_syscall_filter_callbacks(NULL)==EINVAL);CHECK(proc_set_syscall_filter_callbacks(&wrong)==EINVAL);CHECK(proc_set_syscall_filter_callbacks(&unsupported)==ENOTSUP);
 CHECK(proc_set_syscall_filter_callbacks(&empty)==0&&mac_filter_generation==0);
 CHECK(proc_set_syscall_filter_callbacks(&first)==0&&mac_filter_generation==1);
 const struct ravyn_filter_callbacks *first_config=mac_filter_active;
 CHECK(proc_set_syscall_filter_callbacks(&both)==EPERM&&mac_filter_generation==1&&mac_filter_active==first_config&&!first_config->mach);
 CHECK(proc_set_syscall_filter_callbacks(&second)==0&&mac_filter_generation==2);
 CHECK(first_config->kobj==kobj_cb&&!first_config->mach);
 CHECK(proc_set_syscall_filter_callbacks(&second)==EPERM);CHECK(proc_set_syscall_filter_callbacks(&empty)==0&&mac_filter_generation==2);
 CHECK(mac_task_check_mach_filter(&task,&p,33)==8&&mach_calls==1&&last_number==33);
 CHECK(mac_task_check_kobj_filter(&task,&p,200,7)==8&&kobj_calls==1&&last_id==200&&last_index==7);
 result=0;CHECK(mac_task_check_mach_filter(&task,&p,33)==0&&mach_calls==2);
 CHECK(mac_task_check_kobj_filter(&task,&p,200,7)==0&&kobj_calls==2);
 mach[4]|=2;kobj[0]|=128;
 CHECK(mac_task_check_mach_filter(&task,&p,33)==0&&mach_calls==2);CHECK(mac_task_check_kobj_filter(&task,&p,200,7)==0&&kobj_calls==2);
 task_copy_filter_masks(&child,&task);CHECK(child.ravyn_mach_trap_filter_mask==mach&&child.ravyn_mach_kobj_filter_mask==kobj);CHECK((child.t_flags&TF_FILTER_MSG)!=0);
 mach[4]&=~2u;result=8;CHECK(mac_task_check_mach_filter(&child,&p,33)==8&&mach_calls==3);
 CHECK(proc_set_syscall_filter_mask(&p,1,NULL,999)==0&&task_get_mach_trap_filter_mask(&task)==NULL);
 CHECK(proc_set_syscall_filter_mask(&p,2,NULL,999)==0&&task_get_mach_kobj_filter_mask(&task)==NULL);
 CHECK(mac_task_check_mach_filter(&task,&p,33)==0);CHECK(mac_task_check_kobj_filter(&task,&p,200,-1)==0);
 memset(mig_buckets,0,sizeof(mig_buckets));
 mig_buckets[200]=(mig_hash_t){200,(void *)1,1,-1};
 mig_buckets[201]=(mig_hash_t){1231,(void *)1,1,-1};
 CHECK(proc_set_syscall_filter_index(1,200,0)==EINVAL);CHECK(proc_set_syscall_filter_index(2,200,-1)==EINVAL);CHECK(proc_set_syscall_filter_index(2,200,391)==EINVAL);
 CHECK(proc_set_syscall_filter_index(2,200,0)==0&&mig_buckets[200].kobjidx==0);
 CHECK(proc_set_syscall_filter_index(2,1231,364)==0&&mig_buckets[201].kobjidx==364);
 CHECK(proc_set_syscall_filter_index(2,200,390)==0&&mig_buckets[200].kobjidx==390);
 CHECK(proc_set_syscall_filter_index(2,1232,1)==ENOENT);CHECK(proc_set_syscall_filter_index(2,-1,1)==ENOENT);CHECK(proc_set_syscall_filter_index(2,0x7fffffff,1)==ENOENT);
 for(int i=0;i<128;i++){int expected=i==26||i==27||i==28||i==29||i==50||i==91;CHECK(mac_mach_trap_returns_port(i)==expected);}
 for(int n=0;n<40;n++){reset_registration();pthread_t threads[8];int winners=0;for(int i=0;i<8;i++)assert(!pthread_create(&threads[i],NULL,registration_racer,NULL));for(int i=0;i<8;i++){void *ret;assert(!pthread_join(threads[i],&ret));winners+=(uintptr_t)ret==0;}CHECK(winners==1&&mac_filter_generation==1&&mac_filter_active->mach==mach_cb&&mac_filter_active->kobj==kobj_cb);}
 printf("FILTER_HOST_RESULT checks=%d failures=0\n",checks);return 0;
}
'''
src=out/"filter.c";src.write_text(prefix+code+main)
cmd=["cc","-std=c11","-O1","-g","-Wall","-Wextra","-Werror","-fsanitize=undefined","-fno-sanitize-recover=all","-pthread",str(src),"-o",str(out/"filter")]
build=subprocess.run(cmd,capture_output=True,text=True)
report={"command":cmd,"build_exit":build.returncode,"build_stdout":build.stdout,"build_stderr":build.stderr,"extracted_functions":names+["ipc_kobject_set_kobjidx","proc_get_syscall_filter_mask_size","proc_set_syscall_filter_mask","proc_set_syscall_filter_callbacks","proc_set_syscall_filter_index","mac_mach_trap_returns_port"],"source_sha256":hashlib.sha256(src.read_bytes()).hexdigest(),"limitations":["Host model for task/proc/locks/MIG table; not native concurrency or unload coverage","Native operation boundary coverage is recorded separately"]}
if build.returncode==0:
 run=subprocess.run([str(out/"filter")],capture_output=True,text=True);report.update(runtime_exit=run.returncode,stdout=run.stdout,stderr=run.stderr)
(r/"logs/monterey-mach-filter-host-tests.json").write_text(json.dumps(report,indent=2)+"\n");print(json.dumps(report,indent=2));raise SystemExit(build.returncode or report.get("runtime_exit",1))