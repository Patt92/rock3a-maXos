#!/usr/bin/env python3
from pathlib import Path
import subprocess
r=Path(__file__).resolve().parents[2];out=r/'arm64/build/qemu-pi5-core';log=r/'arm64/logs/qemu-pi5-build.log'
with log.open('w') as f:v=subprocess.run(['ninja','-j6','qemu-system-aarch64'],cwd=out,stdout=f,stderr=subprocess.STDOUT)
print('QEMU Pi5 core build exit',v.returncode);raise SystemExit(v.returncode)