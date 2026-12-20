from pathlib import Path
import hashlib,json,os,subprocess
r=Path('/mnt/build/ravynOS');w=r/'build/dispatch-channel-probe';w.mkdir(exist_ok=True)
s=r/'tools/dispatch-channel-probe.c';b=w/'dispatch-channel-probe';m=json.loads((r/'logs/proc-info-extended-probe-build.json').read_text())
cmd=[str(s) if x==str(r/'tools/proc-info-extended-probe.c') else str(b) if x==str(r/'build/proc-info-extended-probe/proc-info-probe') else x for x in m['command']]
env=os.environ.copy();env['LD_LIBRARY_PATH']=str(r/'build/host/lib')+':'+str(r/'build/Toolchains/Default.xctoolchain/usr/lib')
subprocess.run(cmd,env=env,check=True);sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
(r/'logs/dispatch-channel-probe-build.json').write_text(json.dumps({'command':cmd,'source_sha256':sha(s),'binary_sha256':sha(b),'spi_provenance':str(r/'logs/libdispatch-mach-spi-provenance.json'),'runtime':'UNTESTED','scope':'Actual dispatch_mach receive channels across serial/workloop queues and guarded/temporary-owner/importance receiver options; not initproc-only MPO_SERVICE_PORT.'},indent=2)+'\n')
print('Built',b,sha(b))
