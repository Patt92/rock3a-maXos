from pathlib import Path
import json,re,shutil
r=Path("/mnt/build/ravynOS");x=r/"src/ravynos/Kernel/xnu";ref=r/"src/apple-xnu-8020.140.41-reference"
files=["security/mac_policy_v80.h","security/mac_process.c","security/mac_mach.c","security/mac_framework.h","bsd/vm/vm_unix.c"];b=r/"build/monterey-mac-v80-taskflavor-before";b.mkdir()
for f in files:
 p=b/f;p.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(x/f,p)
def edit(f,a,z):
 p=x/f;s=p.read_text();assert s.count(a)==1,(f,a,s.count(a));p.write_text(s.replace(a,z))
edit("security/mac_policy_v80.h","struct proc_ident;","struct proc_ident;\n/* Exact unsigned-int representation of reference mach_task_flavor_t. */\ntypedef unsigned int mac_policy_task_flavor_v80_t;")
for slot,name in [(97,"proc_check_expose_task_with_flavor"),(98,"proc_check_get_task_with_flavor")]:
 s=(ref/"security/mac_policy.h").read_text();m=re.search(r"typedef int mpo_"+name+r"_t\([^;]*;",s,re.S);assert m
 typ=m[0].replace("mach_task_flavor_t","mac_policy_task_flavor_v80_t")
 edit("security/mac_policy_v80.h","struct mac_policy_ops_v80 {",typ+"\n\nstruct mac_policy_ops_v80 {")
 edit("security/mac_policy_v80.h",f"uintptr_t unsupported_slot_{slot};",f"mpo_{name}_t *mpo_{name};")
 edit("security/mac_policy_v80.h",f"__builtin_offsetof(struct mac_policy_ops_v80, unsupported_slot_{slot})",f"__builtin_offsetof(struct mac_policy_ops_v80, mpo_{name})")
 edit("security/mac_policy_v80.h",f"\tif (modern->unsupported_slot_{slot} != 0) return ENOTSUP;\n","")
edit("security/mac_framework.h","int     mac_proc_check_get_task(kauth_cred_t cred, struct proc *p);","int     mac_proc_check_get_task(kauth_cred_t cred, struct proc *p);\nint     mac_proc_check_get_task_v80(kauth_cred_t cred, struct proc *p, unsigned int flavor);")
edit("security/mac_process.c","MAC_CHECK(proc_check_get_task_name, cred, p);\n\n\treturn error;","MAC_CHECK(proc_check_get_task_name, cred, p);\n\tif (error) return error;\n\tstruct proc_ident identity = proc_ident(p);\n\tMAC_CHECK_V80(proc_check_get_task_with_flavor, (cred, &identity, TASK_FLAVOR_NAME));\n\n\treturn error;")
old="""int
mac_proc_check_get_task(struct ucred *cred, struct proc *p)
{
\tint error;

\tMAC_CHECK(proc_check_get_task, cred, p);

\treturn error;
}"""
new="""int
mac_proc_check_get_task(struct ucred *cred, struct proc *p)
{
\treturn mac_proc_check_get_task_v80(cred, p, TASK_FLAVOR_CONTROL);
}

int
mac_proc_check_get_task_v80(struct ucred *cred, struct proc *p, unsigned int flavor)
{
\tint error;

\tif (flavor > TASK_FLAVOR_NAME) return EINVAL;
\t/* Preserve existing conservative legacy CONTROL authorization for READ.
\t * Legacy registered drivers retain their original proc-pointer contract. */
\tif (flavor == TASK_FLAVOR_NAME) {
\t\tMAC_CHECK(proc_check_get_task_name, cred, p);
\t} else {
\t\tMAC_CHECK(proc_check_get_task, cred, p);
\t}
\tif (error) return error;
\tstruct proc_ident identity = proc_ident(p);
\tMAC_CHECK_V80(proc_check_get_task_with_flavor, (cred, &identity, flavor));

\treturn error;
}"""
edit("security/mac_process.c",old,new)
edit("security/mac_process.c","MAC_CHECK(proc_check_expose_task, cred, p);\n\n\treturn error;","MAC_CHECK(proc_check_expose_task, cred, p);\n\tif (error) return error;\n\tstruct proc_ident identity = proc_ident(p);\n\tMAC_CHECK_V80(proc_check_expose_task_with_flavor, (cred, &identity, TASK_FLAVOR_CONTROL));\n\n\treturn error;")
edit("security/mac_mach.c","\tMAC_CHECK(proc_check_expose_task, cred, p);","\terror = mac_proc_check_expose_task(cred, p);")
edit("bsd/vm/vm_unix.c","if (mac_proc_check_get_task(kauth_cred_get(), target)) {","if (mac_proc_check_get_task_v80(kauth_cred_get(), target, TASK_FLAVOR_READ)) {")
(r/"logs/monterey-mac-v80-taskflavor-source.json").write_text(json.dumps({"files":files,"callbacks":[97,98],"native_tested":False,"legacy_read_policy":"conservative CONTROL check retained; modern hook receives actual READ flavor"},indent=2)+"\n")
print("Task get/expose typed identity/flavor checks integrated without replacing legacy KPIs.")
