from pathlib import Path
import difflib,hashlib,json,shutil
r=Path('/mnt/build/ravynOS');w=Path('/mnt/c/Users/Whoever/Documents/ravynOS')
p=r/'src/ravynos/Kernel/xnu/osfmk/i386/trap.c';t=p.read_text()
assert t.count('#include <sys/proc.h>')==1
t=t.replace('#include <sys/proc.h>', '/* BSD process helpers, matching the existing osfmk boundary declarations. */\nextern int proc_selfpid(void);\nextern void proc_selfname(char *, int);')
p.write_text(t)
before=(r/'build/trap-before-user-fault-trace-20261023.c').read_text()
patch=''.join(difflib.unified_diff(before.splitlines(True),t.splitlines(True),fromfile='a/Kernel/xnu/osfmk/i386/trap.c',tofile='b/Kernel/xnu/osfmk/i386/trap.c'))
for base in [r,w]:(base/'patches/monterey-user-fault-trace-20261023.patch').write_text(patch)
for base in [r,w]:
 q=base/'logs/monterey-user-fault-trace-20261023-source.json';obj=json.loads(q.read_text());obj['patch_sha256']=hashlib.sha256(patch.encode()).hexdigest();obj['header_note']='Avoid BSD clock_t/daddr_t conflicts in osfmk using the existing extern interface convention.';q.write_text(json.dumps(obj,indent=2)+'\n')
shutil.copy2(w/'tools/repair-user-fault-trace-headers-20261023.py',r/'tools/repair-user-fault-trace-headers-20261023.py')
