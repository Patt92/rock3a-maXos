from pathlib import Path
r=Path("/mnt/build/ravynOS")
t=(r/"tools/build-dispatch-timer-probe.py").read_text().replace("dispatch-timer-probe","mac-v80-probe")
(r/"tools/build-mac-v80-probe.py").write_text(t)
