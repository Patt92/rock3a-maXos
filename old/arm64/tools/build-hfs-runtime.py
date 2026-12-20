from pathlib import Path
import json,re,subprocess
r=Path('/mnt/build/ravynOS');a=r/'arm64';src=r/'src/ravynos/Kernel/Extensions/hfs';out=a/'build/runtime/hfs';out.mkdir(parents=True,exist_ok=True)
flags=json.loads((a/'logs/pthread-build-commands.json').read_text())[0];flags=flags[:flags.index('-c')]
flags=[f for f in flags if not f.startswith(('-Dpthread_kern=','-Dcurrent_uthread=','-D__PTHREAD_EXPOSE_INTERNALS__'))]
flags=[f for f in flags if '/Libraries/Libsystem' not in f]
flags+=['-DRAVYN_HFS_BUILTIN=1']
flags+=['-I'+str(src/'core'),'-I'+str(src.parent/'IOStorageFamily'),'-I'+str(r/'src/ravynos/Kernel/xnu/EXTERNAL_HEADERS'),'-include','sys/types.h','-include','sys/disk.h','-include','sys/fcntl.h','-include','sys/attr.h','-D__APPLE_API_PRIVATE=1']
make=(src/'Makefile').read_text();section=make[make.index('SRCS ='):make.index('SLF =')];sources=re.findall(r'core/[A-Za-z0-9_]+\.(?:cpp|c)',section)
sources+=['hfs_encodings/hfs_encodinghint.c']
commands=[];objects=[]
with (a/'logs/hfs-build.log').open('w') as log:
 for i,s in enumerate(sources):
  obj=out/(Path(s).stem+'.o');f=list(flags)
  if s.endswith('.cpp'):
   f=[x for x in f if x!='-std=gnu11'];f=f[:1]+['-I'+str(r/'src/ravynos/Kernel/xnu/libkern'),'-I'+str(r/'src/ravynos/Kernel/xnu/iokit')]+['-I'+str(a/'build/xnu/EXPORT_HDRS'/h) for h in ['osfmk','bsd','libkern','pexpert','libsa','security','san']]+['-DCONFIG_EMBEDDED=1','-UMACH_KERNEL_PRIVATE']+f[1:];f+=['-UMACH_KERNEL_PRIVATE','-include',str(a/'tools/hfs-kernel-api.h'),'-std=gnu++17','-fno-exceptions','-fno-rtti']
  cmd=f+['-c',str(src/s),'-o',str(obj)];commands.append(cmd)
  rc=subprocess.run(cmd,stdout=log,stderr=subprocess.STDOUT).returncode
  if rc:
   (a/'logs/hfs-build-commands.json').write_text(json.dumps(commands,indent=2));print('HFS compile failed:',s);raise SystemExit(rc)
  objects.append(str(obj))
 subprocess.run(['llvm-ar','rcs',str(out/'libhfs_kernel.a')]+objects,stdout=log,stderr=subprocess.STDOUT,check=True)
(a/'logs/hfs-build-commands.json').write_text(json.dumps(commands,indent=2));print('Built real HFS source archive; not linked or registered yet')