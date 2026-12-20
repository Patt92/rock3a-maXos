from pathlib import Path
import hashlib,json,os,subprocess
r=Path('/mnt/build/ravynOS');w=r/'build/proc-info-extended-probe';w.mkdir(exist_ok=True)
s=r/'tools/proc-info-extended-probe.c';b=w/'proc-info-probe'
old=json.loads((r/'logs/iopol-lowspace-probe-v2-build.json').read_text())
cmd=[str(s) if p==str(r/'tools/iopol-lowspace-probe.c') else str(b) if p==str(r/'build/iopol-lowspace-probe-v2/iopol-probe') else p for p in old['command']]
env=os.environ.copy();env['LD_LIBRARY_PATH']=str(r/'build/host/lib')+':'+str(r/'build/Toolchains/Default.xctoolchain/usr/lib')
subprocess.run(cmd,env=env,check=True)
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
report={'command':cmd,'source_sha256':sha(s),'binary_sha256':sha(b),'runtime':'UNTESTED'}
(r/'logs/proc-info-extended-probe-build.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2))
