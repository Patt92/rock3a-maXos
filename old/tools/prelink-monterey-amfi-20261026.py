from pathlib import Path
import hashlib
import json
import os
import plistlib
import shutil
import struct
import subprocess

r = Path('/mnt/build/ravynOS')
w = Path('/mnt/c/Users/Whoever/Documents/ravynOS')
name = 'monterey-amfi-interfaces-20261026'
old = (r/'logs/kernelcache-monterey-legacy-fs-20261025-command.txt').read_text().splitlines()
assert old[1:3] == ['--monterey-sandbox-v80', '--monterey-endpointsecurity-v80']
kernel = r/('build/kernel-'+name)
assert hashlib.sha256(kernel.read_bytes()).hexdigest() == 'fee28c382258f9bd525c19e681cc1f856717318bf397e90ca29b860525233f43'
nm = r/'build/Toolchains/Default.xctoolchain/usr/bin/llvm-nm'
symbols = {line.split()[-1] for line in subprocess.check_output([str(nm), '--defined-only', str(kernel)], text=True).splitlines() if line.split()}
pseudo = r/('build/prelink/'+name+'-pseudo')
assert not pseudo.exists()
source_pseudo = Path(old[5]).parent
shutil.copytree(source_pseudo, pseudo)
exports = json.loads((r/'logs/monterey-amfi-interfaces-source-20261025.json').read_text())['exports']
for identifier, names in [('com.apple.kpi.libkern', [s for s in exports if s.startswith('__ZN')]), ('com.apple.kpi.private', [s for s in exports if not s.startswith('__ZN')])]:
    assert set(names) <= symbols
    file = pseudo/(identifier+'.kext')/'Contents/MacOS'/identifier
    data = bytearray(file.read_bytes())
    commands = {}
    offset = 32
    for _ in range(struct.unpack_from('<I', data, 16)[0]):
        command, size = struct.unpack_from('<II', data, offset)
        commands[command] = offset
        offset += size
    sym = commands[2]
    segment = commands[25]
    uuid = commands[27]
    symoff, count, stroff, strsize = struct.unpack_from('<4I', data, sym+8)
    assert symoff+count*16 == stroff and stroff+strsize == len(data)
    strings = bytes(data[stroff:])
    entries = bytearray()
    existing = set()
    for i in range(count):
        index, typ, sect, desc, value = struct.unpack_from('<IBBHQ', data, symoff+i*16)
        existing.add(strings[index:strings.find(b'\0', index)].decode())
    for symbol in names:
        assert symbol not in existing, symbol
        entries += struct.pack('<IBBHQ', len(strings), 1, 0, 0, 0)
        strings += symbol.encode()+b'\0'
    size_before = len(data)
    data = data[:stroff]+entries+strings
    struct.pack_into('<4I', data, sym+8, symoff, count+len(entries)//16, stroff+len(entries), len(strings))
    for field in [32, 48]:
        struct.pack_into('<Q', data, segment+field, struct.unpack_from('<Q', data, segment+field)[0]+len(data)-size_before)
    data[uuid+8:uuid+24] = hashlib.sha256(data).digest()[:16]
    file.write_bytes(data)

inputs = r/'build/monterey-amfi-inputs-20261026'
assert not inputs.exists()
provenance = {}
replacement = {}
for executable, stem, info_name in [('AppleMobileFileIntegrity', 'amfi', 'amfi-info'), ('CoreTrust', 'coretrust', 'coretrust-info')]:
    bundle = inputs/(executable+'.kext')
    (bundle/'Contents/MacOS').mkdir(parents=True)
    info_source = r/('build/monterey-'+info_name+'-20261025-ak-analysis-20261023')/(info_name+'-20261025-ak')
    code_source = r/'build/monterey-amfi-audit-20261025-ak'/(stem+'-x86_64')
    info = plistlib.loads(info_source.read_bytes())
    shutil.copy2(info_source, bundle/'Contents/Info.plist')
    shutil.copy2(code_source, bundle/'Contents/MacOS'/executable)
    replacement[info['CFBundleIdentifier']] = bundle
    provenance[info['CFBundleIdentifier']] = {'path':str(bundle), 'executable_sha256':hashlib.sha256(code_source.read_bytes()).hexdigest(), 'info_sha256':hashlib.sha256(info_source.read_bytes()).hexdigest(), 'source':'Original Monterey12.7.6 payload; unchanged x86_64 slice and original Info.plist'}

bundles = []
seen = set()
for value in old[5:]:
    source = Path(value)
    info = plistlib.loads((source/'Contents/Info.plist').read_bytes())
    identifier = info['CFBundleIdentifier']
    assert identifier not in seen, identifier
    seen.add(identifier)
    if source.is_relative_to(source_pseudo):
        source = pseudo/source.relative_to(source_pseudo)
    if identifier in replacement:
        source = replacement[identifier]
    bundles.append(str(source))
assert set(replacement) <= seen and len(seen) == 70
cache = r/('images/kernelcache-'+name)
assert not cache.exists()
tool = r/'build/monterey-amfi-tools-20261026/plktool-amfi-v80'
args = [str(tool), *old[1:3], '--monterey-amfi-v80', str(cache), str(kernel), *bundles]
(r/('logs/kernelcache-'+name+'-command.txt')).write_text('\n'.join(args)+'\n')
env = os.environ.copy()
env['LD_LIBRARY_PATH'] = str(r/'build/host/lib')+':'+str(r/'build/Toolchains/Default.xctoolchain/usr/lib')
log = r/('logs/kernelcache-'+name+'.log')
with log.open('w') as stream:
    result = subprocess.run(args, cwd=r, env=env, stdout=stream, stderr=subprocess.STDOUT)
report = {'prelink_exit':result.returncode, 'kernel_sha256':hashlib.sha256(kernel.read_bytes()).hexdigest(), 'donors':provenance, 'unique_bundles':len(seen), 'native_runtime':'UNTESTED', 'avx_masking':False}
if result.returncode == 0:
    data = cache.read_bytes()
    assert data[:8] == b'compnull' and data[384:388] == bytes.fromhex('cffaedfe')
    assert 'MONTEREY_AMFI_V80 donor_sha256=9994015c' in log.read_text()
    fat = cache.with_name(cache.name+'-fat')
    fat.write_bytes(struct.pack('>7I', 0xcafebabe, 1, 0x1000007, 3, 28, len(data), 0)+data)
    report.update(cache=str(fat), cache_sha256=hashlib.sha256(fat.read_bytes()).hexdigest())
for base in [r, w]:
    (base/'logs/monterey-amfi-prelink-20261026.json').write_text(json.dumps(report, indent=2)+'\n')
print(json.dumps(report, indent=2))
print('\n'.join(log.read_text().splitlines()[-30:]))
raise SystemExit(result.returncode)
