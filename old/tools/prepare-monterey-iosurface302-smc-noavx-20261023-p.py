#!/usr/bin/env python3
"""Prepare an isolated COW to test whether a real UID 501 account enables login UI."""
from pathlib import Path
import hashlib, json, re, shutil, subprocess, uuid

ROOT = Path('/mnt/build/ravynOS')
WIN = Path('/mnt/c/Users/Whoever/Documents/ravynOS')
VMWARE = WIN / 'vmware'
PARENT_DIR = VMWARE / 'monterey-actual-root-cachepath'
SOURCE_NAME = 'monterey-stackshot-session-20261023-j'
VM_NAME = 'monterey-iosurface302-smc-noavx-20261023-p'
SOURCE_VM = VMWARE / SOURCE_NAME
VM_DIR = VMWARE / VM_NAME
TEMPLATE = SOURCE_VM / f'{SOURCE_NAME}.vmx'
NVRAM_SOURCE = SOURCE_VM / f'{SOURCE_NAME}.nvram'
SERVICES_SOURCE = ROOT / 'images/services-monterey-iosurface302-smc-noavx-20261023-p.vmdk'
ROOT_PARENT = PARENT_DIR / f'monterey-root-{SOURCE_NAME}.vmdk'
ROOT_OVERLAY = PARENT_DIR / f'monterey-root-{VM_NAME}.vmdk'
SERVICES_NAME = f'services-{VM_NAME}.vmdk'
REPORT = ROOT / 'logs' / f'{VM_NAME}-vm.json'
WIN_REPORT = WIN / 'logs' / REPORT.name
VNC_PORT = 6010

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def run(*args, cwd=None):
    return subprocess.run(list(map(str, args)), cwd=cwd, check=True, capture_output=True, text=True)

for path in (TEMPLATE, NVRAM_SOURCE, SERVICES_SOURCE, ROOT_PARENT):
    assert path.is_file(), f'missing input: {path}'
for path in (REPORT, WIN_REPORT):
    assert not path.exists(), f'refusing to overwrite: {path}'
resume_partial = VM_DIR.exists() or ROOT_OVERLAY.exists()
if resume_partial:
    assert VM_DIR.is_dir() and ROOT_OVERLAY.is_file()
    expected_files = {f'{VM_NAME}.vmx', f'{VM_NAME}.nvram', SERVICES_NAME}
    assert {p.name for p in VM_DIR.iterdir()} == expected_files
    partial_info = json.loads(run('qemu-img', 'info', '--output=json', ROOT_OVERLAY).stdout)
    assert partial_info.get('backing-filename') == ROOT_PARENT.name, partial_info
    run('qemu-img', 'check', ROOT_OVERLAY)
else:
    assert not VM_DIR.exists() and not ROOT_OVERLAY.exists()
print('validated inputs and VNC port selection', flush=True)
parent_check = run('qemu-img', 'check', ROOT_PARENT)
parent_info = json.loads(run('qemu-img', 'info', '--output=json', ROOT_PARENT).stdout)
assert parent_info['format'] == 'vmdk' and parent_info['virtual-size'] == 137438953472
parent_before = (ROOT_PARENT.stat().st_size, ROOT_PARENT.stat().st_mtime_ns, sha(ROOT_PARENT))
source_text = TEMPLATE.read_text(encoding='utf-8')
assert 'guestOS = "other-64"' in source_text and 'firmware = "efi"' in source_text
assert 'mks.enable3d = "FALSE"' in source_text and 'numvcpus = "4"' in source_text
assert f'services-{SOURCE_NAME}.vmdk' in source_text
assert f'monterey-root-{SOURCE_NAME}.vmdk' in source_text
if not resume_partial:
    print('creating isolated child from verified parent', flush=True)
    run('qemu-img', 'create', '-f', 'vmdk', '-F', 'vmdk', '-b', ROOT_PARENT.name, ROOT_OVERLAY.name, cwd=PARENT_DIR)
    VM_DIR.mkdir()
    shutil.copy2(NVRAM_SOURCE, VM_DIR / f'{VM_NAME}.nvram')
    shutil.copy2(SERVICES_SOURCE, VM_DIR / SERVICES_NAME)
else:
    print('resuming the verified partial COW preparation', flush=True)
vmx = VM_DIR / f'{VM_NAME}.vmx'
text = source_text
BS = chr(92)
def set_value(key, value):
    global text
    text, count = re.subn(r'(?m)^' + re.escape(key) + r' = .*?$', lambda _m: key + ' = "' + value + '"', text)
    assert count == 1, (key, count)
