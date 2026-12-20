import glob
import hashlib
import os

files = sorted(glob.glob("/mnt/build/ravynOS/arm64/logs/arm-bigsur-install-run-03-*.png"))
for f in files:
    h = hashlib.sha256(open(f, "rb").read()).hexdigest()[:12]
    print(f"{os.path.basename(f):45s} {os.path.getsize(f):8d} {h}")
