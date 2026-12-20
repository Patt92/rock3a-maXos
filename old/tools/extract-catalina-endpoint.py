#!/usr/bin/env python3
"""Stage unchanged EndpointSecurity from the already authenticated Core CPIO."""
from pathlib import Path
import hashlib,json,plistlib,stat
root=Path(__file__).resolve().parent.parent
prefix='./System/Library/Extensions/EndpointSecurity.kext'
expected='4b5b7bb238cab0515263edd57631256f407e6b41266e33163b0669c44c37acf3'
stage=root/'build/apple-endpoint-inputs'
with (root/'build/catalina-CorePayload.cpio').open('rb') as source:
    for line in (root/'logs/catalina-core-cpio-inventory.jsonl').open():
        entry=json.loads(line);name=entry['name']
        if name!=prefix and not name.startswith(prefix+'/'):continue
        relative=Path(name.removeprefix('./System/Library/Extensions/'))
        if '..' in relative.parts:raise ValueError('Unsafe indexed path')
        target=stage/relative;mode=int(entry['mode'],8)
        if stat.S_ISDIR(mode):target.mkdir(parents=True,exist_ok=True);continue
        if not stat.S_ISREG(mode):raise ValueError('Unexpected bundle entry type')
        source.seek(entry['data_offset']);data=source.read(entry['size'])
        if len(data)!=entry['size']:raise ValueError('Truncated indexed entry')
        target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(data);target.chmod(mode&511)
exe=stage/'EndpointSecurity.kext/Contents/MacOS/EndpointSecurity'
if hashlib.sha256(exe.read_bytes()).hexdigest()!=expected:raise ValueError('Original driver digest mismatch')
info=plistlib.loads((stage/'EndpointSecurity.kext/Contents/Info.plist').read_bytes())
print(info['CFBundleIdentifier'],info['CFBundleVersion'],expected)
