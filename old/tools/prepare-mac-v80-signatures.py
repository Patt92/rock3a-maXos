from pathlib import Path
import re,json,shutil,hashlib
r=Path("/mnt/build/ravynOS"); x=r/"src/ravynos/Kernel/xnu"
backup=r/"build/monterey-mac-v80-signatures-before";backup.mkdir()
files=["security/mac_policy_v80.h","security/mac_internal.h","security/mac_file.c","security/mac_process.c","security/mac_system.c","security/mac_socket.c","security/mac_vfs.c","security/mac_framework.h","bsd/vfs/vfs_attrlist.c","bsd/vfs/vfs_syscalls.c","bsd/vfs/vfs_vnops.c","bsd/kern/sys_socket.c"]
for f in files:
 p=backup/f;p.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(x/f,p)
def edit(f,a,b):
 p=x/f;s=p.read_text();assert s.count(a)==1,(f,a,s.count(a));p.write_text(s.replace(a,b))
names={38:"file_check_set",84:"mount_check_fsctl",118:"system_check_sysctlbyname",157:"proc_check_debug",212:"socket_check_ioctl",259:"vnode_check_getattrlist",261:"vnode_check_ioctl",312:"vnode_check_searchfs"}
ref=(r/"src/apple-xnu-8020.140.41-reference/security/mac_policy.h").read_text()
typedefs=[]
for slot,name in names.items():
 typ="mpo_"+name+"_t"
 m=re.search(r"typedef\s+[^;{}]*?\b"+typ+r"\s*\([^;{}]*?\)\s*;",ref,re.S);assert m,typ
 typedefs.append(m[0].replace(typ,"mpo_"+name+"_v80_t"))
 edit("security/mac_policy_v80.h",f"uintptr_t unsupported_slot_{slot};",f"mpo_{name}_v80_t *mpo_{name};")
 edit("security/mac_policy_v80.h",f"__builtin_offsetof(struct mac_policy_ops_v80, unsupported_slot_{slot})",f"__builtin_offsetof(struct mac_policy_ops_v80, mpo_{name})")
 edit("security/mac_policy_v80.h",f"\tif (modern->unsupported_slot_{slot} != 0) return ENOTSUP;\n","")
edit("security/mac_policy_v80.h","struct mac_policy_ops_v80 {","struct proc_ident;\n"+"\n\n".join(typedefs)+"\n\nstruct mac_policy_ops_v80 {")
edit("security/mac_policy_v80.h"," * Only typed, unchanged callback signatures are admitted. All other nonzero"," * Typed unchanged and explicitly dispatched changed signatures are admitted.\n * All other nonzero")
macro=r'''
/* Preserve MAC_CHECK list lifetime and error precedence, but never cast a
 * changed callback to the other ABI. Missing/unrepresentable arguments deny
 * only when that policy has the corresponding hook. */
#define MAC_CHECK_ABI_ONE(check, oldargs, newargs, oldvalid, newvalid) do { \
    if (mpc->mpc_runtime_flags & MPC_RUNTIME_FLAG_RAVYN_OPS_V80) { \
        const struct mac_policy_ops_v80 *v80 = \
            (const struct mac_policy_ops_v80 *)(const void *)mpc->mpc_ops; \
        if (v80->mpo_ ## check != NULL) \
            error = mac_error_select((newvalid) ? \
                v80->mpo_ ## check newargs : EINVAL, error); \
    } else if (mpc->mpc_ops->mpo_ ## check != NULL) { \
        error = mac_error_select((oldvalid) ? \
            mpc->mpc_ops->mpo_ ## check oldargs : EINVAL, error); \
    } \
} while (0)

#define MAC_CHECK_ABI(check, oldargs, newargs, oldvalid, newvalid) do { \
    struct mac_policy_conf *mpc; \
    u_int i; \
    error = 0; \
    for (i = 0; i < mac_policy_list.staticmax; i++) { \
        mpc = mac_policy_list.entries[i].mpc; \
        if (mpc != NULL) \
            MAC_CHECK_ABI_ONE(check, oldargs, newargs, oldvalid, newvalid); \
    } \
    if (mac_policy_list_conditional_busy() != 0) { \
        for (; i <= mac_policy_list.maxindex; i++) { \
            mpc = mac_policy_list.entries[i].mpc; \
            if (mpc != NULL) \
                MAC_CHECK_ABI_ONE(check, oldargs, newargs, oldvalid, newvalid); \
        } \
        mac_policy_list_unbusy(); \
    } \
} while (0)

'''
edit("security/mac_internal.h","#define MAC_CHECK(check, args...)",""+macro+"#define MAC_CHECK(check, args...)")
edit("security/mac_file.c","MAC_CHECK(file_check_set, cred, fg, buf, buflen);","if (buflen < 0) return EINVAL;\n\tMAC_CHECK_ABI(file_check_set, (cred, fg, buf, buflen),\n\t    (cred, fg, buf, (size_t)buflen), 1, 1);")
edit("security/mac_process.c","MAC_CHECK(proc_check_debug, cred, proc);","struct proc_ident identity = proc_ident(proc);\n\tMAC_CHECK_ABI(proc_check_debug, (cred, proc), (cred, &identity), 1, 1);")
p=x/"security/mac_system.c";s=p.read_text();m=re.search(r"MAC_CHECK\(system_check_sysctlbyname,(.*?)\);",s,re.S);assert m
args=" ".join(m[1].split())
s=s[:m.start()]+f"MAC_CHECK_ABI(system_check_sysctlbyname, ({args}),\n\t    ({args.replace('namelen,','(size_t)namelen,')}), 1, 1);"+s[m.end():];p.write_text(s)
# Preserve old exported function prototypes with wrappers. Full internal call
# sites use the new entry points and validated original-width arguments.
wrappers=[
("security/mac_socket.c","mac_socket_check_ioctl","struct ucred *cred, struct socket *so, unsigned int cmd","struct ucred *cred, struct socket *so, unsigned long cmd","cred, so, cmd"),
("security/mac_vfs.c","mac_mount_check_fsctl","vfs_context_t ctx, struct mount *mp, u_int cmd","vfs_context_t ctx, struct mount *mp, u_long cmd","ctx, mp, cmd"),
("security/mac_vfs.c","mac_vnode_check_ioctl","vfs_context_t ctx, struct vnode *vp, u_int cmd","vfs_context_t ctx, struct vnode *vp, u_long cmd","ctx, vp, cmd"),
("security/mac_vfs.c","mac_vnode_check_getattrlist","vfs_context_t ctx, struct vnode *vp, struct attrlist *alist","vfs_context_t ctx, struct vnode *vp, struct attrlist *alist, uint64_t options","ctx, vp, alist, 0"),
("security/mac_vfs.c","mac_vnode_check_searchfs","vfs_context_t ctx, struct vnode *vp, struct attrlist *alist","vfs_context_t ctx, struct vnode *vp, struct attrlist *returnattrs, struct attrlist *alist","ctx, vp, NULL, alist"),
]
protos=[]
for f,name,old,new,forward in wrappers:
 p=x/f;s=p.read_text();m=re.search(r"int\n"+name+r"\([^)]*\)\n\{",s);assert m,name
 replacement=f"int\n{name}({old})\n{{\n\treturn {name}_v80({forward});\n}}\n\nint\n{name}_v80({new})\n{{"
 s=s[:m.start()]+replacement+s[m.end():];p.write_text(s)
 protos.append(f"int {name}_v80({new});")
