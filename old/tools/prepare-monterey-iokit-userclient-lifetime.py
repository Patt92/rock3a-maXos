#!/usr/bin/env python3
"""Apply the reviewed lifetime delta after the original IOUserClient filter recipe."""
from pathlib import Path
import hashlib, json, subprocess
root=Path(__file__).resolve().parent.parent
report=json.loads((root/'logs/monterey-iokit-userclient-lifetime-prepare.json').read_text())
source=root/report['file']
digest=lambda:hashlib.sha256(source.read_bytes()).hexdigest()
if digest()==report['after_sha256']:
    print('IOUserClient lifetime repair already matches the prepared source')
else:
    assert digest()==report['before_sha256'], 'Unexpected IOUserClient source; inspect before applying'
    patch=root/report['patch']
    subprocess.run(['git','apply','--check',str(patch)],cwd=root/'src/ravynos',check=True)
    subprocess.run(['git','apply',str(patch)],cwd=root/'src/ravynos',check=True)
    assert digest()==report['after_sha256']
    print('Applied reviewed IOUserClient lifetime repair')
