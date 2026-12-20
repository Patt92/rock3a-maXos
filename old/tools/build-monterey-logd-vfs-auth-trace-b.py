#!/usr/bin/env python3
"""Build and preserve the Monterey logd VFS authorization-trace candidate."""
from pathlib import Path
from datetime import datetime, timezone
import hashlib, json, shutil, subprocess, sys, time
ROOT=Path('/mnt/build/ravynOS')
REPO=ROOT/'src/ravynos'
KERNEL=ROOT/'build/obj/Kernel/xnu/RELEASE_X86_64/kernel'
CANDIDATE=ROOT/'build/kernel-monterey-logd-vfs-auth-trace-20261022-b'
BACKUP=ROOT/'build/monterey-logd-vfs-auth-trace-artifacts-before-20261022-b'
REPORT=ROOT/'logs/monterey-logd-vfs-auth-trace-kernel-build-b.json'
DRIVER_LOG=ROOT/'logs/monterey-logd-vfs-auth-trace-kernel-build-b-driver.log'
COMMAND_FILE=ROOT/'logs/monterey-logd-vfs-auth-trace-kernel-command-b.txt'
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def changed_sources():
    names=set()
    for args in (['git','diff','--name-only','-z'],['git','diff','--cached','--name-only','-z'],['git','ls-files','--others','--exclude-standard','-z']):
        raw=subprocess.check_output(args,cwd=REPO)
        names.update(x.decode() for x in raw.split(b'\0') if x)
    return {n:sha(REPO/n) for n in sorted(names) if (REPO/n).is_file()}
assert not any(p.exists() for p in (CANDIDATE,BACKUP,REPORT,DRIVER_LOG,COMMAND_FILE))
assert KERNEL.is_file()
BACKUP.mkdir(parents=True)
for src,name in ((KERNEL,'kernel-before'),(ROOT/'logs/kernel-all.log','kernel-all-before.log'),(ROOT/'logs/kernel-all-command.txt','kernel-all-command-before.txt')):
    if src.exists(): shutil.copy2(src,BACKUP/name)
before=changed_sources()
command=[sys.executable,str(ROOT/'tools/build-kernel.py'),'all']
report={'status':'BUILD RUNNING','started_utc':datetime.now(timezone.utc).isoformat(),'command':command,'candidate':str(CANDIDATE),'backup':str(BACKUP),'source_hashes_before':before}
REPORT.write_text(json.dumps(report,indent=2)+'\n')
COMMAND_FILE.write_text('\n'.join(command)+'\n')
started=time.monotonic()
with DRIVER_LOG.open('w') as log: result=subprocess.run(command,cwd=ROOT,stdout=log,stderr=subprocess.STDOUT)
report['build_exit']=result.returncode
report['elapsed_seconds']=round(time.monotonic()-started,3)
after=changed_sources()
report['source_hashes_after']=after
report['all_changed_sources_stable']=before==after
for src,dst in ((ROOT/'logs/kernel-all.log',ROOT/'logs/monterey-logd-vfs-auth-trace-kernel-build-b.log'),(ROOT/'logs/kernel-all-command.txt',ROOT/'logs/monterey-logd-vfs-auth-trace-kernel-build-command-b-full.txt')):
    if src.exists(): shutil.copy2(src,dst)
if result.returncode==0:
    shutil.copy2(KERNEL,CANDIDATE)
    nm=subprocess.check_output(['llvm-nm','--defined-only',str(CANDIDATE)],text=True)
    symbol_file=ROOT/'logs/monterey-logd-vfs-auth-trace-kernel-symbols-b.txt'
    symbol_file.write_text(nm)
    report['vfs_authorize_symbols_present']='_vn_authorize_mkdir' in nm and '_vnode_authorize' in nm
    report['candidate_bytes']=CANDIDATE.stat().st_size
    report['candidate_sha256']=sha(CANDIDATE)
    report['symbols_sha256']=sha(symbol_file)
else:
    report['sysctl_handler_symbol_present']=False
report['status']=('BUILD PASS; VFS authorization symbols present; VM runtime pending' if result.returncode==0 and report['all_changed_sources_stable'] and report['vfs_authorize_symbols_present'] else 'BUILD FAILED OR SOURCE CHANGED; inspect logs')
REPORT.write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps({k:report[k] for k in ('status','build_exit','elapsed_seconds','candidate','candidate_sha256','all_changed_sources_stable','vfs_authorize_symbols_present') if k in report},indent=2))
if result.returncode: raise SystemExit(result.returncode)
