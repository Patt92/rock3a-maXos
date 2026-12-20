from pathlib import Path
import shutil
r=Path('/mnt/build/ravynOS')
p=r/'src/ravynos/Kernel/xnu/osfmk/kern/task_ident.c'
t=p.read_text();old='ipc_kobject_set(port, IKO_NULL, IKOT_NONE);'
assert t.count(old)==1
shutil.copy2(p,r/'build/task-ident-before-port-lock-fix-20261023.c')
p.write_text(t.replace(old,'ipc_kobject_set_atomically(port, IKO_NULL, IKOT_NONE);'))
print('Last-reference cleanup now uses the locked kobject setter')
