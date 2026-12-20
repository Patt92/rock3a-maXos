from pathlib import Path
import shutil
r=Path("/mnt/build/ravynOS");x=r/"src/ravynos/Kernel/xnu"
shutil.copy2(r/"logs/kernel-all.log",r/"logs/kernel-monterey-mach-filter-attempt1.log")
p=x/"bsd/kern/kern_proc.c";s=p.read_text();needle="#include <sys/proc_internal.h>";assert s.count(needle)==1
s=s.replace(needle,needle+"\n#include <security/mac_mach_internal.h>\n#include <kern/syscall_sw.h>\n#include <kern/ipc_kobject.h>");p.write_text(s)
p=x/"osfmk/i386/bsd_i386.c";s=p.read_text();needle="#include <security/mac_mach_internal.h>";assert s.count(needle)==1;s=s.replace(needle,needle+"\n#include <sys/proc_internal.h>");p.write_text(s)
p=r/"tools/prepare-monterey-mach-filter.py";s=p.read_text(encoding="utf-8-sig")
s=s.replace('s=s.replace("#include <sys/proc.h>","#include <sys/proc.h>\\n#include <security/mac_mach_internal.h>\\n#include <kern/syscall_sw.h>\\n#include <kern/ipc_kobject.h>",1)','anchor="#include <sys/proc_internal.h>";assert s.count(anchor)==1;s=s.replace(anchor,anchor+"\\n#include <security/mac_mach_internal.h>\\n#include <kern/syscall_sw.h>\\n#include <kern/ipc_kobject.h>",1)')
s=s.replace('s=s.replace(anchor,anchor+"\\n#include <security/mac_mach_internal.h>",1)','s=s.replace(anchor,anchor+"\\n#include <security/mac_mach_internal.h>\\n#include <sys/proc_internal.h>",1)')
p.write_text(s)
