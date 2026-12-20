#!/usr/bin/env python3
"""Stage an explicit Quartz click test in a private Recovery Data image."""
import hashlib
import json
import os
from pathlib import Path
import plistlib
import subprocess
import sys

ARM = Path(__file__).resolve().parents[1]
ROOT = ARM.parent
BUILD = ARM/'build/recovery-pointer-87'
SOURCE = ARM/'images/arm-recovery-85-font-install-data'
TARGET = ARM/'images/arm-recovery-87-pointer-data'
HFS = ARM/'build/libdmg-hfsplus/hfs/hfsplus'
IMPORT = ARM/'build/recovery-hfs-data-02/import-hfs'
IMAGE = 'ramdisk-Data.img'


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


assert not TARGET.exists()
BUILD.mkdir(exist_ok=True)
source = ARM/'tools/recovery-pointer-probe.c'
stub = BUILD/'System.tbd'
stub.write_text("""--- !tapi-tbd-v3
archs: [ arm64e ]
platform: macosx
install-name: '/usr/lib/libSystem.B.dylib'
exports:
  - archs: [ arm64e ]
    symbols: [ dyld_stub_binder, _printf, _setbuf, ___stdoutp, _dlopen, _dlsym, _dlerror, _strtol, _strcmp, _usleep ]
...
""")
obj = BUILD/'probe.o'
binary = BUILD/'ravyn-pointer-probe'
compile = ['/usr/bin/clang', '-target', 'arm64e-apple-macos11', '-O2',
           '-Wall', '-Wextra', '-Werror', '-ffreestanding', '-fno-stack-protector',
           '-c', source, '-o', obj]
link = [ROOT/'build/Toolchains/Default.xctoolchain/usr/bin/ld64',
        '-arch', 'arm64e', '-macos_version_min', '11.0', '-e', '_main',
        '-adhoc_codesign', '-o', binary, obj, stub]
env = os.environ.copy()
env['LD_LIBRARY_PATH'] = str(ROOT/'build/host/lib') + ':' + str(ROOT/'build/Toolchains/Default.xctoolchain/usr/lib')
for command in (compile, link):
    subprocess.run(command, env=env, check=True)
base = SOURCE/IMAGE
base_hash = json.loads((SOURCE/'inputs.json').read_text())['files'][IMAGE]
assert digest(base) == base_hash
TARGET.mkdir()
data = TARGET/IMAGE
subprocess.run(['cp', '--reflink=auto', '--sparse=always', base, data], check=True)
assert not data.samefile(base) and digest(data) == base_hash
guest = '/ravyn-pointer-probe'
job_path = '/Library/LaunchAgents/org.ravynlab.pointer-probe.plist'
job = {
    'Label': 'org.ravynlab.pointer-probe',
    'LimitLoadToSessionType': ['Aqua'],
    'ProcessType': 'Interactive',
    'ProgramArguments': ['/System/Volumes/Data' + guest, 'click', '512', '328'],
    'RunAtLoad': False,
    'StandardOutPath': '/tmp/rvn87-pointer.txt',
    'StandardErrorPath': '/tmp/rvn87-pointer.txt',
}
plist = BUILD/'pointer-probe.plist'
plist.write_bytes(plistlib.dumps(job, fmt=plistlib.FMT_BINARY))
table = BUILD/'pointer-probe.tsv'
table.write_text(f'f\t100755\t0\t0\t0\t0\t{guest}\t{binary.name}\t\n'
                 f'f\t100644\t0\t0\t0\t0\t{job_path}\t{plist.name}\t\n')
subprocess.run([IMPORT, data, BUILD, table], check=True, stdout=sys.stderr)
assert subprocess.check_output([HFS, data, 'cat', guest]) == binary.read_bytes()
assert plistlib.loads(subprocess.check_output([HFS, data, 'cat', job_path])) == job
assert digest(base) == base_hash
report = {
    'parent_profile': str(SOURCE), 'files': {IMAGE: digest(data)},
    'source': str(source), 'source_sha256': digest(source),
    'binary': str(binary), 'binary_sha256': digest(binary),
    'compile': list(map(str, compile)), 'link': list(map(str, link)),
    'launch_job': job, 'runtime_verified': False,
    'scope': 'Explicit software Quartz input test through original event access checks',
}
(TARGET/'inputs.json').write_text(json.dumps(report, indent=2) + '\n')
print(json.dumps(report, indent=2))
