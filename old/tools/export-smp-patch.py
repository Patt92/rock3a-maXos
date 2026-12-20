#!/usr/bin/env python3
"""Export the tested SMP changes against the pinned pre-SMP driver patch."""
from pathlib import Path
import difflib
import hashlib
import json
import subprocess
import tempfile

root = Path('/mnt/build/ravynOS')
repo = root / 'src/ravynos'
base_commit = '60aa4ff4b16a54ef8cc1a9ea656b8a827b3419b7'
prerequisite = root / 'patches/ravynos-drivers-build.patch'
assert hashlib.sha256(prerequisite.read_bytes()).hexdigest() == '83adf3785029a1d8e05f726f65c5872aaa89a0fe7b9754f17ee3cb2b02d68180'
paths = ['Kernel/Extensions/IOACPIFamily/' + name for name in
    ('ACPICPU.cpp', 'ACPICPU.h', 'ACPIPlatformExpert.cpp', 'util.cpp')]
paths.append('Kernel/xnu/osfmk/x86_64/start.s')
scratch = Path(tempfile.mkdtemp(prefix='smp-patch-base-', dir=root / 'build'))
for name in paths:
    path = scratch / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(subprocess.check_output(['git', '-C', str(repo), 'show', base_commit + ':' + name]))
subprocess.run(['git', '-C', str(scratch), 'apply', *['--include=' + name for name in paths], str(prerequisite)], check=True)
patch = []
metadata = {'base_commit': base_commit, 'prerequisite': str(prerequisite),
    'prerequisite_sha256': hashlib.sha256(prerequisite.read_bytes()).hexdigest(), 'files': {}}
for name in paths:
    before, after = (scratch / name).read_bytes(), (repo / name).read_bytes()
    metadata['files'][name] = {'base_sha256': hashlib.sha256(before).hexdigest(),
        'tested_sha256': hashlib.sha256(after).hexdigest()}
    patch.extend(difflib.unified_diff(before.decode().splitlines(keepends=True),
        after.decode().splitlines(keepends=True), fromfile='a/' + name, tofile='b/' + name))
output = root / 'patches/smp-machine-registration.patch'
output.write_text(''.join(patch))
subprocess.run(['git', '-C', str(scratch), 'apply', '--check', str(output)], check=True)
subprocess.run(['git', '-C', str(scratch), 'apply', str(output)], check=True)
assert all((scratch / name).read_bytes() == (repo / name).read_bytes() for name in paths)
metadata.update(patch=str(output), patch_sha256=hashlib.sha256(output.read_bytes()).hexdigest(),
    verification='git apply --check and byte-identical five-file replay passed', replay_directory=str(scratch))
(root / 'logs/smp-patch-provenance.json').write_text(json.dumps(metadata, indent=2) + '\n')
print(json.dumps(metadata, indent=2))
