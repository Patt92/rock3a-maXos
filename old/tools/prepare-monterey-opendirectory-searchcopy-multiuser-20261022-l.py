#!/usr/bin/env python3
from pathlib import Path
import hashlib
import json
import re
import shutil
import subprocess
import uuid

ROOT = Path('/mnt/build/ravynOS')
WIN = Path('/mnt/c/Users/Whoever/Documents/ravynOS/vmware')
PARENT = WIN / 'monterey-actual-root-cachepath'
VM_NAME = 'monterey-opendirectory-searchcopy-multiuser-20261022-l'
VM_DIR = WIN / VM_NAME
BASE = PARENT / 'monterey-root-cachepath.vmdk'
PARENT_OVERLAY = PARENT / 'monterey-root-opendirectory-dyld-trace-inspect-singleuser-20261022-k.vmdk'
OVERLAY = PARENT / 'monterey-root-opendirectory-searchcopy-multiuser-20261022-l.vmdk'
TEMPLATE_DIR = WIN / 'monterey-private-vnode-alias-20261022-d'
TEMPLATE = TEMPLATE_DIR / 'monterey-private-vnode-alias-20261022-d.vmx'
NVRAM_SOURCE = TEMPLATE_DIR / 'monterey-private-vnode-alias-20261022-d.nvram'
UTILS_SOURCE = TEMPLATE_DIR / 'monterey-private-vnode-alias-utils.vmdk'
SERVICES_SOURCE = ROOT / 'images/services-monterey-private-vnode-alias-multiuser-20261022-d.vmdk'
REPORT = ROOT / f'logs/{VM_NAME}-vm.json'
WINDOWS_REPORT = Path('/mnt/c/Users/Whoever/Documents/ravynOS/logs') / f'{VM_NAME}-vm.json'

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

for path in (BASE, PARENT_OVERLAY, TEMPLATE, NVRAM_SOURCE, UTILS_SOURCE, SERVICES_SOURCE):
    assert path.is_file(), f'missing input: {path}'
for path in (VM_DIR, OVERLAY, REPORT):
    assert not path.exists(), f'refusing to overwrite: {path}'

parent_check = subprocess.run(['qemu-img', 'check', str(PARENT_OVERLAY)],
                              capture_output=True, text=True, check=True)
base_before = (BASE.stat().st_size, BASE.stat().st_mtime_ns)
parent_before = (PARENT_OVERLAY.stat().st_size, PARENT_OVERLAY.stat().st_mtime_ns)
parent_info = json.loads(subprocess.check_output(
    ['qemu-img', 'info', '--output=json', str(PARENT_OVERLAY)], text=True))
assert parent_info['format'] == 'vmdk' and parent_info['virtual-size'] == 137438953472

subprocess.run(['qemu-img', 'create', '-f', 'vmdk', '-F', 'vmdk',
                '-b', PARENT_OVERLAY.name, OVERLAY.name],
               cwd=PARENT, check=True, capture_output=True, text=True)
VM_DIR.mkdir()
services = VM_DIR / SERVICES_SOURCE.name
utils = VM_DIR / 'monterey-opendirectory-searchcopy-utils.vmdk'
nvram = VM_DIR / f'{VM_NAME}.nvram'
for source, target in ((SERVICES_SOURCE, services), (UTILS_SOURCE, utils), (NVRAM_SOURCE, nvram)):
    shutil.copy2(source, target)

vmx = VM_DIR / f'{VM_NAME}.vmx'
text = TEMPLATE.read_text()
def set_value(key, value):
    global text
    text, count = re.subn(r'(?m)^' + re.escape(key) + r' = .*?$',
                          lambda _match: key + ' = "' + value + '"', text)
    assert count == 1, (key, count)

BS = chr(92)
set_value('displayName', 'ravynOS Monterey OpenDirectory search config multiuser test')
set_value('serial0.fileName', BS * 2 + '.' + BS + 'pipe' + BS + 'ravynos-' + VM_NAME)
set_value('RemoteDisplay.vnc.port', '5962')
set_value('sata0:0.fileName', services.name)
set_value('sata0:1.fileName', '..' + BS + 'monterey-actual-root-cachepath' + BS + OVERLAY.name)
set_value('sata0:2.fileName', utils.name)
set_value('nvram', nvram.name)
set_value('extendedConfigFile', VM_NAME + '.vmxf')
set_value('vmxstats.filename', VM_NAME + '.scoreboard')
raw_uuid = bytes([0x56, 0x4d]) + uuid.uuid4().bytes[2:]
formatted = ' '.join(f'{byte:02x}' for byte in raw_uuid[:8]) + '-' + ' '.join(f'{byte:02x}' for byte in raw_uuid[8:])
set_value('uuid.bios', formatted)
set_value('uuid.location', formatted)
vmx.write_text(text)

overlay_info = json.loads(subprocess.check_output(['qemu-img', 'info', '--output=json', str(OVERLAY)], text=True))
assert overlay_info.get('backing-filename') == PARENT_OVERLAY.name, overlay_info
assert 'guestOS = "other-64"' in text and 'firmware = "efi"' in text
assert 'numvcpus = "4"' in text and 'memsize = "8192"' in text
assert 'mks.enable3d = "FALSE"' in text and 'RemoteDisplay.vnc.port = "5962"' in text
assert services.name in text and OVERLAY.name in text
assert (BASE.stat().st_size, BASE.stat().st_mtime_ns) == base_before
assert (PARENT_OVERLAY.stat().st_size, PARENT_OVERLAY.stat().st_mtime_ns) == parent_before
overlay_check = subprocess.run(['qemu-img', 'check', str(OVERLAY)], capture_output=True, text=True, check=True)
files = [vmx, services, utils, nvram]
report = {
    'status': 'PREPARED; not started',
    'vm_name': VM_NAME,
    'vmx': str(vmx),
    'serial_pipe': r'\\.\pipe\ravynos-' + VM_NAME,
    'vnc_port': 5962,
    'guest_type': 'other-64',
    'firmware': 'efi',
    'vcpus': 4,
    'memory_mib': 8192,
    'svga_3d': False,
    'unlocker_used': False,
    'services_disk_source': str(SERVICES_SOURCE),
    'services_disk_sha256': sha(SERVICES_SOURCE),
    'root_base': str(BASE),
    'root_base_bytes': base_before[0],
    'root_base_mtime_ns': base_before[1],
    'root_base_unchanged': True,
    'root_parent_overlay': str(PARENT_OVERLAY),
    'root_parent_overlay_check': parent_check.stdout.strip(),
    'root_overlay': str(OVERLAY),
    'root_overlay_info': overlay_info,
    'root_overlay_check': overlay_check.stdout.strip(),
    'files': {str(path): {'bytes': path.stat().st_size, 'sha256': sha(path)} for path in files},
}
payload = json.dumps(report, indent=2) + '\n'
REPORT.write_text(payload)
WINDOWS_REPORT.write_text(payload)
print(payload)
