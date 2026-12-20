from pathlib import Path
import hashlib,json,os,subprocess
r=Path('/mnt/build/ravynOS');w=r/'build/dispatch-mach-probe';w.mkdir(exist_ok=True)
s=r/'tools/dispatch-mach-probe.c';b=w/'dispatch-mach-probe'
m=json.loads((r/'logs/proc-info-extended-probe-build.json').read_text())
cmd=[str(s) if x==str(r/'tools/proc-info-extended-probe.c') else str(b) if x==str(r/'build/proc-info-extended-probe/proc-info-probe') else x for x in m['command']]
env=os.environ.copy();env['LD_LIBRARY_PATH']=str(r/'build/host/lib')+':'+str(r/'build/Toolchains/Default.xctoolchain/usr/lib')
subprocess.run(cmd,env=env,check=True)
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
(r/'logs/dispatch-mach-probe-build.json').write_text(json.dumps({'command':cmd,'source_sha256':sha(s),'binary_sha256':sha(b),'runtime':'UNTESTED','scope':'Eight bounded async/Mach-receive/pipe-source/launchd-style SYNC_PEEK cases across serial/workloop queues. Peek must leave payload queued for later receive; native runtime required.'},indent=2)+'\n')
print('Built',b,sha(b))
