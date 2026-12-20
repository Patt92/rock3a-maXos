from pathlib import Path
import json
r=Path('/mnt/build/ravynOS');old=json.loads((r/'logs/monterey-protected-slice-retry-commands.json').read_text())
cmd=old[:2]+['/cores/dispatch-mach-probe; /bin/echo DISPATCH_PEEK_PROBE_EXIT=$?','/sbin/halt']
(r/'logs/monterey-syncpeek-commands.json').write_text(json.dumps(cmd,indent=2)+'\n')
