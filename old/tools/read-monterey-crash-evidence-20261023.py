#!/usr/bin/env python3
"""Extract selected diagnostic files from one stopped candidate, read-only."""
import argparse
import hashlib
import json
from pathlib import Path
import plistlib
import struct
import subprocess
import time

p = argparse.ArgumentParser()
p.add_argument('--candidate', required=True)
p.add_argument('--prefix', required=True)
a = p.parse_args()
assert '/' not in a.candidate and '\\' not in a.candidate
assert '/' not in a.prefix and '\\' not in a.prefix
root = Path('/mnt/build/ravynOS')
win = Path('/mnt/c/Users/Whoever/Documents/ravynOS')
disk = win / 'vmware/monterey-actual-root-cachepath' / ('monterey-root-' + a.candidate + '.vmdk')
dev = '/dev/nbd14'
out = root / 'build' / ('forensics-' + a.prefix)
out.mkdir(exist_ok=True)

def run(*args, binary=False):
    r = subprocess.run(list(map(str, args)), capture_output=True, text=not binary)
    if r.returncode:
        raise RuntimeError((args, r.returncode, r.stderr))
    return r.stdout

running = run('/mnt/c/Program Files/VMware/VMware Workstation/vmrun.exe', '-T', 'ws', 'list')
assert a.candidate + '.vmx' not in running
assert disk.is_file() and not Path('/sys/block/nbd14/pid').exists()
before = (disk.stat().st_size, disk.stat().st_mtime_ns)
run('qemu-nbd', '--read-only', '--connect=' + dev, disk)
try:
    for _ in range(100):
        if Path(dev + 'p1').exists():
            break
        time.sleep(0.1)
    assert Path('/sys/block/nbd14/ro').read_text().strip() == '1'
    listing = run('7z', 'l', '-slt', '-r', dev + 'p1', '*CoreDisplayIOFBOpenInfo*',
                  '*ravynlab.plist', '*dscl*', '*rc.server', '*rc.boot')
    (out / 'listing.txt').write_text(listing)
    records = []
    for block in listing.split('\n\n'):
        f = dict(line.split(' = ', 1) for line in block.splitlines() if ' = ' in line)
        name = f.get('Path', '')
        if not name or f.get('Folder') == '+' or f.get('Size') is None:
            continue
        leaf = Path(name).name
        if not ('CoreDisplayIOFBOpenInfo' in leaf or leaf == 'ravynlab.plist' or leaf.startswith('dscl') or leaf in ('rc.server', 'rc.boot')):
            continue
        record = {'path': name, 'size': int(f['Size']), 'mode': f.get('Mode')}
        if record['size'] < 4000000:
            data = run('7z', 'x', '-so', dev + 'p1', name, binary=True)
            dest = out / leaf
            dest.write_bytes(data)
            record.update(extracted=str(dest), sha256=hashlib.sha256(data).hexdigest(), head_hex=data[:8].hex())
            if 'CoreDisplayIOFBOpenInfo' in leaf and len(data) == 24:
                record['values'] = dict(zip(('installer','first_pid','successes','failures','expected','initialized'), struct.unpack('<6I', data)))
            elif leaf == 'ravynlab.plist':
                pl = plistlib.loads(data)
                record['plist_keys'] = sorted(pl)
                record['account'] = {k: pl[k] for k in ('name','uid','gid','home','shell','authentication_authority') if k in pl}
        records.append(record)
    assert (disk.stat().st_size, disk.stat().st_mtime_ns) == before
    report = {'disk': str(disk), 'readonly': True, 'disk_unchanged': True, 'records': records}
    payload = json.dumps(report, indent=2) + '\n'
    (root / 'logs' / (a.prefix + '.json')).write_text(payload)
    (win / 'logs' / (a.prefix + '.json')).write_text(payload)
    print(payload)
finally:
    run('qemu-nbd', '--disconnect', dev)