set_value('displayName', 'ravynOS Monterey IOSurface 302.15 kernel backport')
set_value('serial0.fileName', BS * 2 + '.' + BS + 'pipe' + BS + 'ravynos-' + VM_NAME)
set_value('RemoteDisplay.vnc.port', str(VNC_PORT))
set_value('sata0:0.fileName', SERVICES_NAME)
set_value('sata0:1.fileName', '..' + BS + PARENT_DIR.name + BS + ROOT_OVERLAY.name)
set_value('nvram', VM_NAME + '.nvram')
set_value('extendedConfigFile', VM_NAME + '.vmxf')
set_value('vmxstats.filename', VM_NAME + '.scoreboard')
raw_uuid = bytes([0x56, 0x4d]) + uuid.uuid4().bytes[2:]
formatted = ' '.join(f'{b:02x}' for b in raw_uuid[:8]) + '-' + ' '.join(f'{b:02x}' for b in raw_uuid[8:])
set_value('uuid.bios', formatted)
set_value('uuid.location', formatted)

# Standard VMware virtual-CPU masks: disable AVX-dependent ISA flags.
for cpu_key, cpu_value in {'cpuid.1.ecx': '--00:----:----:----:---0:----:----:----', 'cpuid.7.ebx': '00-0:00--:--0-:--00:----:----:--0-:----', 'cpuid.7.ecx': '----:----:----:----:-0-0:000-:-0--:--0-', 'cpuid.7.edx': '----:----:0---:----:----:---0:----:00--'}.items():
    assert not re.search(r"(?m)^"+re.escape(cpu_key)+r" =",text)
    text += cpu_key+' = "'+cpu_value+'"\n'
vmx.write_text(text, encoding='utf-8')
overlay_info = json.loads(run('qemu-img', 'info', '--output=json', ROOT_OVERLAY).stdout)
overlay_check = run('qemu-img', 'check', ROOT_OVERLAY)
assert overlay_info.get('backing-filename') == ROOT_PARENT.name
assert parent_before == (ROOT_PARENT.stat().st_size, ROOT_PARENT.stat().st_mtime_ns, sha(ROOT_PARENT))
assert f'RemoteDisplay.vnc.port = "{VNC_PORT}"' in text
source_report = json.loads((WIN / 'logs' / 'monterey-windowserver-loginwindow-sample-20261022-f-vm.json').read_text())
assert ' -s' in source_report.get('boot_args', '')
files = [vmx, VM_DIR / f'{VM_NAME}.nvram', VM_DIR / SERVICES_NAME, ROOT_OVERLAY]
report = {
    'status': 'PREPARED; not started', 'vm_name': VM_NAME, 'vmx': str(vmx),
    'serial_pipe': BS * 2 + '.' + BS + 'pipe' + BS + 'ravynos-' + VM_NAME,
    'vnc_port': VNC_PORT, 'stock_vmware': True, 'unlocker_used': False, 'cpu_masks': {'cpuid.1.ecx': '--00:----:----:----:---0:----:----:----', 'cpuid.7.ebx': '00-0:00--:--0-:--00:----:----:--0-:----', 'cpuid.7.ecx': '----:----:----:----:-0-0:000-:-0--:--0-', 'cpuid.7.edx': '----:----:0---:----:----:---0:----:00--'},
    'firmware': 'EFI', 'guest_type': 'other-64', 'vcpus': 4, 'memory_mib': 4096, 'svga_3d': False,
    'root_parent': str(ROOT_PARENT), 'root_parent_info': parent_info, 'root_parent_check': parent_check.stdout.strip(),
    'root_overlay': str(ROOT_OVERLAY), 'root_overlay_info': overlay_info, 'root_overlay_check': overlay_check.stdout.strip(),
    'source_vm': str(TEMPLATE), 'services_disk_source': str(SERVICES_SOURCE),
    'files': {str(path): {'bytes': path.stat().st_size, 'sha256': sha(path)} for path in files},
    'experiment': 'Fresh COW of preserved J, native IOSurface 302.15 with eleven actual kernel providers, task-token MAC slot 99, and restored framebuffer close-work handshake. Test real surfaces and task tokens before/after multiuser startup.'
}
payload = json.dumps(report, indent=2) + '\n'
REPORT.write_text(payload, encoding='utf-8')
WIN_REPORT.write_text(payload, encoding='utf-8')
if Path(__file__).resolve() != (ROOT / 'tools' / Path(__file__).name).resolve():
    shutil.copy2(Path(__file__), ROOT / 'tools' / Path(__file__).name)
print(payload)
