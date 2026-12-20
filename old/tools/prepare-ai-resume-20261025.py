"""Prepare a fresh, filesystem-checked restart of the existing AI experiment."""
from pathlib import Path
import ast
import json
import shutil

root = Path(r'C:\Users\Whoever\Documents\ravynOS')
source = root / 'tools/install-monterey-protected-meta-20261025-ai.py'
target = root / 'tools/resume-monterey-protected-meta-20261025-ai.py'
assert not target.exists(), target
text = source.read_text()
start = text.index('commands.extend([')
end = text.index('for c in commands:\n', start)
text = text[:start] + "commands.extend(['/cores/exception-protected-native-probe-v2', '/bin/sync'])\n" + text[end:]
old = "p=/private/var/run/com.apple.logind.didRunThisBoot; test -f \"$p\" && test ! -L \"$p\" && test \"$(/usr/bin/stat -f %z \"$p\")\" = 0 && /bin/rm \"$p\" && echo LOGIND_STALE_BOOT_MARKER_REMOVED"
new = "p=/private/var/run/com.apple.logind.didRunThisBoot; if test -e \"$p\"; then test -f \"$p\" && test ! -L \"$p\" && test \"$(/usr/bin/stat -f %z \"$p\")\" = 0 && /bin/rm \"$p\" && echo LOGIND_STALE_BOOT_MARKER_REMOVED; else echo LOGIND_BOOT_MARKER_ABSENT; fi"
assert old in text
text = text.replace(old, new)
ast.parse(text)
target.write_text(text)
queue = [
    {'id': 'power_ai_resume', 'command': '/usr/bin/caffeinate -dims > /cores/caffeinate-ai-resume.log 2>&1 & echo CAFFEINATE_PID=$!; /usr/bin/pmset -a sleep 0 displaysleep 0 disksleep 0'},
    {'id': 'session_state_ai_resume', 'command': '/usr/sbin/sysctl hw.optional.avx1_0 hw.optional.avx2_0; /bin/ps -axo pid,ppid,stat,comm | /usr/bin/egrep "Setup Assistant|loginwindow|WindowServer|logind|Dock|SystemUIServer"'},
]
(root / 'build/monterey-protected-meta-20261025-ai-resume-commands.json').write_text(json.dumps(queue, indent=2) + '\n')
vm = root / 'vmware/monterey-protected-meta-20261025-ai'
shutil.copy2(vm / 'vmware.log', root / 'logs/monterey-protected-meta-20261025-ai-before-host-restart-vmware.log')
print('Fresh restart installer prepared; native fsck and all 24 protected-exception checks required before multiuser.')
