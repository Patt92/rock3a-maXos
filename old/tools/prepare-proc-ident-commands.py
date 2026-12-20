from pathlib import Path
import json
r=Path("/mnt/build/ravynOS")
c=json.loads((r/"logs/monterey-endpoint-owner-commands.json").read_text())[:3]
c+=["/cores/task-read-probe; /bin/echo TASK_READ_EXIT=$?","/cores/proc-info-probe; /bin/echo PROC_INFO_EXIT=$?","/cores/iopol-probe; /bin/echo IOPOL_EXIT=$?","/cores/notifyd-sandbox-probe; /bin/echo NOTIFYD_SANDBOX_DIAGNOSTIC_EXIT=$?","/sbin/halt"]
(r/"logs/monterey-proc-ident-commands.json").write_text(json.dumps(c,indent=2)+"\n")
