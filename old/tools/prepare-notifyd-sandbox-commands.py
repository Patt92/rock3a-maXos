from pathlib import Path
import json
r=Path("/mnt/build/ravynOS")
c=json.loads((r/"logs/monterey-endpoint-owner-commands.json").read_text())[:3]
c+=["/cores/notifyd-sandbox-probe; /bin/echo NOTIFYD_SANDBOX_DIAGNOSTIC_EXIT=$?","/sbin/halt"]
(r/"logs/monterey-notifyd-sandbox-commands.json").write_text(json.dumps(c,indent=2)+"\n")
