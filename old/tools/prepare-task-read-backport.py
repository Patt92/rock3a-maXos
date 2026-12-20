#!/usr/bin/env python3
"""Apply the reviewed task-read patch only to its exact recorded pre-edit state.

Current staged state is a no-op. Other source states are refused; snapshots are
never overwritten. This recipe does not build the kernel or change VM state.
"""
from pathlib import Path
import hashlib, json, subprocess
r=Path(__file__).resolve().parent.parent
src=r/'src/ravynos/Kernel/xnu'
before=r/'build/task-read-backport-before'
old=json.loads((before/'manifest.json').read_text())
new=json.loads((r/'logs/task-read-source.json').read_text())['changed_sha256']
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
if all(sha(src/f)==new.get(f,h) for f,h in old.items()):
    print('Reviewed task-read subset is already staged; no edits made.')
    raise SystemExit(0)
for f,h in old.items():
    if sha(src/f)!=h or sha(before/f)!=h:
        raise SystemExit('Refusing source/backup hash mismatch: '+f)
patch=r/'patches/task-read-initial-subset.patch'
cmd=['patch','-p1','--forward','--input',str(patch)]
subprocess.run(cmd+['--dry-run'],cwd=src,check=True)
subprocess.run(cmd,cwd=src,check=True)
for f,h in new.items():
    if sha(src/f)!=h: raise SystemExit('Post-apply hash mismatch: '+f)
print('Applied task-read initial subset; build/runtime remain unverified.')
