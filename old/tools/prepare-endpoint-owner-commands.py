from pathlib import Path
import json
r=Path('/mnt/build/ravynOS');cmd=json.loads((r/'logs/monterey-named-stack-commands.json').read_text())
cmd.insert(1,'/usr/sbin/sysctl -w kern.msgbuf=131072')
(r/'logs/monterey-endpoint-owner-commands.json').write_text(json.dumps(cmd,indent=2)+'\n')
