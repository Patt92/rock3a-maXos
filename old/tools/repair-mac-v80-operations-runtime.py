from pathlib import Path
import shutil
r=Path("/mnt/build/ravynOS");x=r/"src/ravynos/Kernel/xnu";p=x/"bsd/kern/kern_memorystatus.c"
s=p.read_text();a=s.index("memorystatus_control(struct proc");end=s.index("\n/* Coalition support */",a);part=s[a:end]
old="\tdefault:\n\t\tbreak;\n\t}\n\nout:";assert part.count(old)==1
part=part.replace(old,"\tdefault:\n\t\terror = EINVAL;\n\t\tbreak;\n\t}\n\nout:")
p.write_text(s[:a]+part+s[end:])
p=r/"tools/mac-v80-probe.c";shutil.copy2(p,r/"build/mac-v80-probe-syscall-baseline/mac-v80-operations-user-v1.c")
s=p.read_text().replace('"/private/tmp/ravyn-v80-ops-%d"','"/cores/ravyn-v80-ops-%d"')
s=s.replace('errno=0;rc=(int)syscall(SYS_copyfile,from,to,0600,CPF_OVERWRITE);','opcheck("copyfile_fixture_setup",file_is(from,"source")&&file_is(to,"keep"),0,errno,&checks,&failures);\n errno=0;rc=(int)syscall(SYS_copyfile,from,to,0600,CPF_OVERWRITE);')
p.write_text(s)
s=(r/"tools/snapshot-mac-v80-operations-kernel.py").read_text().replace("mac-v80-operations","mac-v80-operations-v2")
(r/"tools/snapshot-mac-v80-operations-v2-kernel.py").write_text(s)
