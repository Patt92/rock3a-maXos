#!/usr/bin/env python3
"""Build the real pthread kernel component for static ARM64 integration."""
from pathlib import Path
import subprocess,json
r=Path(__file__).resolve().parents[2];x=r/'src/ravynos/Kernel/xnu';src=r/'src/ravynos/Kernel/Extensions/pthread';obj=r/'arm64/build/xnu';cfg=obj/'DEVELOPMENT_ARM64_BCM2837';sdk=r/'build/Developer/Platforms/ravynOS.platform/Developer/SDKs/ravynOS.sdk';out=r/'arm64/build/runtime/pthread';out.mkdir(parents=True,exist_ok=True)
stage=r/'arm64/build/sdk-stage'
kh=stage/'System/Library/Frameworks/Kernel.framework/Versions/A'
oldkh=sdk/'System/Library/Frameworks/Kernel.framework/Versions/A'
overlay=r/'arm64/build/pthread-include/pthread';overlay.mkdir(parents=True,exist_ok=True)
(overlay/'priority_private.h').write_bytes((x/'bsd/pthread/priority_private.h').read_bytes())
incs=[overlay.parent,src/'kern',src,r/'src/ravynos/Libraries/Libsystem',r/'src/ravynos/Libraries/Libsystem/private',kh/'PrivateHeaders',kh/'Headers',stage/'usr/local/include',stage/'usr/include',oldkh/'PrivateHeaders',oldkh/'Headers',sdk/'usr/include',sdk/'usr/local/include',sdk/'usr/local/include/kernel']
flags=['/usr/bin/clang','-target','aarch64-apple-darwin19.6','-mcpu=cortex-a53','-mkernel','-ffreestanding','-fno-stack-protector','-fno-common','-O2','-std=gnu11','--sysroot='+str(sdk),'-Darm64','-DARM64','-D__ARM64__','-DLP64','-DPAGE_SIZE_FIXED','-fblocks','-fno-strict-aliasing','-DKERNEL=1','-DKERNEL_PRIVATE=1','-DXNU_KERNEL_PRIVATE=1','-DMACH_KERNEL_PRIVATE=1','-DARM64_BOARD_CONFIG_BCM2837','-DABSOLUTETIME_SCALAR_TYPE','-DNEEDS_SCHED_CALL_T','-DPRIVATE=1','-D__PTHREAD_EXPOSE_INTERNALS__','-D_LIBC_NO_FEATURE_VERIFICATION','-Dpthread_kern=ravyn_pthread_callbacks','-Dcurrent_uthread=ravyn_pthread_current_uthread','-include',str(r/'arm64/build/include/TargetConditionals.h'),'-include','pexpert/pexpert.h','-Wno-sign-conversion','-Wno-int-conversion','-Werror=implicit-function-declaration','-Wno-incompatible-library-redeclaration','-Wno-undef-prefix','-Wno-deprecated-declarations']+['-I'+str(p) for p in incs]
commands=[];objects=[]
with (r/'arm64/logs/pthread-build.log').open('w') as log:
 for name in ['kern_init','kern_support','kern_synch','pthread-static-start']:
  o=out/(name+'.o');cmd=flags+['-c',str((r/'arm64/tools' if name=='pthread-static-start' else src)/(name+'.c')),'-o',str(o)];commands.append(cmd);v=subprocess.run(cmd,stdout=log,stderr=subprocess.STDOUT)
  if v.returncode:
   (r/'arm64/logs/pthread-build-commands.json').write_text(json.dumps(commands,indent=2));print('pthread compile failed:',name,'see arm64/logs/pthread-build.log');raise SystemExit(v.returncode)
  objects.append(str(o))
 subprocess.run(['/usr/bin/llvm-ar','rcs',str(out/'libpthread_kernel.a')]+objects,stdout=log,stderr=subprocess.STDOUT,check=True)
(r/'arm64/logs/pthread-build-commands.json').write_text(json.dumps(commands,indent=2));print('Built real ARM64 pthread kernel component')