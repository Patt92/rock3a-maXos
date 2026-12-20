from pathlib import Path
import shutil
r=Path("/mnt/build/ravynOS");p=r/"src/ravynos/Kernel/Extensions/RavynMacPolicyProbe/RavynMacPolicyProbe.cpp";b=r/"build/mac-v80-probe-telemetry-baseline";b.mkdir()
for src in [p,r/"tools/mac-v80-probe.c",r/"build/mac-v80-probe/mac-v80-probe"]:
 dst=b/(src.name if src.name!="mac-v80-probe" else "mac-v80-probe.bin");shutil.copy2(src,dst)
s=p.read_text()
decl=r'''
typedef int (*lab_syscall_filter_fn)(proc_t,int);
typedef int (*lab_kobject_filter_fn)(proc_t,int,int);
struct lab_syscall_filter_callbacks {
 int version;
 lab_syscall_filter_fn const unix_filter_cbfunc;
 lab_syscall_filter_fn const mach_filter_cbfunc;
 lab_kobject_filter_fn const kobj_filter_cbfunc;
};
extern int proc_set_syscall_filter_callbacks(struct lab_syscall_filter_callbacks *);
extern int proc_set_syscall_filter_index(int,int,int);
extern size_t proc_get_syscall_filter_mask_size(int);
extern int proc_set_syscall_filter_mask(proc_t,int,unsigned char *,size_t);
'''
s=s.replace("extern int mac_schedule_telemetry(void);","extern int mac_schedule_telemetry(void);\n"+decl)
insert=r'''
static_assert(sizeof(lab_syscall_filter_callbacks)==32,"pinned callback descriptor size");
static_assert(__builtin_offsetof(lab_syscall_filter_callbacks,mach_filter_cbfunc)==16,"pinned MACH callback offset");
static_assert(__builtin_offsetof(lab_syscall_filter_callbacks,kobj_filter_cbfunc)==24,"pinned KOBJ callback offset");
static unsigned char mach_filter_mask[16],kobj_filter_mask[512];
static volatile SInt32 filter_gate,filter_mach_evals,filter_kobj_evals;
static int filter_setup_checks,filter_setup_failures;
static size_t filter_mach_count,filter_kobj_count;
static void setup_check(bool ok){filter_setup_checks++;filter_setup_failures+=!ok;}
static int evaluate_mach(proc_t p,int number){
 if(!target(p))return KERN_SUCCESS;
 OSIncrementAtomic(&filter_mach_evals);int result=OSAddAtomic(0,&filter_gate)?KERN_NO_ACCESS:KERN_SUCCESS;
 IOLog("RAVYN-FILTER_MACH number=%d result=%d\n",number,result);return result;
}
static int evaluate_kobj(proc_t p,int message,int index){
 if(!target(p))return KERN_SUCCESS;
 OSIncrementAtomic(&filter_kobj_evals);int result=OSAddAtomic(0,&filter_gate)?KERN_NO_ACCESS:KERN_SUCCESS;
 IOLog("RAVYN-FILTER_KOBJ message=%d index=%d result=%d\n",message,index,result);return result;
}
static void filter_setup(void){
 filter_mach_count=proc_get_syscall_filter_mask_size(1);
 filter_kobj_count=proc_get_syscall_filter_mask_size(2);
 setup_check(filter_mach_count==128);setup_check(filter_kobj_count>0&&filter_kobj_count<=sizeof(kobj_filter_mask)*8);
 setup_check(proc_get_syscall_filter_mask_size(-1)==0);
 setup_check(proc_set_syscall_filter_callbacks(NULL)==EINVAL);
 lab_syscall_filter_callbacks badversion={99,NULL,evaluate_mach,evaluate_kobj};
 setup_check(proc_set_syscall_filter_callbacks(&badversion)==EINVAL);
 lab_syscall_filter_callbacks unsupported={1,evaluate_mach,NULL,NULL};
 setup_check(proc_set_syscall_filter_callbacks(&unsupported)==ENOTSUP);
 lab_syscall_filter_callbacks empty={1,NULL,NULL,NULL};
 setup_check(proc_set_syscall_filter_callbacks(&empty)==0);
 lab_syscall_filter_callbacks first={1,NULL,NULL,evaluate_kobj};
 setup_check(proc_set_syscall_filter_callbacks(&first)==0);
 lab_syscall_filter_callbacks partial={1,NULL,evaluate_mach,evaluate_kobj};
 setup_check(proc_set_syscall_filter_callbacks(&partial)==EPERM);
 lab_syscall_filter_callbacks second={1,NULL,evaluate_mach,NULL};
 setup_check(proc_set_syscall_filter_callbacks(&second)==0);
 setup_check(proc_set_syscall_filter_callbacks(&second)==EPERM);
 setup_check(proc_set_syscall_filter_index(0,200,7)==EINVAL);
 setup_check(proc_set_syscall_filter_index(2,200,-1)==EINVAL);
 setup_check(proc_set_syscall_filter_index(2,200,(int)filter_kobj_count)==EINVAL);
 setup_check(proc_set_syscall_filter_index(2,0x7fffffff,7)==ENOENT);
 setup_check(proc_set_syscall_filter_index(2,200,7)==0);
 memset(mach_filter_mask,0xff,sizeof(mach_filter_mask));
 mach_filter_mask[33>>3]&=~(1U<<(33&7));mach_filter_mask[29>>3]&=~(1U<<(29&7));
 memset(kobj_filter_mask,0xff,sizeof(kobj_filter_mask));kobj_filter_mask[7>>3]&=~(1U<<(7&7));
 IOLog("RAVYN-FILTER_SETUP checks=%d failures=%d mach_count=%llu kobj_count=%llu\n",filter_setup_checks,filter_setup_failures,(unsigned long long)filter_mach_count,(unsigned long long)filter_kobj_count);
}
static int filter_command(proc_t p,int callnum,user_addr_t arg){
 if(callnum==730||callnum==739){
  SInt32 results[8]={filter_setup_checks,filter_setup_failures,(SInt32)filter_mach_count,(SInt32)filter_kobj_count,OSAddAtomic(0,&filter_mach_evals),OSAddAtomic(0,&filter_kobj_evals),OSAddAtomic(0,&filter_gate),0};
  return copyout(results,arg,sizeof(results));
 }
 if(callnum==731)return proc_set_syscall_filter_mask(p,1,mach_filter_mask,filter_mach_count);
 if(callnum==732)return proc_set_syscall_filter_mask(p,1,NULL,0);
 if(callnum==733)return proc_set_syscall_filter_mask(p,2,kobj_filter_mask,filter_kobj_count);
 if(callnum==734)return proc_set_syscall_filter_mask(p,2,NULL,0);
 if(callnum==735){OSAddAtomic(1-OSAddAtomic(0,&filter_gate),&filter_gate);return 0;}
 if(callnum==736){OSAddAtomic(-OSAddAtomic(0,&filter_gate),&filter_gate);return 0;}
 if(callnum==737){kobj_filter_mask[0]|=0x80;return 0;}
 if(callnum==738){kobj_filter_mask[0]&=0x7f;return 0;}
 if(callnum==740){
  setup_check(proc_set_syscall_filter_mask(p,1,mach_filter_mask,filter_mach_count-1)==EINVAL);
  setup_check(proc_set_syscall_filter_mask(p,2,kobj_filter_mask,filter_kobj_count+1)==EINVAL);
  setup_check(proc_set_syscall_filter_mask(p,99,mach_filter_mask,filter_mach_count)==EINVAL);
  setup_check(proc_set_syscall_filter_mask(NULL,1,mach_filter_mask,filter_mach_count)==EINVAL);
  return filter_setup_failures?EINVAL:0;
 }
 if(callnum==741){mach_filter_mask[29>>3]|=1U<<(29&7);return 0;}
 return ENOTSUP;
}
'''
s=s.replace("static volatile SInt32 syscall_effects;",insert+"\nstatic volatile SInt32 syscall_effects;")
s=s.replace("    if(!target(p))return EPERM;","    if(!target(p))return EPERM;\n    if(callnum>=730&&callnum<=741)return filter_command(p,callnum,arg);")
s=s.replace("    registerService();return true;","    filter_setup();\n    registerService();return true;")
p.write_text(s)
p=r/"tools/prelink-drivers.py";shutil.copy2(p,r/"build/prelink-drivers-before-monterey-mach-filter.py");s=p.read_text()
needle='parser.add_argument("--mac-v80-probe", action="store_true", help="Include explicit version80 policy ABI lab driver and implemented registration KPI")'
assert s.count(needle)==1;s=s.replace(needle,needle+'\nparser.add_argument("--monterey-mach-filter", action="store_true", help="Expose implemented Mach/KOBJ filter registration and index KPIs")')
needle='        if info["CFBundleIdentifier"] == "com.apple.kpi.private":';assert s.count(needle)==1
s=s.replace(needle,needle+'\n            if options.monterey_mach_filter:\n                names += ["_proc_set_syscall_filter_callbacks", "_proc_set_syscall_filter_index"]')
p.write_text(s)
s=(r/"tools/snapshot-mac-v80-telemetry-kernel.py").read_text().replace("mac-v80-telemetry","monterey-mach-filter")
(r/"tools/snapshot-monterey-mach-filter-kernel.py").write_text(s)
