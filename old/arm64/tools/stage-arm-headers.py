#!/usr/bin/env python3
"""Copy missing public ARM headers into an ARM-only SDK overlay."""
from pathlib import Path
import shutil
r=Path(__file__).resolve().parents[2];x=r/'src/ravynos/Kernel/xnu';out=r/'arm64/build/user-include'
for src,dst in [('bsd/arm','arm'),('osfmk/mach/arm','mach/arm'),('libkern/libkern/arm','libkern/arm'),('libkern/libkern/arm64','libkern/arm64')]:
 target=out/dst;target.mkdir(parents=True,exist_ok=True)
 for h in (x/src).glob('*.h'):shutil.copy2(h,target/h.name)
shutil.copy2(x/'osfmk/arm/arch.h',out/'arm/arch.h')
print('ARM-only header overlay staged; shared SDK unchanged')