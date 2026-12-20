from pathlib import Path
import json,re,hashlib,subprocess
r=Path("/mnt/build/ravynOS");x=r/"src/ravynos/Kernel/xnu";w=r/"build/mac-v80-operations-argument-tests";w.mkdir(exist_ok=True);stub=w/"include/security";stub.mkdir(parents=True,exist_ok=True)
old=(r/"build/mac-v80-signatures-argument-tests/include/security/mac_policy.h").read_text()
(stub/"mac_policy.h").write_text("#include <sys/types.h>\ntypedef void *io_object_t; struct componentname;\n"+old)
code=(r/"build/mac-v80-syscall-argument-tests/test.c").read_text()
# Re-extract actual current macros, avoiding stale generated prior-stage bodies.
a=code.index("#define MAC_CHECK_ABI_ONE");b=code.index("static struct mac_policy_ops old;",a)
actual=(x/"security/mac_internal.h").read_text();ma=actual.index("#define MAC_CHECK_ABI_ONE");mb=actual.index("#define MAC_CHECK(check,",ma);code=code[:a]+actual[ma:mb]+code[b:]
insert=r'''
static int quota(kauth_cred_t c,struct mount*m,int cmd,int id){assert(c==(void*)1&&m==(void*)2&&cmd==0x70000&&id==424242);nc++;return nd;}
static int copy(kauth_cred_t c,struct vnode*d,struct label*dl,struct vnode*t,struct label*tl,struct vnode*f,struct label*fl,struct componentname*n,mode_t mode,int flags){
 assert(c==(void*)1&&d==(void*)2&&dl==(void*)3&&t==0&&tl==0&&f==(void*)4&&fl==(void*)5&&n==(void*)6&&mode==0600&&flags==1);nc++;return nd;
}
static int necp_open(kauth_cred_t c,int flags){assert(c==(void*)1&&flags==2);nc++;return nd;}
static int necp_action(kauth_cred_t c,struct fileglob*f,uint32_t action){assert(c==(void*)1&&f==(void*)2&&action==0xffffffffU);nc++;return nd;}
static int memstatus(kauth_cred_t c,int32_t cmd,pid_t pid){assert(c==(void*)1&&cmd==0x7150&&pid==123);nc++;return nd;}
static int iokit(kauth_cred_t c,io_object_t o,unsigned int type){assert(c==(void*)1&&o==(void*)2&&type==0x7150);nc++;return nd;}
static int gettask(kauth_cred_t c,struct proc_ident*i,mac_policy_task_flavor_v80_t flavor){assert(c==(void*)1&&i==&identity&&flavor==1);nc++;return nd;}
static int exposetask(kauth_cred_t c,struct proc_ident*i,mac_policy_task_flavor_v80_t flavor){assert(c==(void*)1&&i==&identity&&flavor==0);nc++;return nd;}
'''
code=code.replace("int main(void){",insert+"\nint main(void){")
insert=r'''
 modern.mpo_mount_check_quotactl=quota;modern.mpo_vnode_check_copyfile=copy;
 modern.mpo_necp_check_open=necp_open;modern.mpo_necp_check_client_action=necp_action;
 modern.mpo_proc_check_memorystatus_control=memstatus;modern.mpo_iokit_check_open_service=iokit;
 modern.mpo_proc_check_get_task_with_flavor=gettask;modern.mpo_proc_check_expose_task_with_flavor=exposetask;
 for(int mode=0;mode<3;mode++){
'''
calls=[
("mount_check_quotactl","((void*)1,(void*)2,0x70000,424242)"),
("vnode_check_copyfile","((void*)1,(void*)2,(void*)3,0,0,(void*)4,(void*)5,(void*)6,0600,1)"),
("necp_check_open","((void*)1,2)"),
("necp_check_client_action","((void*)1,(void*)2,0xffffffffU)"),
("proc_check_memorystatus_control","((void*)1,0x7150,123)"),
("iokit_check_open_service","((void*)1,(void*)2,0x7150)"),
("proc_check_get_task_with_flavor","((void*)1,&identity,1)"),
("proc_check_expose_task_with_flavor","((void*)1,&identity,0)")]
for name,args in calls:
 for result in [0,"EACCES"]:
  insert+=f" reset(mode);nd={result};MAC_CHECK_V80({name},{args});assert(error==nd&&nc==1&&oc==0&&busy==1&&unbusy==1);checks++;\n"
insert+=" }\n"
code=code.replace(' printf("MAC_V80_SYSCALL_ARGUMENT_RESULT',insert+'\n printf("MAC_V80_OPERATIONS_ARGUMENT_RESULT')
p=w/"test.c";p.write_text(code)
cmd=["cc","-std=c11","-Wall","-Wextra","-Werror","-O2","-fsanitize=undefined","-I"+str(w/"include"),"-I"+str(x),str(p),"-o",str(w/"test")]
t=subprocess.run(cmd,capture_output=True,text=True);assert t.returncode==0,t.stderr
t=subprocess.run([str(w/"test")],capture_output=True,text=True)
j={"command":cmd,"exit_code":t.returncode,"stdout":t.stdout,"stderr":t.stderr,"source_sha256":hashlib.sha256(p.read_bytes()).hexdigest(),"scope":"actual current macros/error selection with exact callback typedefs; synthetic opaque objects/list lifetime; prior54 plus48 new argument/deny/allow cases, not native concurrency"}
(r/"logs/monterey-mac-v80-operations-argument-tests.json").write_text(json.dumps(j,indent=2)+"\n");print(json.dumps(j,indent=2));assert t.returncode==0