edit("security/mac_socket.c","MAC_CHECK(socket_check_ioctl, cred,\n\t    (socket_t)so, cmd, so->so_label);","MAC_CHECK_ABI(socket_check_ioctl,\n\t    (cred, (socket_t)so, (unsigned int)cmd, so->so_label),\n\t    (cred, (socket_t)so, cmd, so->so_label), cmd <= (unsigned int)-1, 1);")
for name,args in [("mount_check_fsctl","cred, mp, mp->mnt_mntlabel"),("vnode_check_ioctl","cred, vp, vp->v_label")]:
 edit("security/mac_vfs.c",f"MAC_CHECK({name}, {args}, cmd);",f"MAC_CHECK_ABI({name}, ({args}, (u_int)cmd),\n\t    ({args}, cmd), cmd <= (u_int)-1, 1);")
edit("security/mac_vfs.c","MAC_CHECK(vnode_check_getattrlist, cred, vp, vp->v_label, alist);","MAC_CHECK_ABI(vnode_check_getattrlist, (cred, vp, vp->v_label, alist),\n\t    (cred, vp, vp->v_label, alist, options), 1, 1);")
edit("security/mac_vfs.c","MAC_CHECK(vnode_check_searchfs, cred, vp, vp->v_label, alist);","MAC_CHECK_ABI(vnode_check_searchfs, (cred, vp, vp->v_label, alist),\n\t    (cred, vp, vp->v_label, returnattrs, alist), 1, returnattrs != NULL);")
p=x/"security/mac_framework.h";s=p.read_text();anchor="int     mac_mount_check_fsctl"
assert anchor in s
s=s.replace(anchor,"/* Full-argument internal MAC ABI bridge; legacy entry points remain. */\n"+"\n".join(protos)+"\n\n"+anchor,1);p.write_text(s)
edit("bsd/vfs/vfs_attrlist.c","mac_vnode_check_getattrlist(ctx, vp, alp)","mac_vnode_check_getattrlist_v80(ctx, vp, alp, options)")
edit("bsd/vfs/vfs_syscalls.c","mac_vnode_check_searchfs(ctx, vp, &searchblock.searchattrs)","mac_vnode_check_searchfs_v80(ctx, vp, returnattrs, &searchblock.searchattrs)")
p=x/"bsd/vfs/vfs_syscalls.c";s=p.read_text();assert s.count("mac_mount_check_fsctl(ctx, vnode_mount(vp), uap->cmd)")==2;s=s.replace("mac_mount_check_fsctl(ctx, vnode_mount(vp), uap->cmd)","mac_mount_check_fsctl_v80(ctx, vnode_mount(vp), uap->cmd)");p.write_text(s)
edit("bsd/vfs/vfs_vnops.c","mac_vnode_check_ioctl(ctx, vp, com)","mac_vnode_check_ioctl_v80(ctx, vp, com)")
edit("bsd/kern/sys_socket.c","mac_socket_check_ioctl(kauth_cred_get(), so, cmd)","mac_socket_check_ioctl_v80(kauth_cred_get(), so, cmd)")
report={"stage":"typed changed-signature dispatch","callbacks":names,"backup":str(backup),"files":{f:hashlib.sha256((x/f).read_bytes()).hexdigest() for f in files},"native_tested":False}
(r/"logs/monterey-mac-v80-signatures-source.json").write_text(json.dumps(report,indent=2)+"\n")
print("Implemented eight typed dispatch paths; build and runtime acceptance pending.")
