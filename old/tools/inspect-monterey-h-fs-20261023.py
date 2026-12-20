#!/usr/bin/env python3
"""Read the stopped Monterey H COW through a read-only NBD and 7-Zip HFS reader."""
import json
import os
from pathlib import Path
import subprocess
import time

ROOT = Path('/mnt/build/ravynOS')
WIN = Path('/mnt/c/Users/Whoever/Documents/ravynOS')
NAME = 'monterey-loginwindow-dslocal-user501-20261022-h'
DISK = WIN / 'vmware/monterey-actual-root-cachepath' / ('monterey-root-' + NAME + '.vmdk')
MOUNT = ROOT / 'build/forensics-monterey-h-20261023'
DEVICE = '/dev/nbd14'
VMX = 'C:\\Users\\Whoever\\Documents\\ravynOS\\vmware\\' + NAME + '\\' + NAME + '.vmx'

def run(*args):
    return subprocess.run(args, check=True, text=True, capture_output=True).stdout

assert DISK.is_file()
running = run('/mnt/c/Program Files/VMware/VMware Workstation/vmrun.exe', '-T', 'ws', 'list')
assert VMX not in running, 'refusing to inspect a running VM'
before = (DISK.stat().st_size, DISK.stat().st_mtime_ns)
owner = Path('/sys/block/nbd14/pid')
if owner.exists():
    commands = [line for line in run('ps', '-eo', 'pid,args').splitlines()
                if 'qemu-nbd' in line and str(DISK) in line]
    assert len(commands) == 1 and '--read-only' in commands[0], commands
    assert Path('/sys/block/nbd14/ro').read_text().strip() == '1'
else:
    assert Path('/sys/block/nbd14/size').read_text().strip() == '0'
    run('qemu-nbd', '--read-only', '--connect=' + DEVICE, str(DISK))
for _ in range(100):
    if Path(DEVICE + 'p1').exists():
        break
    time.sleep(0.1)
listing = run('7z', 'l', '-slt', '-r', DEVICE + 'p1', '*CoreDisplayIOFBOpenInfo*',
              'core.*', '*WindowServer*.crash', '*WindowServer*.ips', '*ravynlab.plist')
out = ROOT / 'logs/monterey-h-hfs-list-20261023.txt'
out.write_text(listing)
inventory = []
for block in listing.split('\n\n'):
    fields = dict(line.split(' = ', 1) for line in block.splitlines() if ' = ' in line)
    name = fields.get('Path', '')
    if not name or name == DEVICE + 'p1':
        continue
    item = {'path': name, 'size': fields.get('Size'), 'mode': fields.get('Mode')}
    if ('CoreDisplayIOFBOpenInfo' in name or name.endswith(('.crash', '.ips'))) and int(fields.get('Size', '0')) < 10000000:
        content = subprocess.run(['7z', 'x', '-so', DEVICE + 'p1', name], check=True, capture_output=True).stdout
        dest = ROOT / 'logs' / ('monterey-h-' + Path(name).name)
        dest.write_bytes(content)
        (WIN / 'logs' / dest.name).write_bytes(content)
        item['extracted'] = str(dest)
        if len(content) < 256:
            item['hex'] = content.hex()
    inventory.append(item)
assert (DISK.stat().st_size, DISK.stat().st_mtime_ns) == before
report = {'disk': str(DISK), 'device': DEVICE, 'reader': '7z HFS archive reader',
          'disk_unchanged': True, 'read_only': True, 'listing': str(out), 'inventory': inventory}
out = ROOT / 'logs/monterey-h-filesystem-inventory-20261023.json'
out.write_text(json.dumps(report, indent=2) + '\n')
(WIN / 'logs' / out.name).write_text(out.read_text())
print(json.dumps(report, indent=2))
run('qemu-nbd', '--disconnect', DEVICE)
