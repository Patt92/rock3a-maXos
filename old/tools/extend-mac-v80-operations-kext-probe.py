from pathlib import Path
import shutil
r=Path("/mnt/build/ravynOS");p=r/"src/ravynos/Kernel/Extensions/RavynMacPolicyProbe/RavynMacPolicyProbe.cpp"
b=r/"build/mac-v80-probe-syscall-baseline";b.mkdir()
for src in [p,r/"tools/mac-v80-probe.c",r/"build/mac-v80-probe/mac-v80-probe",r/"logs/mac-v80-probe-build.json"]:
 dst=b/(src.name if src.name!="mac-v80-probe" else "mac-v80-probe.bin");shutil.copy2(src,dst)
s=p.read_text().replace("#include <sys/attr.h>","#include <sys/attr.h>\n#include <sys/fcntl.h>")
insert=r'''
static volatile SInt32 task_gate;
static bool target_self(void){char name[32]={0};proc_name(proc_selfpid(),name,sizeof(name));return strcmp(name,"mac-v80-probe")==0;}
static int modern_quota(kauth_cred_t,struct mount *,int cmd,int id){
 if(!target_self())return 0;int error=id==424242?EACCES:0;
 IOLog("RAVYN-MACV80_QUOTA cmd=%x id=%d error=%d\n",cmd,id,error);return error;
}
static int modern_copyfile(kauth_cred_t,struct vnode *dvp,struct label *,struct vnode *tvp,struct label *tlabel,struct vnode *fvp,struct label *,struct componentname *,mode_t mode,int flags){
 if(!target_self())return 0;
 int error=(flags&CPF_OVERWRITE)?EACCES:0;
 if(!dvp||!fvp||(tvp==0&&tlabel!=0))error=EINVAL;
 IOLog("RAVYN-MACV80_COPYFILE target_present=%d mode=%o flags=%x error=%d\n",tvp!=0,(unsigned)mode,flags,error);return error;
}
static int modern_necp_open(kauth_cred_t,int flags){
 if(!target_self())return 0;int error=(flags&2)?EACCES:0;
 IOLog("RAVYN-MACV80_NECP_OPEN flags=%x error=%d\n",flags,error);return error;
}
static int modern_necp_action(kauth_cred_t,struct fileglob *fg,uint32_t action){
 if(!target_self())return 0;int error=action==1?EACCES:0;if(!fg)error=EINVAL;
 IOLog("RAVYN-MACV80_NECP_ACTION action=%u fg_valid=%d error=%d\n",action,fg!=0,error);return error;
}
static int modern_memstatus(kauth_cred_t,int32_t command,pid_t pid){
 if(!target_self())return 0;int error=command==0x7150?EACCES:0;
 IOLog("RAVYN-MACV80_MEMSTATUS command=%d pid=%d error=%d\n",command,pid,error);return error;
}
static int modern_iokit_service(kauth_cred_t,io_object_t service,unsigned int type){
 if(!target_self())return 0;
 bool is_lab=OSDynamicCast(RavynMacPolicyProbe,(OSObject *)service)!=0;
 int error=is_lab&&type==0x7150?EACCES:0;
 IOLog("RAVYN-MACV80_IOKIT_SERVICE lab=%d type=%x error=%d\n",is_lab,type,error);return error;
}
struct lab_proc_identity {uint64_t uniqueid;pid_t pid;int version;};
static_assert(sizeof(lab_proc_identity)==16,"exact pinned identity layout");
static bool identity_matches_self(struct proc_ident *ident){
 lab_proc_identity id;memcpy(&id,ident,sizeof(id));proc_t p=proc_self();
 bool ok=id.pid==proc_pid(p)&&id.uniqueid==proc_uniqueid(p)&&id.version==proc_pidversion(p);
 proc_rele(p);return ok;
}
static int modern_get_task(kauth_cred_t,struct proc_ident *ident,mac_policy_task_flavor_v80_t flavor){
 if(!target_self())return 0;
 bool valid=identity_matches_self(ident);int error=valid?0:EINVAL;
 if(valid&&flavor==1&&OSAddAtomic(0,&task_gate)==1)error=EACCES;
 IOLog("RAVYN-MACV80_GET_TASK flavor=%u identity_valid=%d error=%d\n",flavor,valid,error);return error;
}
static int modern_expose_task(kauth_cred_t,struct proc_ident *ident,mac_policy_task_flavor_v80_t flavor){
 if(!target_self())return 0;
 lab_proc_identity id;memcpy(&id,ident,sizeof(id));bool self=id.pid==proc_selfpid();
 int error=self&&OSAddAtomic(0,&task_gate)==2?EACCES:0;
 IOLog("RAVYN-MACV80_EXPOSE_TASK flavor=%u target=%d self=%d error=%d\n",flavor,id.pid,self,error);return error;
}
'''
s=s.replace("static volatile SInt32 syscall_effects;",insert+"\nstatic volatile SInt32 syscall_effects;")
s=s.replace("    if(callnum==701||callnum==702)OSIncrementAtomic(&syscall_effects);","    if(callnum>=710&&callnum<=712){OSAddAtomic(-OSAddAtomic(0,&task_gate),&task_gate);OSAddAtomic(callnum==710?1:callnum==712?2:0,&task_gate);return 0;}\n    if(callnum==701||callnum==702)OSIncrementAtomic(&syscall_effects);")
s=s.replace("    new_ops.mpo_proc_check_signal=modern_signal;","""    new_ops.mpo_proc_check_signal=modern_signal;
    new_ops.mpo_mount_check_quotactl=modern_quota;
    new_ops.mpo_vnode_check_copyfile=modern_copyfile;
    new_ops.mpo_necp_check_open=modern_necp_open;
    new_ops.mpo_necp_check_client_action=modern_necp_action;
    new_ops.mpo_proc_check_memorystatus_control=modern_memstatus;
    new_ops.mpo_iokit_check_open_service=modern_iokit_service;
    new_ops.mpo_proc_check_get_task_with_flavor=modern_get_task;
    new_ops.mpo_proc_check_expose_task_with_flavor=modern_expose_task;""")
p.write_text(s)
# Snapshot utility builders/input after successful kernel build.
s=(r/"tools/snapshot-mac-v80-syscall-kernel.py").read_text().replace("mac-v80-syscall","mac-v80-operations")
(r/"tools/snapshot-mac-v80-operations-kernel.py").write_text(s)
