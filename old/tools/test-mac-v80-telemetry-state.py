from pathlib import Path
import json,subprocess,hashlib
r=Path("/mnt/build/ravynOS");x=r/"src/ravynos/Kernel/xnu";w=r/"build/mac-v80-telemetry-state-tests";w.mkdir(exist_ok=True)
source=(x/"osfmk/kern/telemetry.c").read_text()
a=source.index("int\ntelemetry_macf_mark_curthread(");i=source.index("{",a);j=i+1;depth=1
while depth:depth+=(source[j]=="{")-(source[j]=="}");j+=1
marker=source[a:j]
a=source.index("\tuintptr_t frames_stack[128];");j=source.index("\tbool user64_va =",a);unwind=source[a:j]
code=r'''
#define _DEFAULT_SOURCE 1
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdlib.h>
#include <stdio.h>
#include <string.h>
#include <strings.h>
#include <errno.h>
#define CONFIG_MACF 1
#define TELEMETRY_DEFAULT_BUFFER_SIZE (16*1024)
#define VM_KERN_MEMORY_SECURITY 1
#define KERN_SUCCESS 0
typedef uintptr_t vm_offset_t;
typedef int kern_return_t;
struct task{int n;};struct thread{struct task *task;};
typedef struct thread *thread_t;
static struct task user,kernel;
static struct thread current={&user};
static struct task *kernel_task=&kernel;
static void *kernel_map;
static int telemetry_macf_mtx,locks,asts,initcalls,fail_init;
static struct {vm_offset_t buffer;uint32_t size;}telemetry_macf_buffer;
static thread_t current_thread(void){return &current;}
static void lck_mtx_lock(int*m){assert(m==&telemetry_macf_mtx&&locks==0);locks++;}
static void lck_mtx_unlock(int*m){assert(m==&telemetry_macf_mtx&&locks==1);locks--;}
static int kmem_alloc(void*map,vm_offset_t*addr,size_t size,int tag){
 (void)map;assert(locks==1&&size==16384&&tag==1);initcalls++;
 if(fail_init)return 1;*addr=(uintptr_t)malloc(size);assert(*addr);memset((void*)*addr,0xa5,size);return 0;
}
static void act_set_macf_telemetry_ast(thread_t t){assert(t==&current&&locks==0);asts++;}
''' +marker+r'''
static size_t wanted;static int walk_error,walk_error_call,walks,allocs,frees,outstanding,fail_alloc_call,last_error,error_callbacks;
static uint32_t last_count;static size_t last_capacity;
static void* kalloc(size_t n){allocs++;if(allocs==fail_alloc_call)return NULL;size_t*p=malloc(n+sizeof(size_t));assert(p);*p=n;outstanding++;return p+1;}
static void kfree(void*data,size_t n){size_t*p=(size_t*)data-1;assert(*p==n);frees++;outstanding--;free(p);}
static uint32_t backtrace_user(uintptr_t*frames,size_t cap,int*error,bool*user64,bool*truncated){
 walks++;*user64=true;*error=walks==walk_error_call?walk_error:0;
 size_t n=wanted<cap?wanted:cap;for(size_t i=0;i<n;i++)frames[i]=0x1000+i;
 if(truncated)*truncated=wanted>cap;return (uint32_t)n;
}
static void telemetry_macf_error(thread_t t,bool macf,int error){assert(t==&current);if(macf){last_error=error;error_callbacks++;}}
static void sample(bool macf){
 thread_t thread=&current;uint32_t btcount=0;
''' +unwind+r'''
 last_count=btcount;last_capacity=frame_capacity;
 if (frames_allocated) kfree(frames, frame_capacity * sizeof(*frames));
}
static void reset(void){assert(outstanding==0);wanted=0;walk_error=walk_error_call=walks=allocs=frees=outstanding=fail_alloc_call=last_error=error_callbacks=0;last_count=0;last_capacity=0;}
int main(void){
 int checks=0;
 current.task=kernel_task;assert(telemetry_macf_mark_curthread()==EINVAL&&locks==0&&asts==0&&initcalls==0);checks++;
 current.task=&user;fail_init=1;assert(telemetry_macf_mark_curthread()==ENOMEM&&locks==0&&asts==0&&telemetry_macf_buffer.buffer==0&&telemetry_macf_buffer.size==0);checks++;
 fail_init=0;assert(telemetry_macf_mark_curthread()==0&&locks==0&&asts==1&&initcalls==2&&telemetry_macf_buffer.size==16384);checks++;
 unsigned char*b=(void*)telemetry_macf_buffer.buffer;for(int i=0;i<16384;i++)assert(b[i]==0);checks++;
 assert(telemetry_macf_mark_curthread()==0&&locks==0&&asts==2&&initcalls==2);checks++;
 reset();wanted=12;sample(true);assert(last_count==12&&walks==1&&allocs==0&&error_callbacks==0);checks++;
 reset();wanted=200;sample(true);assert(last_count==200&&last_capacity==256&&walks==2&&allocs==1&&frees==1&&outstanding==0&&error_callbacks==0);checks++;
 reset();wanted=1280;sample(true);assert(last_count==1280&&walks==10&&allocs==9&&frees==9&&outstanding==0&&error_callbacks==0);checks++;
 reset();wanted=1281;sample(true);assert(last_count==0&&last_error==EOVERFLOW&&error_callbacks==1&&allocs==9&&frees==9&&outstanding==0);checks++;
 reset();wanted=200;fail_alloc_call=1;sample(true);assert(last_error==ENOMEM&&error_callbacks==1&&outstanding==0);checks++;
 reset();wanted=400;fail_alloc_call=2;sample(true);assert(last_error==ENOMEM&&error_callbacks==1&&frees==1&&outstanding==0);checks++;
 reset();wanted=200;walk_error=EFAULT;walk_error_call=1;sample(true);assert(last_error==EFAULT&&error_callbacks==1&&outstanding==0);checks++;
 reset();wanted=200;walk_error=EFAULT;walk_error_call=2;sample(true);assert(last_error==EFAULT&&error_callbacks==1&&frees==1&&outstanding==0);checks++;
 reset();wanted=200;sample(false);assert(last_count==128&&walks==1&&allocs==0&&error_callbacks==0);checks++;
 reset();wanted=200;walk_error=EFAULT;walk_error_call=1;sample(false);assert(last_count==0&&allocs==0&&error_callbacks==0);checks++;
 free((void*)telemetry_macf_buffer.buffer);
 printf("MAC_V80_TELEMETRY_STATE_RESULT checks=%d failures=0\n",checks);return 0;
}
'''
p=w/"test.c";p.write_text(code)
cmd=["cc","-std=c11","-Wall","-Wextra","-Werror","-Wno-misleading-indentation","-O2","-fsanitize=undefined",str(p),"-o",str(w/"test")]
t=subprocess.run(cmd,capture_output=True,text=True);assert t.returncode==0,t.stderr
t=subprocess.run([str(w/"test")],capture_output=True,text=True)
j={"command":cmd,"exit_code":t.returncode,"stdout":t.stdout,"stderr":t.stderr,"source_sha256":hashlib.sha256(p.read_bytes()).hexdigest(),"scope":"exact extracted lazy-initialization function and bounded stack-growth block; modeled allocation/locks/walker, not actual kernel MMU/backtrace or native concurrency"}
(r/"logs/monterey-mac-v80-telemetry-state-tests.json").write_text(json.dumps(j,indent=2)+"\n");print(json.dumps(j,indent=2));assert t.returncode==0
