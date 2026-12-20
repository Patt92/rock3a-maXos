from pathlib import Path
import json
r=Path("/mnt/build/ravynOS")
c=json.loads((r/"logs/monterey-endpoint-owner-commands.json").read_text())[:3]
c+=["/cores/mac-v80-probe; /bin/echo MAC_V80_PROBE_EXIT=$?","/cores/task-read-probe; /bin/echo TASK_READ_EXIT=$?","/cores/proc-info-probe; /bin/echo PROC_INFO_EXIT=$?","/cores/iopol-probe; /bin/echo IOPOL_EXIT=$?","/sbin/halt"]
(r/"logs/monterey-mac-v80-commands.json").write_text(json.dumps(c,indent=2)+"\n")
