from pathlib import Path
import shutil,re
r=Path("/mnt/build/ravynOS");x=r/"src/ravynos/Kernel/xnu";b=r/"build/monterey-mac-v80-syscall-before";b.mkdir()
for f in ["security/mac_policy_v80.h","security/mac_internal.h","security/mac_base.c"]:
 p=b/f;p.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(x/f,p)
def edit(f,a,z):
 p=x/f;s=p.read_text();assert s.count(a)==1,(f,a);p.write_text(s.replace(a,z))
ref=(r/"src/apple-xnu-8020.140.41-reference/security/mac_policy.h").read_text()
typ=re.search(r"typedef int mpo_proc_check_syscall_mac_t\([^;]*;",ref,re.S);assert typ
edit("security/mac_policy_v80.h","struct mac_policy_ops_v80 {",typ[0]+"\n\nstruct mac_policy_ops_v80 {")
edit("security/mac_policy_v80.h","uintptr_t unsupported_slot_113;","mpo_proc_check_syscall_mac_t *mpo_proc_check_syscall_mac;")
edit("security/mac_policy_v80.h","__builtin_offsetof(struct mac_policy_ops_v80, unsupported_slot_113)","__builtin_offsetof(struct mac_policy_ops_v80, mpo_proc_check_syscall_mac)")
edit("security/mac_policy_v80.h","\tif (modern->unsupported_slot_113 != 0) return ENOTSUP;\n","")
macro=r'''
/* Modern-only operations have no matching legacy table cell. */
#define MAC_CHECK_V80_ONE(check, args) do { \
    if (mpc->mpc_runtime_flags & MPC_RUNTIME_FLAG_RAVYN_OPS_V80) { \
        const struct mac_policy_ops_v80 *v80 = \
            (const struct mac_policy_ops_v80 *)(const void *)mpc->mpc_ops; \
        if (v80->mpo_ ## check != NULL) \
            error = mac_error_select(v80->mpo_ ## check args, error); \
    } \
} while (0)

#define MAC_CHECK_V80(check, args) do { \
    struct mac_policy_conf *mpc; \
    u_int i; \
    error = 0; \
    for (i = 0; i < mac_policy_list.staticmax; i++) { \
        mpc = mac_policy_list.entries[i].mpc; \
        if (mpc != NULL) MAC_CHECK_V80_ONE(check, args); \
    } \
    if (mac_policy_list_conditional_busy() != 0) { \
        for (; i <= mac_policy_list.maxindex; i++) { \
            mpc = mac_policy_list.entries[i].mpc; \
            if (mpc != NULL) MAC_CHECK_V80_ONE(check, args); \
        } \
        mac_policy_list_unbusy(); \
    } \
} while (0)

'''
edit("security/mac_internal.h","#define MAC_CHECK(check, args...)",macro+"#define MAC_CHECK(check, args...)")
ref=(r/"src/apple-xnu-8020.140.41-reference/security/mac_base.c").read_text()
start=ref.index("static int\nmac_proc_check_mac_syscall(");end=ref.index("\n/*\n * __mac_syscall:",start);body=ref[start:end].strip()
edit("security/mac_base.c","/*\n * __mac_syscall: Perform a MAC policy system call",body.replace("MAC_CHECK(proc_check_syscall_mac, p, target, callnum);","MAC_CHECK_V80(proc_check_syscall_mac, (p, target, callnum));")+"\n\n/*\n * __mac_syscall: Perform a MAC policy system call")
edit("security/mac_base.c","\tAUDIT_ARG(mac_string, target);\n\n\terror = ENOPOLICY;","\tAUDIT_ARG(mac_string, target);\n\n\terror = mac_proc_check_mac_syscall(p, target, uap->call);\n\tif (error) {\n\t\treturn error;\n\t}\n\n\terror = ENOPOLICY;")
print("Modern-only policy syscall authorization integrated before target lookup.")
