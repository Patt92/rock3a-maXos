from pathlib import Path
import re,json,shutil
r=Path("/mnt/build/ravynOS");x=r/"src/ravynos/Kernel/xnu";ref=r/"src/apple-xnu-8020.140.41-reference"
b=r/"build/monterey-mac-v80-operations-before";b.mkdir()
files=["security/mac_policy_v80.h","security/mac_process.c","security/mac_iokit.c","security/mac_framework.h","bsd/net/necp_client.c","bsd/kern/kern_memorystatus.c","iokit/Kernel/IOUserClient.cpp"]
for f in files:
 p=b/f;p.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(x/f,p)
def edit(f,a,z):
 p=x/f;s=p.read_text();assert s.count(a)==1,(f,a,s.count(a));p.write_text(s.replace(a,z))
def function(file,name):
 s=(ref/file).read_text();a=s.index("int\n"+name+"(");i=s.index("{",a);j=i+1;depth=1
 while depth:depth+=(s[j]=="{")-(s[j]=="}");j+=1
 return s[a:j]
for slot,name in [(62,"necp_check_open"),(63,"necp_check_client_action"),(198,"proc_check_memorystatus_control"),(201,"iokit_check_open_service")]:
 text=(ref/"security/mac_policy.h").read_text();m=re.search(r"typedef int mpo_"+name+r"_t\([^;]*;",text,re.S);assert m
 edit("security/mac_policy_v80.h","struct mac_policy_ops_v80 {",m[0]+"\n\nstruct mac_policy_ops_v80 {")
 edit("security/mac_policy_v80.h",f"uintptr_t unsupported_slot_{slot};",f"mpo_{name}_t *mpo_{name};")
 edit("security/mac_policy_v80.h",f"__builtin_offsetof(struct mac_policy_ops_v80, unsupported_slot_{slot})",f"__builtin_offsetof(struct mac_policy_ops_v80, mpo_{name})")
 edit("security/mac_policy_v80.h",f"\tif (modern->unsupported_slot_{slot} != 0) return ENOTSUP;\n","")
 origin="security/mac_necp.c" if name.startswith("necp") else "security/mac_iokit.c" if name.startswith("iokit") else "security/mac_process.c"
 dest="security/mac_iokit.c" if name.startswith("iokit") else "security/mac_process.c"
 func=function(origin,"mac_"+name)
 m=re.search(r"MAC_CHECK\("+name+r",(.*?)\);",func,re.S);assert m
 args=" ".join(m[1].split());func=func[:m.start()]+f"MAC_CHECK_V80({name}, ({args}));"+func[m.end():]
 p=x/dest;p.write_text(p.read_text()+"\n\n/* From pinned XNU 8020.140.41 "+origin+". */\n"+func+"\n")
 decl=func[:func.index("{")].replace("int\n","int ").strip()+";"
 edit("security/mac_framework.h","int     mac_mount_check_fsctl",decl+"\n\nint     mac_mount_check_fsctl")
edit("bsd/net/necp_client.c","#include <string.h>","#include <string.h>\n#include <security/mac_framework.h>")
edit("bsd/net/necp_client.c","\terror = falloc(p, &fp, &fd, vfs_context_current());","\n#if CONFIG_MACF\n\terror = mac_necp_check_open(p, uap->flags);\n\tif (error != 0) {\n\t\tgoto done;\n\t}\n#endif\n\n\terror = falloc(p, &fp, &fd, vfs_context_current());")
edit("bsd/net/necp_client.c","necp_find_fd_data(int fd, struct necp_fd_data **fd_data)","necp_find_fd_data(int fd, struct necp_fd_data **fd_data, struct fileglob **fg)")
# Keep existing fp_lookup ownership: successful lookup stays referenced until
# caller's existing file_drop; output is borrowed only within that interval.
s=(x/"bsd/net/necp_client.c").read_text();a=s.index("necp_find_fd_data(int fd,");z=s.index("\n}\n",a)
chunk=s[a:z];assert chunk.count("done:\n\tproc_fdunlock(p);")==1
chunk=chunk.replace("done:\n\tproc_fdunlock(p);","done:\n\tif (error == 0) {\n\t\t*fg = fp->f_fglob;\n\t}\n\tproc_fdunlock(p);")
p=x/"bsd/net/necp_client.c";p.write_text(s[:a]+chunk+s[z:])
edit("bsd/net/necp_client.c","\terror = necp_find_fd_data(uap->necp_fd, &fd_data);","\tstruct fileglob *fg = NULL;\n\terror = necp_find_fd_data(uap->necp_fd, &fd_data, &fg);")
edit("bsd/net/necp_client.c","\tu_int32_t action = uap->action;\n\tswitch (action) {","\tu_int32_t action = uap->action;\n#if CONFIG_MACF\n\terror = mac_necp_check_client_action(p, fg, action);\n\tif (error != 0) {\n\t\tfile_drop(uap->necp_fd);\n\t\treturn error;\n\t}\n#endif\n\tswitch (action) {")
edit("bsd/kern/kern_memorystatus.c","#include <sys/proc.h>","#include <sys/proc.h>\n#include <security/mac_framework.h>")
# Narrow insertion to this syscall's validated command switch.
p=x/"bsd/kern/kern_memorystatus.c";s=p.read_text();a=s.index("memorystatus_control(struct proc");i=s.index("\tswitch (args->command) {",a)
s=s[:i]+"#if CONFIG_MACF\n\terror = mac_proc_check_memorystatus_control(p, args->command, args->pid);\n\tif (error != 0) {\n\t\tgoto out;\n\t}\n#endif\n\n"+s[i:];p.write_text(s)
p=x/"iokit/Kernel/IOUserClient.cpp";s=p.read_text();a=s.index("is_io_service_open_extended(");i=s.index("\tdo{",a)
s=s[:i]+"#if CONFIG_MACF\n\tif (mac_iokit_check_open_service(kauth_cred_get(), service, connect_type) != 0) {\n\t\treturn kIOReturnNotPermitted;\n\t}\n#endif\n\n"+s[i:];p.write_text(s)
exec('p=x/"bsd/kern/kern_memorystatus.c";s=p.read_text();a=s.index("memorystatus_control(struct proc");end=s.index("\\\\n/* Coalition support */",a);part=s[a:end]\nold="\\\\tdefault:\\\\n\\\\t\\\\tbreak;\\\\n\\\\t}\\\\n\\\\nout:";assert part.count(old)==1\npart=part.replace(old,"\\\\tdefault:\\\\n\\\\t\\\\terror = EINVAL;\\\\n\\\\t\\\\tbreak;\\\\n\\\\t}\\\\n\\\\nout:")\np.write_text(s[:a]+part+s[end:])\n')
(r/"logs/monterey-mac-v80-operations-source.json").write_text(json.dumps({"files":files,"callbacks":[62,63,198,201],"native_tested":False},indent=2)+"\n")
print("NECP, memorystatus and IOKit service-open checks integrated at actual operation boundaries.")
