"""Stage an isolated cold desktop/app test from the cleanly halted AI parent."""
from pathlib import Path
import ast
import hashlib
import json
import re
import shutil

r = Path('/mnt/build/ravynOS')
w = Path('/mnt/c/Users/Whoever/Documents/ravynOS')
name = 'monterey-desktop-coteditor-20261025-aj'
log = (w / 'logs/monterey-protected-meta-20261025-ai-resume-serial.raw').read_bytes().replace(b'\r', b'').decode(errors='replace')
tail = log[log.rfind('RAVYN_CMD_BEGIN:desktop_ai_clean_handoff'):]
assert 'AI_HANDOFF_NVRAM_EXIT=0' in tail and 'unmount initiated on MontereyLab' in tail and 'CPU halted' in tail
vm = w / 'vmware' / name
vmx = vm / (name + '.vmx')
text = vmx.read_text()
assert not re.search(r'(?m)^cpuid\.[0-9]', text)
assert 'sata0:2.' not in text and 'numvcpus = "4"' in text
payload = w / 'images/monterey-coteditor-payload-20261025-aj.vmdk'
assert hashlib.sha256(payload.read_bytes()).hexdigest() == '139493c9864579be97daf3ca5a06adf82027950113067ddab5312e02dfe10a71'
text += '\nsata0:2.present = "TRUE"\nsata0:2.fileName = "..\\..\\images\\monterey-coteditor-payload-20261025-aj.vmdk"\nsata0:2.deviceType = "disk"\nsata0:2.mode = "independent-nonpersistent"\n'
text = re.sub(r'(?m)^displayName = .*$', 'displayName = "ravynOS Monterey desktop and downloaded CotEditor test"', text)
vmx.write_text(text)
source = (w / 'tools/resume-monterey-protected-meta-20261025-ai.py').read_text()
assert "commands.extend(['/cores/exception-protected-native-probe-v2', '/bin/sync'])" in source
ast.parse(source)
relative = Path('tools/install-' + name + '.py')
for base in (r, w):
    (base / relative).write_text(source)
queue = [
    {'id': 'power_aj', 'command': '/usr/bin/caffeinate -dims > /cores/caffeinate-aj.log 2>&1 & echo CAFFEINATE_PID=$!; /usr/bin/pmset -a sleep 0 displaysleep 0 disksleep 0'},
    {'id': 'media_aj', 'command': '/usr/sbin/ioreg -r -c IOMedia -l'},
    {'id': 'persisted_chess_aj', 'command': '/usr/bin/shasum -a 256 /Users/ravynlab/Documents/ravynos-monterey-chess-proof.game; /bin/ls -l /private/var/db/.AppleSetupDone'},
]
(w / ('build/' + name + '-commands.json')).write_text(json.dumps(queue, indent=2) + '\n')
relative = Path('logs/' + name + '-vm.json')
report = json.loads((w / relative).read_text())
report['experiment'] = 'Fresh cold COW of cleanly halted, actually interactive AI Monterey desktop. Same AVX-enabled kernel/cache/native EFI. Validate fsck, real protected protocol/surface/task probes, persisted native Chess file and genuine password login. Attach separately copied unchanged publisher CotEditor4.0.9 FAT payload; first identify media and test actual read-only filesystem support before mounting/installing. No app success claimed before execution.'
report['payload'] = str(payload)
report['payload_mode'] = 'independent-nonpersistent; native mount must initially be read-only'
report['vmx_sha256_after_payload'] = hashlib.sha256(vmx.read_bytes()).hexdigest()
report['validated_installer_sha256'] = hashlib.sha256(source.encode()).hexdigest()
for base in (r, w):
    (base / relative).write_text(json.dumps(report, indent=2) + '\n')
shutil.copy2(w / 'logs/monterey-protected-meta-20261025-ai-resume-serial.raw', r / 'logs/monterey-protected-meta-20261025-ai-resume-serial.raw')
print('AJ validated installer, four-core AVX configuration and separate publisher payload staged. AI remains stopped/immutable.')
