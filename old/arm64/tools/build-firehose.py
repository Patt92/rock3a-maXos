#!/usr/bin/env python3
from pathlib import Path
import subprocess,json
r=Path(__file__).resolve().parents[2]
x=r/'src/ravynos/Kernel/xnu';sdk=r/'build/Developer/Platforms/ravynOS.platform/Developer/SDKs/ravynOS.sdk';out=r/'arm64/build/runtime/firehose';out.mkdir(parents=True,exist_ok=True)
incs=[r/'arm64/build/xnu/DEVELOPMENT_ARM64_BCM2837/osfmk/DEVELOPMENT',x/'pexpert',r/'src/ravynos/Libraries/Libsystem/private',r/'arm64/build/xnu/EXPORT_HDRS/osfmk',r/'arm64/build/xnu/EXPORT_HDRS/bsd',r/'arm64/build/xnu/EXPORT_HDRS/libkern',x/'osfmk',x/'libkern',x/'libkern/firehose',x/'bsd',x/'EXTERNAL_HEADERS',r/'arm64/build/user-include',sdk/'usr/include',sdk/'usr/local/include',sdk/'usr/local/include/kernel']
cmd=['/usr/bin/clang','-target','aarch64-apple-darwin19.6','-mcpu=cortex-a53','-mkernel','-ffreestanding','-fno-stack-protector','-O2','--sysroot='+str(sdk),'-DKERNEL=1','-DKERNEL_PRIVATE=1','-DARM64_BOARD_CONFIG_BCM2837','-DDISPATCH_USE_DTRACE=0','-DOS_ATOMIC_CONFIG_MEMORY_ORDER_DEPENDENCY=1','-DOS_ATOMIC_CONFIG_STARVATION_FREE_ONLY=0','-include',str(r/'arm64/build/include/TargetConditionals.h'),'-Wno-packed','-Wno-sign-conversion','-Wno-cast-align']+['-I'+str(p) for p in incs]+['-c',str(r/'src/ravynos/Libraries/Libsystem/libdispatch/src/firehose/firehose_buffer.c'),'-o',str(out/'firehose_buffer.o')]
(r/'arm64/logs/firehose-command.json').write_text(json.dumps(cmd,indent=2)+'\n')
subprocess.run(cmd,check=True)
subprocess.run(['/usr/bin/llvm-ar','rcs',str(out/'libfirehose_kernel.a'),str(out/'firehose_buffer.o')],check=True)
print('Built real ARM64 firehose library; no architecture shim/stub object')
