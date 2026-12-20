#!/usr/bin/env python3
"""Build the coordinated SMP candidate and retain before/after artifacts."""
from pathlib import Path
import hashlib
import json
import shutil
import subprocess

root = Path('/mnt/build/ravynOS')
before = root / 'build/smp-start-contract-artifacts-before'
before.mkdir(exist_ok=True)
kernel = root / 'build/obj/Kernel/xnu/RELEASE_X86_64/kernel'
kext = root / 'build/obj/IOACPIFamily-platform/RavynACPIPlatform.kext'
for path, saved in ((kernel, before / 'kernel'), (kext, before / kext.name),
        (root / 'logs/kernel-all.log', before / 'kernel-all.log'),
        (root / 'logs/kernel-all-command.txt', before / 'kernel-all-command.txt')):
    if path.exists() and not saved.exists():
        if path.is_dir():
            shutil.copytree(path, saved)
        else:
            shutil.copy2(path, saved)

prepared = json.loads((root / 'logs/smp-start-contract-prepare.json').read_text())
repo = root / 'src/ravynos'
for name, expected in prepared['files'].items():
    assert hashlib.sha256((repo / name).read_bytes()).hexdigest() == expected['after_sha256']

commands = [(['bash', 'tools/build-kext.sh', 'IOACPIFamily', 'platform'],
        'logs/smp-start-contract-acpi-build.log'),
    (['python3', 'tools/build-kernel.py', 'all'], 'logs/smp-start-contract-kernel-driver.log')]
report = {'native_runtime': 'UNTESTED', 'source': prepared, 'commands': [], 'artifacts': {}}
report_path = root / 'logs/smp-start-contract-build.json'
for command, log_name in commands:
    with (root / log_name).open('w') as log:
        result = subprocess.run(command, cwd=root, stdout=log, stderr=subprocess.STDOUT)
    report['commands'].append({'argv': command, 'log': log_name, 'exit': result.returncode})
    report_path.write_text(json.dumps(report, indent=2) + '\n')
    if result.returncode:
        raise SystemExit(result.returncode)

target_kernel = root / 'build/kernel-smp-start-contract-unstripped'
shutil.copy2(kernel, target_kernel)
target_kext = root / 'build/smp-start-contract/RavynACPIPlatform.kext'
target_kext.parent.mkdir(exist_ok=True)
shutil.copytree(kext, target_kext, dirs_exist_ok=True)
for source, target in ((root / 'logs/kernel-all.log', root / 'logs/kernel-smp-start-contract.log'),
        (root / 'logs/kernel-all-command.txt', root / 'logs/kernel-smp-start-contract-command.txt')):
    shutil.copy2(source, target)
for path in (target_kernel, target_kext / 'Contents/MacOS/RavynACPIPlatform'):
    report['artifacts'][str(path.relative_to(root))] = {'size': path.stat().st_size,
        'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}
for name, expected in prepared['files'].items():
    assert hashlib.sha256((repo / name).read_bytes()).hexdigest() == expected['after_sha256']
report['status'] = 'BUILD PASS; native validation pending'
report_path.write_text(json.dumps(report, indent=2) + '\n')
print(json.dumps(report, indent=2))
