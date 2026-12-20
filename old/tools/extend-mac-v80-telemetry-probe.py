from pathlib import Path
import re,shutil,json
r=Path("/mnt/build/ravynOS");p=r/"src/ravynos/Kernel/Extensions/RavynMacPolicyProbe/RavynMacPolicyProbe.cpp"
b=r/"build/mac-v80-probe-operations-baseline";b.mkdir()
for src in [p,r/"tools/mac-v80-probe.c",r/"build/mac-v80-probe/mac-v80-probe"]:
 dst=b/(src.name if src.name!="mac-v80-probe" else "mac-v80-probe.bin");shutil.copy2(src,dst)
header=(r/"src/ravynos/Kernel/xnu/osfmk/kern/debug.h").read_text()
# Exact packed wire structs; constants from the same source/header include tree.
structs=[]
for name in ["micro_snapshot","task_snapshot","thread_snapshot"]:
 m=re.search(r"struct "+name+r"\s*\{.*?\}\s*__attribute__\s*\(\(\s*packed\s*\)\)\s*;",header,re.S);assert m
 structs.append(m[0].replace("struct "+name,"struct probe_"+name))
# Obtain constants from their actual defines, not guesses.
alltext=header
for name in ["STACKSHOT_IO_NUM_PRIORITIES","STACKSHOT_MAX_THREAD_NAME_SIZE"]:
 matches=[]
 for f in [r/"src/ravynos/Kernel/xnu/osfmk/kern/debug.h",r/"src/ravynos/Kernel/xnu/osfmk/kern/kcdata.h",r/"src/ravynos/Kernel/xnu/osfmk/mach/task_info.h",r/"src/ravynos/Kernel/xnu/osfmk/kern/thread.h"]:
  matches+=re.findall(r"^#define\s+"+name+r"\s+(\d+)\b",f.read_text(),re.M)
 assert matches and len(set(matches))==1,(name,matches)
 structs.insert(0,"#define "+name+" "+matches[0])
