#!/usr/bin/env python3
"""Build real ARM destructor registry."""
from pathlib import Path
import subprocess
r=Path(__file__).resolve().parents[2];src=r/'arm64/tools/cxa-runtime.c';out=r/'arm64/build/runtime/cxa';out.mkdir(parents=True,exist_ok=True)
sdk=r/'build/Developer/Platforms/ravynOS.platform/Developer/SDKs/ravynOS.sdk'
subprocess.run(['/usr/bin/clang','-target','aarch64-apple-darwin19.6','-mcpu=cortex-a53','-ffreestanding','-fno-stack-protector','-O2','--sysroot='+str(sdk),'-I'+str(r/'arm64/build/user-include'),'-c',str(src),'-o',str(out/'cxa-runtime.o')],check=True)
subprocess.run(['/usr/bin/llvm-ar','rcs',str(out/'libcxa_kernel.a'),str(out/'cxa-runtime.o')],check=True)
print('Built ARM64 CXA registry for Cortex-A53')