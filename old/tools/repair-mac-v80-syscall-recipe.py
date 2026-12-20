from pathlib import Path
import shutil
r=Path("/mnt/build/ravynOS");p=r/"tools/prepare-mac-v80-syscall.py"
s=p.read_text(encoding="utf-8-sig")
a='body=re.search(r"static int\\nmac_proc_check_mac_syscall\\([^}]*?MAC_CHECK\\(proc_check_syscall_mac,[^}]*?\\n}",ref,re.S);assert body'
z='start=ref.index("static int\\nmac_proc_check_mac_syscall(");end=ref.index("\\n/*\\n * __mac_syscall:",start);body=ref[start:end].strip()'
assert a in s;s=s.replace(a,z).replace('body[0].replace','body.replace');p.write_text(s)
b=r/"build/monterey-mac-v80-syscall-before"
for p in b.rglob("*"):
 if p.is_file():shutil.copy2(p,r/"src/ravynos/Kernel/xnu"/p.relative_to(b))
b.rename(r/"build/monterey-mac-v80-syscall-attempt1-before")
