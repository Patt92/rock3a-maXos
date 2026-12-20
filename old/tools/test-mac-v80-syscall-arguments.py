from pathlib import Path
import subprocess,json,hashlib
r=Path("/mnt/build/ravynOS");x=r/"src/ravynos/Kernel/xnu";w=r/"build/mac-v80-syscall-argument-tests";w.mkdir(exist_ok=True)
code=(r/"build/mac-v80-signatures-argument-tests/test.c").read_text()
insert=r'''
static int modern_syscall_check(struct proc*p,const char*policy,int callnum){
 assert(p==&process&&strcmp(policy,"target")==0&&callnum==123);nc++;return nd;
}
static int legacy_poison(void){assert(!"old repurposed slot invoked as new hook");return 0;}
'''
code=code.replace("int main(void){",insert+"\nint main(void){")
insert=r'''
 old.mpo_pipe_label_update=legacy_poison;
 modern.mpo_proc_check_syscall_mac=modern_syscall_check;
 for(int mode=0;mode<3;mode++){
 reset(mode);MAC_CHECK_V80(proc_check_syscall_mac,(&process,"target",123));assert(error==0&&nc==1&&oc==0&&busy==1&&unbusy==1);checks++;
 reset(mode);nd=EACCES;MAC_CHECK_V80(proc_check_syscall_mac,(&process,"target",123));assert(error==EACCES&&nc==1&&oc==0);checks++;
 reset(mode);modern.mpo_proc_check_syscall_mac=0;MAC_CHECK_V80(proc_check_syscall_mac,(&process,"target",123));assert(error==0&&nc==0&&oc==0);checks++;
 modern.mpo_proc_check_syscall_mac=modern_syscall_check;
 reset(mode);mac_policy_list.entries[0].mpc=&op;mac_policy_list.entries[1].mpc=0;mac_policy_list.entries[3].mpc=0;MAC_CHECK_V80(proc_check_syscall_mac,(&process,"target",123));assert(error==0&&nc==0&&oc==0);checks++;
 reset(mode);mac_policy_list.entries[0].mpc=0;mac_policy_list.entries[1].mpc=0;mac_policy_list.entries[3].mpc=0;MAC_CHECK_V80(proc_check_syscall_mac,(&process,"target",123));assert(error==0&&nc==0&&oc==0&&busy==1&&unbusy==1);checks++;
 }
'''
code=code.replace(' printf("MAC_V80_ARGUMENT_RESULT',insert+'\n printf("MAC_V80_SYSCALL_ARGUMENT_RESULT')
p=w/"test.c";p.write_text(code)
cmd=["cc","-std=c11","-Wall","-Wextra","-Werror","-O2","-fsanitize=undefined","-I"+str(r/"build/mac-v80-signatures-argument-tests/include"),"-I"+str(x),str(p),"-o",str(w/"test")]
c=subprocess.run(cmd,capture_output=True,text=True);assert c.returncode==0,c.stderr
t=subprocess.run([str(w/"test")],capture_output=True,text=True)
j={"command":cmd,"exit_code":t.returncode,"stdout":t.stdout,"stderr":t.stderr,"source_sha256":hashlib.sha256(p.read_bytes()).hexdigest(),"scope":"extracted actual macros and error selection; modeled policy list;39 changed-signature cases plus15 modern-only check cases; no native concurrency coverage"}
(r/"logs/monterey-mac-v80-syscall-argument-tests.json").write_text(json.dumps(j,indent=2)+"\n")
print(json.dumps(j,indent=2));assert t.returncode==0
