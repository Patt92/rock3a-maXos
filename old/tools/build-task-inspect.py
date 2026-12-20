#!/usr/bin/env python3
"""Build the Mach state diagnostic; does not change a VM or claim app compatibility."""
from pathlib import Path
import os, subprocess
root=Path(__file__).resolve().parent.parent
tc=root/'build/Toolchains/Default.xctoolchain'
sdk=root/'build/Developer/Platforms/ravynOS.platform/Developer/SDKs/ravynOS.sdk'
env=os.environ.copy()
env['LD_LIBRARY_PATH']=str(root/'build/host/lib')+':'+str(tc/'usr/lib')
subprocess.run([str(tc/'usr/bin/clang'),'-target','x86_64-apple-darwin19.6','-isysroot',str(sdk),'--ld-path='+str(tc/'usr/bin/ld64'),str(root/'tools/task-inspect.c'),'-o',str(root/'build/task-inspect'),'-mmacosx-version-min=10.15'],env=env,check=True)
