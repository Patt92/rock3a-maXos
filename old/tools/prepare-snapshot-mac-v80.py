from pathlib import Path
r=Path("/mnt/build/ravynOS");t=(r/"tools/snapshot-proc-ident-kernel.py").read_text().replace("proc-ident","mac-v80")
(r/"tools/snapshot-mac-v80-kernel.py").write_text(t)
