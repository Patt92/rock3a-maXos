from pathlib import Path
import json,subprocess,os,hashlib
r=Path('/mnt/build/ravynOS'); w=r/'build/task-read-probe'; w.mkdir(exist_ok=True)
s=r/'tools/task-read-probe.c'; b=w/'task-read-probe'
old=json.loads((r/'logs/iopol-lowspace-probe-v2-build.json').read_text())
cmd=[str(s) if p==str(r/'tools/iopol-lowspace-probe.c') else str(b) if p==str(r/'build/iopol-lowspace-probe-v2/iopol-probe') else p for p in old['command']]
env=os.environ.copy(); env['LD_LIBRARY_PATH']=str(r/'build/host/lib')+':'+str(r/'build/Toolchains/Default.xctoolchain/usr/lib')
p=subprocess.run(cmd,env=env,text=True,capture_output=True)
report={'command':cmd,'exit_code':p.returncode,'stdout':p.stdout,'stderr':p.stderr,'source_sha256':hashlib.sha256(s.read_bytes()).hexdigest(),'runtime':'NOT_RUN'}
if b.exists(): report['binary_sha256']=hashlib.sha256(b.read_bytes()).hexdigest()
(r/'logs/task-read-probe-build.json').write_text(json.dumps(report,indent=2)+'\n'); print(json.dumps(report,indent=2)); raise SystemExit(p.returncode)
