#!/usr/bin/env python3
"""Sequential builds with logs; --clean is required after compiler flag changes."""
from pathlib import Path
import argparse, subprocess
root = Path(__file__).resolve().parent.parent
parser = argparse.ArgumentParser()
parser.add_argument("--clean", action="store_true")
args = parser.parse_args()
if args.clean:
    for path in (root / "build/obj").rglob("*.o"):
        path.unlink()
subprocess.run(["python3", str(root / "tools/build-kmod.py")], check=True)
for name in ("AppleAPIC", "AppleFileSystemDriver", "AppleIntelPIIXATA", "IOATAFamily",
        "IOPCIFamily", "IOACPIFamily", "IOStorageFamily", "RavynAHCIPort", "msdosfs",
        "hfs", "hfs/hfs_encodings", "pthread", "corecrypto", "IOGraphics",
        "AppleI386PCI", "IOHIDFamily", "ApplePS2Controller"):
    logfile = root / "logs" / ("rebuild-" + name.replace("/", "-") + ".log")
    print("Building", name, flush=True)
    with logfile.open("w") as log:
        result = subprocess.run(["bash", str(root / "tools/build-kext.sh"), name],
                                stdout=log, stderr=subprocess.STDOUT)
    if result.returncode:
        raise SystemExit(f"Build failed: {name}; see {logfile}")
