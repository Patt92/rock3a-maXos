from pathlib import Path
r=Path("/mnt/build/ravynOS")
t=(r/"tools/build-dispatch-timer-probe.py").read_text().replace("dispatch-timer-probe","notifyd-sandbox-probe")
(r/"tools/build-notifyd-sandbox-probe.py").write_text(t)
