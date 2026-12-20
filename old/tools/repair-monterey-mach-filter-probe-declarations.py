from pathlib import Path
import shutil
r=Path("/mnt/build/ravynOS");p=r/"src/ravynos/Kernel/Extensions/RavynMacPolicyProbe/RavynMacPolicyProbe.cpp"
s=p.read_text().replace("extern int proc_set_syscall_filter_index(int,int,int);","extern int proc_set_syscall_filter_index(int,int,int);\nextern size_t proc_get_syscall_filter_mask_size(int);\nextern int proc_set_syscall_filter_mask(proc_t,int,unsigned char *,size_t);");p.write_text(s)
shutil.copy2(r/"logs/monterey-mach-filter-kext-build.log",r/"logs/monterey-mach-filter-kext-attempt1.log")
p=r/"tools/prepare-monterey-mach-filter-probe.py";s=p.read_text(encoding="utf-8-sig").replace("extern int proc_set_syscall_filter_index(int,int,int);","extern int proc_set_syscall_filter_index(int,int,int);\nextern size_t proc_get_syscall_filter_mask_size(int);\nextern int proc_set_syscall_filter_mask(proc_t,int,unsigned char *,size_t);");p.write_text(s)
