from pathlib import Path
import subprocess,hashlib,json,shutil
r=Path('/mnt/build/ravynOS');w=Path('/mnt/c/Users/Whoever/Documents/ravynOS');src=r/'src/ravynos';before=r/'build/pid-for-task-name-before-20261024'
f='Kernel/xnu/osfmk/vm/vm_protos.h';p=src/f;s=p.read_text();needle='extern task_t port_name_to_task_inspect('
assert 'extern task_name_t port_name_to_task_name(' not in s and s.count(needle)==1
out=before/f;assert not out.exists();out.parent.mkdir(parents=True,exist_ok=True);out.write_bytes(p.read_bytes())
p.write_text(s.replace(needle,'extern task_name_t port_name_to_task_name(mach_port_name_t name);\n\n'+needle))
shutil.copy2(r/'logs/kernel-all.log',r/'logs/kernel-pid-for-task-initial-prototype-failure-20261024.log')
files=['Kernel/xnu/bsd/vm/vm_unix.c','Kernel/xnu/osfmk/kern/ipc_tt.c','Kernel/xnu/osfmk/kern/ipc_tt.h',f]
parts=[]
for f in files:
 result=subprocess.run(['diff','-u','--label','a/'+f,'--label','b/'+f,str(before/f),str(src/f)],capture_output=True,text=True);assert result.returncode==1;parts.append(result.stdout)
patch=''.join(parts);report=json.loads((r/'logs/monterey-pid-for-task-name-source-20261024.json').read_text())
report['files']={f:{'before_sha256':hashlib.sha256((before/f).read_bytes()).hexdigest(),'after_sha256':hashlib.sha256((src/f).read_bytes()).hexdigest()} for f in files};report['patch_sha256']=hashlib.sha256(patch.encode()).hexdigest()
report['build_note']='Initial compile needed the existing BSD-facing vm_protos.h declaration in addition to ipc_tt.h. No semantic change.'
for base in (r,w):
 (base/'patches/monterey-pid-for-task-name-20261024.patch').write_text(patch)
 (base/'logs/monterey-pid-for-task-name-source-20261024.json').write_text(json.dumps(report,indent=2)+'\n')
print('Added BSD-facing prototype and refreshed focused patch')
