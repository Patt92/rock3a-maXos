from pathlib import Path
import shutil
r=Path("/mnt/build/ravynOS");p=r/"tools/prepare-mac-v80-operations.py";s=p.read_text(encoding="utf-8-sig").replace('#include <sys/param.h>','#include <sys/proc.h>');p.write_text(s)
b=r/"build/monterey-mac-v80-operations-before"
for q in b.rglob("*"):
 if q.is_file():shutil.copy2(q,r/"src/ravynos/Kernel/xnu"/q.relative_to(b))
b.rename(r/"build/monterey-mac-v80-operations-attempt1-before")
