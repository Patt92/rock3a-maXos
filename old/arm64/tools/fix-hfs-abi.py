from pathlib import Path
import shutil,subprocess
r=Path('/mnt/build/ravynOS');a=r/'arm64';p=a/'tools/build-hfs-runtime.py';s=p.read_text();s=s.replace("flags+=['-I'+str(src/'core')", "flags=flags[:1]+['-I'+str(r/'src/ravynos/Kernel/xnu/libkern'),'-I'+str(r/'src/ravynos/Kernel/xnu/iokit'),'-DCONFIG_EMBEDDED=1','-DRAVYN_HFS_BUILTIN=1']+flags[1:]\nflags+=['-I'+str(src/'core')")
s=s.replace("commands=[];objects=[]", "sources+=['hfs_encodings/hfs_encodinghint.c']\ncommands=[];objects=[]")
p.write_text(s)
p=r/'src/ravynos/Kernel/Extensions/hfs/core/hfs_vfsops.c';before=a/'build/source-before/hfs_vfsops-before-builtin.c';shutil.copy2(p,before);s=p.read_text()
for op in ['Retain','Release']:
 needle='OSKext'+op+'KextWithLoadTag(OSKextGetCurrentLoadTag());'
 assert s.count(needle)==1
 s=s.replace(needle,'\n#ifndef RAVYN_HFS_BUILTIN\n\t'+needle+'\n#endif /* Static filesystem lives for the kernel lifetime. */')
p.write_text(s);(a/'docs/arm-hfs-static-lifetime.patch').write_text(subprocess.run(['diff','-u',str(before),str(p)],capture_output=True,text=True).stdout)