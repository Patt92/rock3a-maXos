#!/usr/bin/env python3
from pathlib import Path
import base64
import gzip
import hashlib
import json
import os
import plistlib
import shutil
import subprocess

root = Path('/mnt/build/ravynOS')
windows = Path('/mnt/c/Users/Whoever/Documents/ravynOS')
shutil.copy2(windows / 'tools/smp-memory-observer.c', root / 'tools/smp-memory-observer.c')
tc = root / 'build/Toolchains/Default.xctoolchain/usr'
env = os.environ.copy()
env['LD_LIBRARY_PATH'] = str(root / 'build/host/lib') + ':' + str(tc / 'lib')
cmd = [str(tc / 'bin/clang'), '-target', 'x86_64-apple-macos10.15', '-isysroot',
    str(root / 'build/Developer/Platforms/ravynOS.platform/Developer/SDKs/ravynOS.sdk'),
    '--ld-path=' + str(tc / 'bin/ld64'), '-I' + str(root / 'src/ravynos/Kernel/xnu/libsyscall/wrappers/libproc'),
    '-O2', '-Wall', '-Wextra', '-Werror',
    '-Wno-incompatible-sysroot', str(root / 'tools/smp-memory-observer.c'),
    '-o', str(root / 'build/smp-memory-observer')]
result = subprocess.run(cmd, env=env, text=True, capture_output=True)
(root / 'logs/smp-memory-observer-build.log').write_text(result.stdout + result.stderr)
if result.returncode:
    print(result.stderr)
    raise SystemExit(result.returncode)
binary = (root / 'build/smp-memory-observer').read_bytes()
encoded = base64.b64encode(gzip.compress(binary)).decode()
commands = ['/bin/rm -f /var/tmp/smp-memory-observer.b64']
commands += ["echo '" + encoded[i:i+500] + "' >> /var/tmp/smp-memory-observer.b64"
    for i in range(0, len(encoded), 500)]
commands += ['/usr/bin/base64 -D -i /var/tmp/smp-memory-observer.b64 | /usr/bin/gzip -dc > /var/tmp/smp-memory-observer',
    '/bin/chmod 755 /var/tmp/smp-memory-observer', '/sbin/md5 -q /var/tmp/smp-memory-observer',
    '/var/tmp/smp-memory-observer 300 > /var/tmp/smp-memory-first.log 2>&1 &']
(root / 'logs/smp-memory-observer-upload.json').write_text(json.dumps(commands, indent=2) + '\n')
shutil.copy2(root / 'logs/smp-memory-observer-upload.json', windows / 'logs/smp-memory-observer-upload.json')
plist_path = root / 'build/catalina-smp-pmem2048-boot.plist'
plist = plistlib.loads((root / 'build/catalina-desktop-boot.plist').read_bytes())
assert 'max_task_pmem' not in plist['boot-args']
plist['boot-args'] += ' max_task_pmem=2048'
plist_path.write_bytes(plistlib.dumps(plist))
loader = root / 'build/smp-reliability-original-loader.efi'
if not loader.exists():
    subprocess.run(['mcopy', '-i', str(root / 'images/services-smp-commpage-order.raw') + '@@1048576',
        '::/EFI/BOOT/BOOTX64.EFI', str(loader)], check=True)
assert hashlib.sha256(loader.read_bytes()).hexdigest() == '60682b8b6a8fe9126f114817106127e3d24aa5b3b7a44bb2df083be792e05fe5'
metadata = dict(command=cmd, source_sha256=hashlib.sha256((root / 'tools/smp-memory-observer.c').read_bytes()).hexdigest(),
    binary_sha256=hashlib.sha256(binary).hexdigest(), binary_md5=hashlib.md5(binary).hexdigest(),
    boot_plist_sha256=hashlib.sha256(plist_path.read_bytes()).hexdigest(), max_task_pmem_mb=2048)
(root / 'logs/smp-reliability-prepare.json').write_text(json.dumps(metadata, indent=2) + '\n')
image = root / 'images/services-smp-pmem2048.vmdk'
if not image.exists():
    subprocess.run(['python3', str(root / 'tools/build-efi-image.py'), '--loader', str(loader),
        '--cache', str(root / 'images/kernelcache-smp-commpage-order-fat'), '--plist', str(plist_path),
        '--name', 'services-smp-pmem2048'], check=True)
print(json.dumps(metadata, indent=2))
