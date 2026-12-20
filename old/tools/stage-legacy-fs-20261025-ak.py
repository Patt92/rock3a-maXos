from pathlib import Path
import ast
import hashlib
import json
import re
import shutil

r = Path('/mnt/build/ravynOS')
w = Path('/mnt/c/Users/Whoever/Documents/ravynOS')
name = 'monterey-legacy-fs-20261025-ak'
log = (w / 'logs/monterey-desktop-coteditor-20261025-aj-serial.raw').read_bytes().replace(b'\r', b'').decode(errors='replace')
tail = log[log.rfind('RAVYN_CMD_BEGIN:aj_clean_kernel_handoff'):]
assert 'AJ_NVRAM_SYNC_EXIT=0' in tail and 'CPU halted' in tail
vmx = w / 'vmware' / name / (name + '.vmx')
text = vmx.read_text()
assert not re.search(r'(?m)^cpuid\.[0-9]', text)
if 'sata0:2.' not in text:
    text += '\nsata0:2.present = "TRUE"\nsata0:2.fileName = "..\\..\\images\\monterey-coteditor-payload-20261025-aj.vmdk"\nsata0:2.deviceType = "disk"\nsata0:2.mode = "independent-nonpersistent"\n'
assert 'monterey-coteditor-payload-20261025-aj.vmdk' in text
text = re.sub(r'(?m)^displayName = .*$', 'displayName = "ravynOS Monterey prelinked filesystem startup test"', text)
vmx.write_text(text)
installer = (w / 'tools/resume-monterey-protected-meta-20261025-ai.py').read_text()
ast.parse(installer)
relative = Path('tools/install-' + name + '.py')
for base in (r, w):
    (base / relative).write_text(installer)
queue = [
    {'id': 'power_ak', 'command': '/usr/bin/caffeinate -dims > /cores/caffeinate-ak.log 2>&1 & echo CAFFEINATE_PID=$!; /usr/bin/pmset -a sleep 0 displaysleep 0 disksleep 0'},
    {'id': 'media_mounts_ak', 'command': '/sbin/mount; /usr/sbin/ioreg -r -c IOMedia -l'},
    {'id': 'persisted_chess_ak', 'command': '/usr/bin/shasum -a 256 /Users/ravynlab/Documents/ravynos-monterey-chess-proof.game; /usr/sbin/sysctl hw.optional.avx1_0 hw.optional.avx2_0'},
]
(w / ('build/' + name + '-commands.json')).write_text(json.dumps(queue, indent=2) + '\n')
relative = Path('logs/' + name + '-vm.json')
report = json.loads((w / relative).read_text())
report['experiment'] = 'Fresh COW of cleanly halted AJ cold desktop. New kernel starts actual prelinked pure filesystem modules within existing authenticated kernelmanagerd_legacy handoff. No collection/DriverKit success fabrication; failure keeps startup pending. Native fsck/surface/task/protected preflight mandatory. Same separate publisher CotEditor4.0.9 FAT payload, actual media/mount verification next. AVX enabled.'
report['vmx_sha256_after_payload'] = hashlib.sha256(vmx.read_bytes()).hexdigest()
for base in (r, w):
    (base / relative).write_text(json.dumps(report, indent=2) + '\n')
shutil.copy2(w / 'tools/stage-legacy-fs-20261025-ak.py', r / 'tools/stage-legacy-fs-20261025-ak.py')
shutil.copy2(w / 'logs/monterey-desktop-coteditor-20261025-aj-serial.raw', r / 'logs/monterey-desktop-coteditor-20261025-aj-serial.raw')
print('AK validated; clean cold-desktop AJ preserved, genuine filesystem startup test ready.')
