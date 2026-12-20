#!/usr/bin/env python3
"""Build a Catalina SMP scheduler/commpage probe and reproducible upload."""
from pathlib import Path
import base64
import gzip
import hashlib
import json
import os
import subprocess

root = Path(__file__).resolve().parent.parent
tc = root / 'build/Toolchains/Default.xctoolchain/usr'
sdk = root / 'build/Developer/Platforms/ravynOS.platform/Developer/SDKs/ravynOS.sdk'
source = root / 'tools/smp-acceptance.c'
output = root / 'build/smp-acceptance'
env = os.environ.copy()
env['LD_LIBRARY_PATH'] = str(root / 'build/host/lib') + ':' + str(tc / 'lib')
command = [str(tc / 'bin/clang'), '-target', 'x86_64-apple-macos10.15',
    '-isysroot', str(sdk), '--ld-path=' + str(tc / 'bin/ld64'),
    '-std=c11', '-O2', '-Wall', '-Wextra', '-Werror', '-Wno-incompatible-sysroot',
    str(source), '-o', str(output)]
result = subprocess.run(command, env=env, text=True, capture_output=True)
(root / 'logs/smp-acceptance-build.log').write_text(result.stdout + result.stderr)
if result.returncode:
    print(result.stdout + result.stderr)
    raise SystemExit(result.returncode)
binary = output.read_bytes()
metadata = {'command': command, 'bytes': len(binary),
    'source_sha256': hashlib.sha256(source.read_bytes()).hexdigest(),
    'sha256': hashlib.sha256(binary).hexdigest(), 'md5': hashlib.md5(binary).hexdigest()}
(root / 'logs/smp-acceptance-build.json').write_text(json.dumps(metadata, indent=2) + '\n')
payload = base64.b64encode(gzip.compress(binary)).decode('ascii')
commands = ['/bin/rm -f /tmp/smp-acceptance.b64']
commands += ["echo '" + payload[i:i+500] + "' >> /tmp/smp-acceptance.b64"
    for i in range(0, len(payload), 500)]
commands += ['/usr/bin/base64 -D -i /tmp/smp-acceptance.b64 | /usr/bin/gzip -dc > /tmp/smp-acceptance',
    '/bin/chmod 755 /tmp/smp-acceptance', '/sbin/md5 -q /tmp/smp-acceptance']
(root / 'logs/smp-acceptance-upload.json').write_text(json.dumps(commands, indent=2) + '\n')
print(json.dumps(metadata))
