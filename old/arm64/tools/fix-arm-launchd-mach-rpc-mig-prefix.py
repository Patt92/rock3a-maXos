#!/usr/bin/env python3
from pathlib import Path
import shutil,subprocess,hashlib,json
r=Path('/mnt/build/ravynOS'); x=r/'src/ravynos/Kernel/xnu'
task=x/'osfmk/mach/task.defs'
anchor='#include <mach_debug/mach_debug_types.defs>\n'
block='''#include <mach_debug/mach_debug_types.defs>\n\n#if !KERNEL && !LIBSYSCALL_INTERFACE\n#define PREFIX(NAME) _kernelrpc_ ## NAME\n#else\n#define PREFIX(NAME) NAME\n#endif\n'''
data=task.read_text()
assert data.count(anchor)==1
if 'define PREFIX(NAME)' not in data:
    task.write_text(data.replace(anchor,block,1))
backup=r/'arm64/build/source-before/arm-launchd-mach-rpc'
files={
 'osfmk/mach/task.defs':task,
 'osfmk/mach/mach_vm.defs':x/'osfmk/mach/mach_vm.defs',
 'osfmk/vm/vm_user.c':x/'osfmk/vm/vm_user.c',
 'osfmk/kern/ipc_tt.c':x/'osfmk/kern/ipc_tt.c',
}
parts=[]
for rel,path in files.items():
    d=subprocess.run(['diff','-u','--label','a/'+rel,str(backup/Path(rel).name),'--label','b/'+rel,str(path)],text=True,capture_output=True)
    if d.returncode not in (0,1): raise RuntimeError(d.stderr)
    parts.append(d.stdout)
patch=r/'arm64/docs/arm-launchd-mach-rpc.patch';patch.write_text(''.join(parts))
meta_path=r/'arm64/logs/arm-launchd-mach-rpc-source.json';meta=json.loads(meta_path.read_text())
meta['files']={rel:{'sha256':hashlib.sha256(path.read_bytes()).hexdigest()} for rel,path in files.items()}
meta['patch_sha256']=hashlib.sha256(patch.read_bytes()).hexdigest()
meta['compatibility_macro']='Backported Big Sur PREFIX macro required by task.defs MIG name generation'
meta_path.write_text(json.dumps(meta,indent=2)+'\n')
print('Updated task.defs MIG prefix; patch sha256',meta['patch_sha256'])
