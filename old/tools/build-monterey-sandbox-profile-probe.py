from pathlib import Path
import hashlib,json,os,subprocess
r=Path('/mnt/build/ravynOS');w=r/'build/monterey-sandbox-profile-probe';w.mkdir(exist_ok=True)
s=r/'tools/monterey-sandbox-profile-probe.c';b=w/'sandbox-probe'
old=json.loads((r/'logs/proc-info-extended-probe-build.json').read_text())
cmd=[str(s) if x==str(r/'tools/proc-info-extended-probe.c') else str(b) if x==str(r/'build/proc-info-extended-probe/proc-info-probe') else x for x in old['command']]
env=os.environ.copy();env['LD_LIBRARY_PATH']=str(r/'build/host/lib')+':'+str(r/'build/Toolchains/Default.xctoolchain/usr/lib')
subprocess.run(cmd,env=env,check=True)
raw=w/'sandbox-utils.raw';vmdk=r/'images/monterey-sandbox-profile-utils.vmdk'
assert not raw.exists() and not vmdk.exists()
with raw.open('xb') as f:f.truncate(16*1024*1024)
subprocess.run(['mkfs.fat','-F','16','-n','SBPROBE',str(raw)],check=True)
subprocess.run(['mcopy','-i',str(raw),str(b),'::/sandbox-probe'],check=True)
subprocess.run(['qemu-img','convert','-f','raw','-O','vmdk','-o','subformat=monolithicSparse',str(raw),str(vmdk)],check=True)
subprocess.run(['qemu-img','check',str(vmdk)],check=True)
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
report={'command':cmd,'source_sha256':sha(s),'binary_sha256':sha(b),'vmdk_sha256':sha(vmdk),'runtime':'UNTESTED','scope':'Diagnostic only; parent exit zero means capture completed, not sandbox compatibility.'}
(r/'logs/monterey-sandbox-profile-probe-build.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2))
