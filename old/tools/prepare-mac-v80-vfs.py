from pathlib import Path
import shutil,re,json
r=Path("/mnt/build/ravynOS");x=r/"src/ravynos/Kernel/xnu";ref=r/"src/apple-xnu-8020.140.41-reference"
b=r/"build/monterey-mac-v80-vfs-before";b.mkdir()
files=["security/mac_policy_v80.h","security/mac_vfs.c","security/mac_framework.h","bsd/vfs/vfs_syscalls.c"]
for f in files:
 p=b/f;p.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(x/f,p)
def edit(f,a,z):
 p=x/f;s=p.read_text();assert s.count(a)==1,(f,a,s.count(a));p.write_text(s.replace(a,z))
for slot,name in [(82,"vnode_check_copyfile"),(83,"mount_check_quotactl")]:
 text=(ref/"security/mac_policy.h").read_text();m=re.search(r"typedef int mpo_"+name+r"_t\([^;]*;",text,re.S);assert m
 edit("security/mac_policy_v80.h","struct mac_policy_ops_v80 {",m[0]+"\n\nstruct mac_policy_ops_v80 {")
 edit("security/mac_policy_v80.h",f"uintptr_t unsupported_slot_{slot};",f"mpo_{name}_t *mpo_{name};")
 edit("security/mac_policy_v80.h",f"__builtin_offsetof(struct mac_policy_ops_v80, unsupported_slot_{slot})",f"__builtin_offsetof(struct mac_policy_ops_v80, mpo_{name})")
 edit("security/mac_policy_v80.h",f"\tif (modern->unsupported_slot_{slot} != 0) return ENOTSUP;\n","")
 # Extract balanced reference function.
 text=(ref/"security/mac_vfs.c").read_text();a=text.index("int\nmac_"+name+"(");i=text.index("{",a);depth=1;j=i+1
 while depth:
  depth+=(text[j]=="{")-(text[j]=="}");j+=1
 func=text[a:j]
 # This source's label accessor is direct; public object layout unchanged.
 func=func.replace("mac_vnode_label(dvp)","dvp->v_label").replace("mac_vnode_label(tvp)","tvp->v_label").replace("mac_vnode_label(fvp)","fvp->v_label")
 m=re.search(r"MAC_CHECK\("+name+r",(.*?)\);",func,re.S);assert m
 args=" ".join(m[1].split());func=func[:m.start()]+f"MAC_CHECK_V80({name}, ({args}));"+func[m.end():]
 p=x/"security/mac_vfs.c";p.write_text(p.read_text()+"\n\n"+func+"\n")
 # Prototype retains exact argument declarations.
 decl=func[:func.index("{")].replace("int\n","int ").strip()+";"
 edit("security/mac_framework.h","int     mac_mount_check_fsctl",decl+"\n\nint     mac_mount_check_fsctl")
edit("bsd/vfs/vfs_syscalls.c","\t/* copyin any data we will need for downstream code */","\n#if CONFIG_MACF\n\terror = mac_mount_check_quotactl(ctx, mp, uap->cmd, uap->uid);\n\tif (error != 0) {\n\t\tgoto mac_quota_out;\n\t}\n#endif\n\n\t/* copyin any data we will need for downstream code */")
# Only the quota implementation has this exact pair.
edit("bsd/vfs/vfs_syscalls.c","\tmount_drop(mp, 0);\n\treturn error;\n}\n#else\nint\nquotactl","\n#if CONFIG_MACF\nmac_quota_out:\n#endif\n\tmount_drop(mp, 0);\n\treturn error;\n}\n#else\nint\nquotactl")
edit("bsd/vfs/vfs_syscalls.c","\t/* This calls existing MAC hooks for open  */","\n#if CONFIG_MACF\n\terror = mac_vnode_check_copyfile(ctx, tdvp, tvp, fvp, &tond.ni_cnd,\n\t    (mode_t)uap->mode, uap->flags);\n\tif (error != 0) {\n\t\tgoto out;\n\t}\n#endif\n\n\t/* This calls existing MAC hooks for open  */")
(r/"logs/monterey-mac-v80-vfs-source.json").write_text(json.dumps({"files":files,"reference":"apple-xnu-8020.140.41","callbacks":[82,83],"native_tested":False},indent=2)+"\n")
print("Quota/copyfile hooks now gate actual syscall operations before filesystem mutation.")
