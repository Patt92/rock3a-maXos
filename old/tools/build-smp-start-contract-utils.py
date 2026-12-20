#!/usr/bin/env python3
"""Package and verify the exact native SMP probe without changing a VM."""
from pathlib import Path
import hashlib
import json
import shutil
import subprocess

root = Path('/mnt/build/ravynOS')
win = Path('/mnt/c/Users/Whoever/Documents/ravynOS')
work = root / 'build/smp-start-contract-utils-check'
raw = root / 'images/smp-start-contract-utils.raw'
vmdk = raw.with_suffix('.vmdk')
mirror = win / 'images' / vmdk.name
binary = root / 'build/smp-acceptance'
build_report = root / 'logs/smp-acceptance-build.json'
expected = json.loads(build_report.read_text())
sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
md5 = lambda p: hashlib.md5(p.read_bytes()).hexdigest()
assert sha(binary) == expected['sha256'] == '43ed794c20550c88cb1bb6601a5c0e044309dc624ba8236898f08446f72b5386'
assert md5(binary) == expected['md5'] == '181bfca4e0a1c656dbf20e9f3ed57d53'
if any(p.exists() for p in (work, raw, vmdk, mirror)):
    raise SystemExit('refusing to overwrite utility artifacts')
work.mkdir()
provenance = {'binary': str(binary), 'bytes': binary.stat().st_size,
    'sha256': sha(binary), 'guest_md5': md5(binary),
    'build_report': str(build_report), 'build_report_sha256': sha(build_report),
    'expected_argument': '4', 'native_probe_execution': 'NOT RUN BY THIS PACKAGING STEP'}
(work / 'probe.json').write_text(json.dumps(provenance, indent=2) + '\n')
runner = '''#!/bin/sh
set -eu
source_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
expected=181bfca4e0a1c656dbf20e9f3ed57d53
actual=$(/sbin/md5 -q "$source_dir/smp-acceptance")
echo "SMP_TRANSFER_SOURCE_MD5=$actual"
if [ "$actual" != "$expected" ]; then echo SMP_TRANSFER_SOURCE_BAD; exit 70; fi
dest=/private/var/tmp/smp-start-contract
/bin/mkdir -p "$dest"
/bin/cp "$source_dir/smp-acceptance" "$dest/smp-acceptance"
/bin/chmod 755 "$dest/smp-acceptance"
actual=$(/sbin/md5 -q "$dest/smp-acceptance")
echo "SMP_TRANSFER_COPIED_MD5=$actual"
if [ "$actual" != "$expected" ]; then echo SMP_TRANSFER_COPY_BAD; exit 71; fi
set +e
"$dest/smp-acceptance" 4
result=$?
echo "SMP_PROBE_EXIT=$result"
exit "$result"
'''
(work / 'run-4cpu.sh').write_text(runner)
(work / 'README.txt').write_text('''Exact SMP probe utility, FAT16 whole-disk image, volume RAVYNSMP.
Keep VMs off while adding this independent disk to a disposable profile.
Identify this volume by format/content and mount it read-only at a native path.
Do not assume a disk number. The image has no partition table: mount the whole
identified FAT device, not an invented partition suffix.
Run: /bin/sh /the/mount/path/run-4cpu.sh
The runner checks source MD5, copies into /private/var/tmp/smp-start-contract,
checks the copied MD5, runs the exact binary with expected CPU count 4, and
prints SMP_PROBE_EXIT. It does not halt or reboot. Inspect stdout/stderr and
the explicit exit before issuing a separate native halt.
Expected MD5: 181bfca4e0a1c656dbf20e9f3ed57d53
Expected SHA256: 43ed794c20550c88cb1bb6601a5c0e044309dc624ba8236898f08446f72b5386
''')
commands = []
def run(*args):
    argv = list(map(str, args)); commands.append(argv)
    return subprocess.run(argv, check=True, capture_output=True, text=True)
with raw.open('xb') as stream:
    stream.truncate(16 * 1024 * 1024)
run('mkfs.fat', '-F', '16', '-n', 'RAVYNSMP', raw)
for source in (binary, work / 'probe.json', work / 'run-4cpu.sh', work / 'README.txt'):
    run('mcopy', '-i', raw, source, '::/' + source.name)
run('qemu-img', 'convert', '-m', '1', '-f', 'raw', '-O', 'vmdk', '-o', 'subformat=monolithicSparse', raw, vmdk)
check = run('qemu-img', 'check', vmdk)
decoded = work / 'roundtrip.raw'
run('qemu-img', 'convert', '-m', '1', '-f', 'vmdk', '-O', 'raw', vmdk, decoded)
assert raw.read_bytes() == decoded.read_bytes()
extracted = work / 'smp-acceptance-extracted'
run('mcopy', '-i', decoded, '::/smp-acceptance', extracted)
assert extracted.read_bytes() == binary.read_bytes()
assert sha(extracted) == expected['sha256'] and md5(extracted) == expected['md5']
run('sh', '-n', work / 'run-4cpu.sh')
mirror.parent.mkdir(exist_ok=True)
shutil.copy2(vmdk, mirror)
assert sha(mirror) == sha(vmdk)
report = {'status': 'PASS; packaging and byte verification only', 'volume': 'RAVYNSMP',
    'image': str(vmdk), 'image_bytes': vmdk.stat().st_size, 'virtual_bytes': raw.stat().st_size,
    'image_sha256': sha(vmdk), 'windows_mirror': str(mirror), 'mirror_sha256': sha(mirror),
    'probe': provenance, 'checks': {'expected_build_report_sha256': True, 'expected_guest_md5': True,
        'vmdk_check': True, 'full_raw_vmdk_raw_byte_roundtrip': True,
        'fat_extracted_probe_byte_identical': True, 'runner_shell_syntax': True, 'mirror_byte_hash': True},
    'qemu_check_stdout': check.stdout, 'commands': commands,
    'payload_sha256': {p.name: sha(p) for p in (binary, work / 'probe.json', work / 'run-4cpu.sh', work / 'README.txt')},
    'vm_operations': 'NONE; no VM started or VMX changed'}
output = root / 'logs/smp-start-contract-utils.json'
output.write_text(json.dumps(report, indent=2) + '\n')
shutil.copy2(output, win / 'logs' / output.name)
print(json.dumps({k: v for k, v in report.items() if k not in ('commands', 'payload_sha256')}, indent=2))
