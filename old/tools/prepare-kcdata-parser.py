#!/usr/bin/env python3
"""Apply the reviewed Python3 port to the pinned kernel's KCDATA parser."""
from pathlib import Path
import subprocess
root=Path(__file__).resolve().parent.parent
with (root/'patches/kcdata-python314.patch').open('rb') as patch:
 subprocess.run(['patch','--batch','-o',str(root/'build/kcdata-python314.py'),str(root/'src/ravynos/Kernel/xnu/tools/lldbmacros/kcdata.py')],stdin=patch,check=True)
