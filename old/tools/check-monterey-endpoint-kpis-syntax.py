#!/usr/bin/env python3
"""Cross-target syntax checking only; shared kernel objects/headers are not changed."""
from pathlib import Path
import json,os,subprocess,shlex,hashlib
r=Path('/mnt/build/ravynOS');src=r/'src/ravynos/Kernel/xnu';obj=r/'build/obj/Kernel/xnu/RELEASE_X86_64';dest=r/'build/monterey-endpoint-kpis-check';dest.mkdir(exist_ok=True);overlay=dest/'headers';overlay.mkdir(exist_ok=True)
info=json.loads((r/'logs/monterey-endpoint-kpis-source.json').read_text())
for rel in info['files']:
    p=Path(rel)
    if p.suffix!='.h':continue
    name=Path(*p.parts[1:])
    out=overlay/name;out.parent.mkdir(parents=True,exist_ok=True);out.write_bytes((src/p).read_bytes())
base=(r/'logs/kernel-all-command.txt').read_text().splitlines();tc=r/'build/Toolchains/Default.xctoolchain'
env=os.environ.copy();env['PATH']=str(tc/'usr/bin')+':'+env['PATH'];env['LD_LIBRARY_PATH']=str(r/'build/host/lib')+':'+str(tc/'usr/lib');env['MACOSX_DEPLOYMENT_TARGET']='10.15'
cases=[('bsd','kern_proc.o'),('bsd','kern_prot.o'),('bsd','proc_info.o'),('bsd','kern_descrip.o'),('bsd','sys_pipe.o'),('osfmk','kalloc.o'),('osfmk','zalloc.o'),('iokit','IOLib.cpo'),('libkern','OSObject.cpo')];results=[]
for component,target in cases:
    cwd=obj/component/'RELEASE';stem=Path(target).stem
    args=['make','-n','-C',str(cwd),target,'SOURCE='+str(src/component)+'/']+base[5:]
    p=subprocess.run(args,env=env,text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
    (dest/(stem+'-make-dryrun.txt')).write_text(p.stdout)
    lines=[line for line in p.stdout.splitlines() if line.startswith(str(tc/'usr/bin/clang')) and (' -c ' in line or ' -c++ ' in line)]
    if p.returncode or not lines:
        results.append({'target':target,'dryrun_exit':p.returncode,'error':'missing compile line'});continue
    args=shlex.split(lines[-1]);clean=[];skip=False
    for item in args:
        if skip:skip=False;continue
        if item in ('-MF','-o'):skip=True;continue
        if item in ('-c','-MD','-MP'):continue
        clean.append(item)
    clean[1:1]=['-fsyntax-only','-I'+str(overlay),' -I'+str(src/component)]
    clean[3]=clean[3].strip()
    (dest/(stem+'-syntax-command.json')).write_text(json.dumps(clean,indent=2)+'\n')
    p=subprocess.run(clean,cwd=cwd,env=env,text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
    (dest/(stem+'-syntax.log')).write_text(p.stdout)
    results.append({'target':target,'exit':p.returncode,'diagnostics':p.stdout[-6000:]});print(target,p.returncode,flush=True)
report={'kind':'full source cross-target syntax only','passed':all(x.get('exit')==0 for x in results),'results':results,'overlay':str(overlay)}
(r/'logs/monterey-endpoint-kpis-syntax.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2));raise SystemExit(not report['passed'])
