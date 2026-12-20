from pathlib import Path
import json
r=Path("/mnt/build/ravynOS")
c=json.loads((r/"logs/monterey-endpoint-owner-commands.json").read_text())
c.insert(3,"/cores/dispatch-timer-probe; /bin/echo TIMER_PROBE_EXIT=$?")
(r/"logs/monterey-spawn-timer-commands.json").write_text(json.dumps(c,indent=2)+"\n")
