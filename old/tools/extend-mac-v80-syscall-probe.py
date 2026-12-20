from pathlib import Path
import shutil
r=Path("/mnt/build/ravynOS");p=r/"src/ravynos/Kernel/Extensions/RavynMacPolicyProbe/RavynMacPolicyProbe.cpp";b=r/"build/mac-v80-probe-getattr-baseline";b.mkdir()
shutil.copy2(p,b/p.name);shutil.copy2(r/"tools/mac-v80-probe.c",b/"mac-v80-probe.c");shutil.copy2(r/"build/mac-v80-probe/mac-v80-probe",b/"mac-v80-probe")
s=p.read_text().replace("#include <sys/attr.h>","#include <sys/attr.h>\n#include <sys/systm.h>\n#include <libkern/OSAtomic.h>")
insert=r'''
static volatile SInt32 syscall_effects;
static int modern_mac_syscall(struct proc *p,const char *policy,int callnum) {
    if(!target(p))return 0;
    int error=(callnum==701||callnum==703)?EACCES:0;
    IOLog("RAVYN-MACV80_SYSCALL_CHECK target=%s call=%d error=%d\n",policy,callnum,error);
    return error;
}
static int legacy_policy_syscall(struct proc *p,int callnum,user_addr_t arg) {
    if(!target(p))return EPERM;
    if(callnum==701||callnum==702)OSIncrementAtomic(&syscall_effects);
    else if(callnum!=700)return ENOTSUP;
    SInt32 effects=OSAddAtomic(0,&syscall_effects);
    IOLog("RAVYN-MACV80_SYSCALL_HANDLER call=%d effects=%d\n",callnum,(int)effects);
    return copyout(&effects,arg,sizeof(effects));
}
'''
s=s.replace("bool RavynMacPolicyProbe::start(",insert+"\nbool RavynMacPolicyProbe::start(")
s=s.replace("old_ops.mpo_proc_check_signal=legacy_signal;","old_ops.mpo_proc_check_signal=legacy_signal;\n    old_ops.mpo_policy_syscall=legacy_policy_syscall;")
s=s.replace("new_ops.mpo_proc_check_signal=modern_signal;","new_ops.mpo_proc_check_signal=modern_signal;\n    new_ops.mpo_proc_check_syscall_mac=modern_mac_syscall;")
p.write_text(s)
p=r/"tools/mac-v80-probe.c";s=p.read_text().replace("#include <sys/attr.h>","#include <sys/attr.h>\n#include <sys/syscall.h>")
insert=r'''
 int effects=-1;
 errno=0;rc=(int)syscall(SYS___mac_syscall,"ravyn_v80_lab_legacy",700,&effects);error=errno;
 pass=rc==0&&effects==0;checks++;failures+=!pass;
 printf("MACV80_TEST mac_syscall_initial rc=%d errno=%d effects=%d pass=%d\n",rc,error,effects,pass);
 effects=-1;errno=0;rc=(int)syscall(SYS___mac_syscall,"ravyn_v80_lab_legacy",701,&effects);error=errno;
 pass=rc==-1&&error==EACCES&&effects==-1;checks++;failures+=!pass;
 printf("MACV80_TEST mac_syscall_deny rc=%d errno=%d effects=%d pass=%d\n",rc,error,effects,pass);
 effects=-1;errno=0;rc=(int)syscall(SYS___mac_syscall,"ravyn_v80_lab_legacy",700,&effects);error=errno;
 pass=rc==0&&effects==0;checks++;failures+=!pass;
 printf("MACV80_TEST mac_syscall_denied_no_side_effect rc=%d errno=%d effects=%d pass=%d\n",rc,error,effects,pass);
 effects=-1;errno=0;rc=(int)syscall(SYS___mac_syscall,"ravyn_v80_lab_legacy",702,&effects);error=errno;
 pass=rc==0&&effects==1;checks++;failures+=!pass;
 printf("MACV80_TEST mac_syscall_allow_effect rc=%d errno=%d effects=%d pass=%d\n",rc,error,effects,pass);
 errno=0;rc=(int)syscall(SYS___mac_syscall,"ravyn_nonexistent_policy",703,&effects);error=errno;
 pass=rc==-1&&error==EACCES;checks++;failures+=!pass;
 printf("MACV80_TEST mac_syscall_auth_before_lookup rc=%d errno=%d pass=%d\n",rc,error,pass);
'''
s=s.replace(' printf("MACV80_RESULT',insert+'\n printf("MACV80_RESULT');p.write_text(s)
s=(r/"tools/snapshot-mac-v80-signatures-kernel.py").read_text().replace("mac-v80-signatures","mac-v80-syscall")
(r/"tools/snapshot-mac-v80-syscall-kernel.py").write_text(s)
