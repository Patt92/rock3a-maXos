#!/usr/bin/env python3
"""Rebuild this coordinated IOUserClient repair without replacing saved candidates."""
from pathlib import Path
import hashlib, json, shutil, subprocess, time
root=Path('/mnt/build/ravynOS')
repo=root/'src/ravynos'
before=root/'build/monterey-iokit-userclient-lifetime-artifacts-before'
before.mkdir(exist_ok=False)
kernel=root/'build/obj/Kernel/xnu/RELEASE_X86_64/kernel'
for path in (kernel,root/'logs/kernel-all.log',root/'logs/kernel-all-command.txt'):
    if path.exists():
        shutil.copy2(path,before/path.name)
source=repo/'Kernel/xnu/iokit/Kernel/IOUserClient.cpp'
header=repo/'Kernel/xnu/iokit/IOKit/IOUserClient.h'
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
prepared=json.loads((root/'logs/monterey-iokit-userclient-lifetime-prepare.json').read_text())
assert sha(source)==prepared['after_sha256']
changed=subprocess.check_output(['git','diff','--name-only'],cwd=repo,text=True).splitlines()
source_paths=sorted(set([source,header]+[repo/p for p in changed if (repo/p).is_file()]))
hashes={str(p.relative_to(repo)):sha(p) for p in source_paths}
report={'status':'BUILD RUNNING','native_runtime':'UNTESTED',
        'command':['python3','tools/build-kernel.py','all'],
        'source_before':hashes,'artifacts':{}}
report_path=root/'logs/monterey-iokit-userclient-lifetime-build.json'
report_path.write_text(json.dumps(report,indent=2)+'\n')
started=time.monotonic()
with (root/'logs/monterey-iokit-userclient-lifetime-build-driver.log').open('w') as log:
    result=subprocess.run(report['command'],cwd=root,stdout=log,stderr=subprocess.STDOUT)
report['exit']=result.returncode
report['elapsed_seconds']=round(time.monotonic()-started,3)
report['source_after']={str(p.relative_to(repo)):sha(p) for p in source_paths}
report['all_changed_sources_stable']=report['source_before']==report['source_after']
for source_log,name in ((root/'logs/kernel-all.log','logs/kernel-monterey-iokit-userclient-lifetime.log'),
                        (root/'logs/kernel-all-command.txt','logs/kernel-monterey-iokit-userclient-lifetime-command.txt')):
    if source_log.exists():
        target=root/name;shutil.copy2(source_log,target)
        report['artifacts'][name]={'size':target.stat().st_size,'sha256':sha(target)}
if result.returncode==0:
    target=root/'build/kernel-monterey-iokit-userclient-lifetime'
    assert not target.exists()
    shutil.copy2(kernel,target)
    report['artifacts'][str(target.relative_to(root))]={'size':target.stat().st_size,'sha256':sha(target)}
    symbols=subprocess.check_output(['llvm-nm','--defined-only',str(target)],text=True)
    name='logs/kernel-monterey-iokit-userclient-lifetime-symbols.txt'
    (root/name).write_text(symbols)
    report['artifacts'][name]={'size':(root/name).stat().st_size,'sha256':sha(root/name)}
    assert '__ZN12IOUserClient23registerFilterCallbacksEPK19io_filter_callbacksm' in symbols
report['status']='BUILD PASS; native runtime untested' if result.returncode==0 and report['all_changed_sources_stable'] else 'BUILD FAILED OR SOURCES CHANGED'
report_path.write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps(report,indent=2),flush=True)
raise SystemExit(0 if report['status'].startswith('BUILD PASS') else 1)
