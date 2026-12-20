from pathlib import Path
import shutil
r=Path("/mnt/build/ravynOS");x=r/"src/ravynos/Kernel/xnu"
shutil.copy2(r/"logs/kernel-all.log",r/"logs/kernel-monterey-mach-filter-attempt2.log")
p=x/"osfmk/i386/bsd_i386.c";s=p.read_text().replace("#include <sys/proc_internal.h>\n","").replace("current_proc(), call_number","(struct proc *)get_bsdtask_info(current_task()), call_number");p.write_text(s)
p=x/"bsd/kern/kern_proc.c";s=p.read_text().replace("#include <kern/syscall_sw.h>\n","").replace("#include <kern/ipc_kobject.h>\n","");p.write_text(s)
p=x/"security/mac_mach_internal.h";s=p.read_text().replace("extern int mach_kobj_count;","extern int mach_kobj_count;\nextern int mach_trap_count;\nint ipc_kobject_set_kobjidx(int, int);");p.write_text(s)
# Synchronize successful intended recipe without replaying mutations.
p=r/"tools/prepare-monterey-mach-filter.py";s=p.read_text()
s=s.replace("extern int mach_kobj_count;","extern int mach_kobj_count;\nextern int mach_trap_count;\nint ipc_kobject_set_kobjidx(int, int);")
s=s.replace(r'\n#include <kern/syscall_sw.h>\n#include <kern/ipc_kobject.h>',"")
s=s.replace(r'\n#include <security/mac_mach_internal.h>\n#include <sys/proc_internal.h>',r'\n#include <security/mac_mach_internal.h>')
s=s.replace("current_proc(), call_number","(struct proc *)get_bsdtask_info(current_task()), call_number")
p.write_text(s)
