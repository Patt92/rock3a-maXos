from pathlib import Path
import json,os,subprocess,hashlib
r=Path('/mnt/build/ravynOS');w=r/'build/kqueue-probe';w.mkdir(exist_ok=True);s=r/'tools/kqueue-probe.c';b=w/'kqueue-probe'
m=json.loads((r/'logs/proc-info-extended-probe-build.json').read_text())
cmd=[str(s) if x==str(r/'tools/proc-info-extended-probe.c') else str(b) if x==str(r/'build/proc-info-extended-probe/proc-info-probe') else x for x in m['command']]
env=os.environ.copy();env['LD_LIBRARY_PATH']=str(r/'build/host/lib')+':'+str(r/'build/Toolchains/Default.xctoolchain/usr/lib')
subprocess.run(cmd,env=env,check=True);sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
(r/'logs/kqueue-probe-build.json').write_text(json.dumps({'command':cmd,'source_sha256':sha(s),'binary_sha256':sha(b),'runtime':'UNTESTED','scope':'Read-only native proc-info fd/workqueue/dynamic-kqueue snapshots with fixed caps and deadline; exit0 is completed diagnostic, not healthy queues.'},indent=2)+'\n')
print('Built',b,sha(b))
