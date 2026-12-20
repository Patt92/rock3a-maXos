from pathlib import Path
import argparse,hashlib,json,os,subprocess
p=argparse.ArgumentParser();p.add_argument('--name',default='monterey-service-observer');p.add_argument('--proc-probe',type=Path);p.add_argument('--stack-probe',type=Path);p.add_argument('--query-stacks',action='store_true');p.add_argument('--logging-diagnostic',action='store_true');p.add_argument('--kqueue-probe',type=Path);p.add_argument('--extra',type=Path,action='append',default=[]);a=p.parse_args();assert Path(a.name).name==a.name
r=Path('/mnt/build/ravynOS');w=r/'build'/a.name;w.mkdir(exist_ok=True)
s=r/'tools/monterey-service-observer.c';b=w/'service-observer'
original=json.loads((r/'logs/iopol-lowspace-probe-v2-build.json').read_text())
cmd=[str(s) if p==str(r/'tools/iopol-lowspace-probe.c') else str(b) if p==str(r/'build/iopol-lowspace-probe-v2/iopol-probe') else p for p in original['command']]
env=os.environ.copy();env['LD_LIBRARY_PATH']=str(r/'build/host/lib')+':'+str(r/'build/Toolchains/Default.xctoolchain/usr/lib')
if a.stack_probe:cmd.insert(1,'-DSERVICE_STACK_DIAGNOSTIC=1')
if a.logging_diagnostic:cmd.insert(1,'-DSERVICE_LOGGING_DIAGNOSTIC=1')
if a.query_stacks:cmd.insert(1,'-DSERVICE_QUERY_STACK_DIAGNOSTIC=1')
if a.kqueue_probe:cmd.insert(1,'-DSERVICE_KQUEUE_DIAGNOSTIC=1')
subprocess.run(cmd,env=env,check=True)
raw=w/'observer.raw';vmdk=r/'images'/(a.name+'.vmdk');assert not raw.exists() and not vmdk.exists()
with raw.open('xb') as f:f.truncate(16*1024*1024)
subprocess.run(['mkfs.fat','-F','16','-n','SERVOBS',str(raw)],check=True)
files=[b,r/'build/iopol-lowspace-probe-v2/iopol-probe']
if a.proc_probe:files.append(a.proc_probe)
if a.stack_probe:files.append(a.stack_probe)
files.extend(a.extra)
if a.kqueue_probe:files.append(a.kqueue_probe)
for p in files:
 subprocess.run(['mcopy','-i',str(raw),str(p),'::/'+p.name],check=True)
subprocess.run(['qemu-img','convert','-f','raw','-O','vmdk','-o','subformat=monolithicSparse',str(raw),str(vmdk)],check=True)
subprocess.run(['qemu-img','check',str(vmdk)],check=True)
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
report={'command':cmd,'source_sha256':sha(s),'binary_sha256':sha(b),'vmdk_sha256':sha(vmdk),'payload_sha256':{p.name:sha(p) for p in files},'runtime':'UNTESTED'}
(r/'logs'/(a.name+'-build.json')).write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2))
