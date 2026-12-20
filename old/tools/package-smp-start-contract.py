#!/usr/bin/env python3
"""Freeze exact SMP prelink inputs and create a separate Catalina EFI disk."""
from pathlib import Path
import hashlib
import json
import os
import shutil
import struct
import subprocess

root = Path('/mnt/build/ravynOS')
win = Path('/mnt/c/Users/Whoever/Documents/ravynOS')
inputs = root / 'build/smp-start-contract-prelink-inputs-v2'
cache = root / 'images/kernelcache-smp-start-contract'
if inputs.exists() or cache.exists():
    raise SystemExit('refusing to overwrite prelink candidate')
inputs.mkdir()
sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
kernel = root / 'build/kernel-smp-start-contract-unstripped'
acpi = root / 'build/smp-start-contract/RavynACPIPlatform.kext'
assert sha(kernel) == '81097bc03f07deeb63e98d38b547a659c69cdab97216608469cf86f40678c54a'
assert sha(acpi / 'Contents/MacOS/RavynACPIPlatform') == '50dbf443b32a0e37f8782f5b3cbd0a9bc9a54506b547a73c0d0a04e709bffd04'
old = (root / 'logs/kernelcache-smp-framebuffer-close-v2-command.txt').read_text().splitlines()
command = [old[0], str(cache), str(kernel)]
manifest = {'kernel_sha256': sha(kernel), 'inputs': [], 'native_runtime': 'UNTESTED'}
for i, raw in enumerate(old[3:]):
    source = Path(raw)
    if source.name == 'RavynACPIPlatform.kext':
        source = acpi
    # plktool uses a bundle basename when locating pseudo-KPI executables.
    # Keep that basename intact and isolate collisions in parent directories.
    dest = inputs / str(i).zfill(3) / source.name
    dest.parent.mkdir()
    shutil.copytree(source, dest)
    command.append(str(dest))
    manifest['inputs'].append({'source': str(source), 'frozen': str(dest),
        'files': {str(p.relative_to(dest)): sha(p) for p in dest.rglob('*') if p.is_file()}})
env = os.environ.copy()
env['LD_LIBRARY_PATH'] = str(root / 'build/host/lib') + ':' + str(root / 'build/Toolchains/Default.xctoolchain/usr/lib')
(root / 'logs/kernelcache-smp-start-contract-command.txt').write_text('\n'.join(command) + '\n')
with (root / 'logs/kernelcache-smp-start-contract.log').open('w') as log:
    result = subprocess.run(command, cwd=root, env=env, stdout=log, stderr=subprocess.STDOUT)
data = cache.read_bytes()
assert data[:8] == b'compnull' and len(data) == 384 + struct.unpack_from('>I', data, 12)[0]
assert data[384:388] == bytes.fromhex('cffaedfe')
assert 'Finished!' in (root / 'logs/kernelcache-smp-start-contract.log').read_text()
fat = cache.with_name(cache.name + '-fat')
fat.write_bytes(struct.pack('>7I', 0xcafebabe, 1, 0x1000007, 3, 28, len(data), 0) + data)
manifest.update(command=command, tool_exit=result.returncode, cache_sha256=sha(fat))
(root / 'logs/smp-start-contract-package.json').write_text(json.dumps(manifest, indent=2) + '\n')
with (root / 'logs/services-smp-start-contract-build.log').open('w') as log:
    subprocess.run(['python3', str(root / 'tools/build-efi-image.py'), '--loader',
        str(root / 'build/smp-reliability-original-loader.efi'), '--cache', str(fat),
        '--plist', str(root / 'build/catalina-smp-pmem2048-boot.plist'),
        '--name', 'services-smp-start-contract'], check=True, stdout=log, stderr=subprocess.STDOUT)
for name in ('smp-start-contract-package.json', 'services-smp-start-contract.json',
        'services-smp-start-contract-build.log', 'kernelcache-smp-start-contract.log',
        'kernelcache-smp-start-contract-command.txt'):
    shutil.copy2(root / 'logs' / name, win / 'logs' / name)
print(json.dumps({'kernel_sha256': sha(kernel), 'acpi_sha256': sha(acpi / 'Contents/MacOS/RavynACPIPlatform'),
    'cache_sha256': sha(fat), 'efi_sha256': sha(root / 'images/services-smp-start-contract.vmdk'),
    'inputs': len(manifest['inputs']), 'tool_exit': result.returncode}, indent=2))
