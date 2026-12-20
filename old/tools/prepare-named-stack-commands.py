from pathlib import Path
import json
r=Path('/mnt/build/ravynOS')
old=json.loads((r/'logs/monterey-protected-slice-retry-commands.json').read_text())
cmd=old[:2]+['/cores/service-observer /cores/observe.txt; /bin/echo OBSERVER_SPAWN_EXIT=$?','exit']
(r/'logs/monterey-named-stack-commands.json').write_text(json.dumps(cmd,indent=2)+'\n')
