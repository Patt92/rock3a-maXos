from pathlib import Path
import argparse,hashlib,json,os,subprocess
p=argparse.ArgumentParser();p.add_argument('--name',default='iopol-lowspace-probe');a=p.parse_args();assert Path(a.name).name==a.name
r=Path('/mnt/build/ravynOS');w=r/'build'/a.name;w.mkdir(exist_ok=True)
s=r/'tools/iopol-lowspace-probe.c';b=w/'iopol-probe'
original=json.loads((r/'build/yaa-materialize-darwin19/build-manifest.json').read_text())
cmd=[str(s) if p==str(r/'tools/yaa-materialize.c') else str(b) if p==str(r/'build/yaa-materialize-darwin19/yaa-materialize') else p for p in original['command']]
cmd.insert(-3,'-Wno-deprecated-declarations')
env=os.environ.copy();env['LD_LIBRARY_PATH']=str(r/'build/host/lib')+':'+str(r/'build/Toolchains/Default.xctoolchain/usr/lib')
subprocess.run(cmd,env=env,check=True)
raw=w/'probe.raw';vmdk=r/'images'/(a.name+'.vmdk')
assert not raw.exists() and not vmdk.exists()
with raw.open('xb') as f:f.truncate(16*1024*1024)
subprocess.run(['mkfs.fat','-F','16','-n','IOPOLTEST',str(raw)],check=True)
subprocess.run(['mcopy','-i',str(raw),str(b),'::/iopol-probe'],check=True)
subprocess.run(['qemu-img','convert','-f','raw','-O','vmdk','-o','subformat=monolithicSparse',str(raw),str(vmdk)],check=True)
subprocess.run(['qemu-img','check',str(vmdk)],check=True)
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
report={'command':cmd,'source_sha256':sha(s),'binary_sha256':sha(b),'vmdk_sha256':sha(vmdk),'runtime':'UNTESTED'}
(r/'logs'/(a.name+'-build.json')).write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps(report,indent=2))
