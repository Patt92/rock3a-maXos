from pathlib import Path
import difflib,shutil
r=Path('/mnt/build/ravynOS');w=Path('/mnt/c/Users/Whoever/Documents/ravynOS');root=r/'src/ravynos/Kernel/xnu'
p=root/'libkern/libkern/c++/OSString.h';s=p.read_text();old='#include <libkern/c++/OSObject.h>';assert s.count(old)==1 and 'include <libkern/c++/OSSharedPtr.h>' not in s;p.write_text(s.replace(old,old+'\n#include <libkern/c++/OSSharedPtr.h>'))
before=r/'build/monterey-bluetooth-kpis-before-20261024';patch=''
for p in sorted(before.rglob('*')):
 if p.is_file():
  name=p.relative_to(before);patch+=''.join(difflib.unified_diff(p.read_text().splitlines(True),(root/name).read_text().splitlines(True),fromfile='a/Kernel/xnu/'+str(name),tofile='b/Kernel/xnu/'+str(name)))
for base in (r,w):(base/'patches/monterey-bluetooth-kpis-20261024.patch').write_text(patch)