s=p.read_text().replace("extern int proc_pidversion(proc_t);","extern int proc_pidversion(proc_t);\nextern int mac_schedule_telemetry(void);")
insert=r'''
static volatile SInt32 telemetry_callbacks,telemetry_valid,telemetry_errors,telemetry_frames;
static uint64_t telemetry_expected_unique;
static pid_t telemetry_expected_pid;
static void modern_telemetry(struct thread *,int error,const void *data,size_t length) {
 if(!target_self())return;
 OSIncrementAtomic(&telemetry_callbacks);
 bool valid=false;uint32_t frames=0;
 if(error==0&&data&&length>=sizeof(probe_micro_snapshot)+sizeof(probe_task_snapshot)){
  const unsigned char *bytes=(const unsigned char *)data;
  probe_micro_snapshot micro;probe_task_snapshot task;
  memcpy(&micro,bytes,sizeof(micro));memcpy(&task,bytes+sizeof(micro),sizeof(task));
  valid=micro.snapshot_magic==0x31c54011&&(micro.ms_flags&0x20)&&task.snapshot_magic==0xdecafbad&&task.pid==telemetry_expected_pid&&task.uniqueid==telemetry_expected_unique;
  /* Load-info word size is fixed by the sampled task's kUser64_p flag0x1. */
  size_t uuid_size=(task.ss_flags&1)?24:20;
  size_t offset=sizeof(micro)+sizeof(task)+(size_t)task.nloadinfos*uuid_size;
  if(offset<=length&&length-offset>=sizeof(probe_thread_snapshot)){
   probe_thread_snapshot thread;memcpy(&thread,bytes+offset,sizeof(thread));
   valid=valid&&thread.snapshot_magic==0xfeedface&&thread.nuser_frames>0;frames=thread.nuser_frames;
  }else valid=false;
 }
 if(valid)OSIncrementAtomic(&telemetry_valid);else OSIncrementAtomic(&telemetry_errors);
 SInt32 prior=OSAddAtomic(0,&telemetry_frames);if((SInt32)frames>prior)OSAddAtomic((SInt32)frames-prior,&telemetry_frames);
 IOLog("RAVYN-MACV80_TELEMETRY error=%d length=%llu valid=%d frames=%u\n",error,(unsigned long long)length,valid,frames);
}
'''
s=s.replace("static volatile SInt32 syscall_effects;","\n".join(structs)+"\n"+insert+"\nstatic volatile SInt32 syscall_effects;")
needle="    if(!target(p))return EPERM;"
assert s.count(needle)==1
s=s.replace(needle,needle+r'''
    if(callnum==720){telemetry_expected_unique=proc_uniqueid(p);telemetry_expected_pid=proc_pid(p);return mac_schedule_telemetry();}
    if(callnum==721){SInt32 results[4]={OSAddAtomic(0,&telemetry_callbacks),OSAddAtomic(0,&telemetry_valid),OSAddAtomic(0,&telemetry_errors),OSAddAtomic(0,&telemetry_frames)};return copyout(results,arg,sizeof(results));}
''')
s=s.replace("    new_ops.mpo_proc_check_signal=modern_signal;","    new_ops.mpo_proc_check_signal=modern_signal;\n    new_ops.mpo_thread_telemetry=modern_telemetry;")
p.write_text(s)
p=r/"tools/mac-v80-probe.c";s=p.read_text()
insert=r'''
__attribute__((noinline)) static long request_deep_telemetry(unsigned depth){
 volatile unsigned keep=depth;
 long rc=depth?request_deep_telemetry(depth-1):syscall(SYS___mac_syscall,"ravyn_v80_lab_legacy",720,(void *)0);
 __asm__ volatile("" : : "r"(keep) : "memory");return rc;
}
'''
s=s.replace("int main(void){",insert+"\nint main(void){")
insert=r'''
 int tel[4]={0};
 errno=0;rc=(int)request_deep_telemetry(0);error=errno;
 opcheck("telemetry_schedule",rc==0,rc,error,&checks,&failures);
 rc=(int)syscall(SYS___mac_syscall,"ravyn_v80_lab_legacy",721,tel);
 opcheck("telemetry_real_record",rc==0&&tel[0]>=1&&tel[1]==tel[0]&&tel[2]==0&&tel[3]>0,rc,errno,&checks,&failures);
 printf("MACV80_OBSERVE telemetry callbacks=%d valid=%d errors=%d maxframes=%d\n",tel[0],tel[1],tel[2],tel[3]);
 int before=tel[0];
 errno=0;rc=(int)request_deep_telemetry(200);error=errno;
 opcheck("telemetry_deep_schedule",rc==0,rc,error,&checks,&failures);
 rc=(int)syscall(SYS___mac_syscall,"ravyn_v80_lab_legacy",721,tel);
 opcheck("telemetry_over128_frames",rc==0&&tel[0]>before&&tel[1]==tel[0]&&tel[2]==0&&tel[3]>128,rc,errno,&checks,&failures);
 printf("MACV80_OBSERVE telemetry callbacks=%d valid=%d errors=%d maxframes=%d\n",tel[0],tel[1],tel[2],tel[3]);
'''
s=s.replace(' printf("MACV80_RESULT',insert+'\n printf("MACV80_RESULT');p.write_text(s)
p=r/"tools/build-mac-v80-operations-probe.py";s=p.read_text().replace("env=os.environ.copy();",'cmd += ["-fno-omit-frame-pointer","-fno-optimize-sibling-calls"]\nenv=os.environ.copy();')
(r/"tools/build-mac-v80-telemetry-probe.py").write_text(s)
s=(r/"tools/snapshot-mac-v80-operations-v2-kernel.py").read_text().replace("mac-v80-operations-v2","mac-v80-telemetry")
(r/"tools/snapshot-mac-v80-telemetry-kernel.py").write_text(s)
