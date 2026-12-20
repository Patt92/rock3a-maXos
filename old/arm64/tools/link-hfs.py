from pathlib import Path
import shutil,subprocess
r=Path('/mnt/build/ravynOS');a=r/'arm64'
# Preserve the accepted crypto checkpoint before linking a new filesystem.
shutil.copy2(a/'build/xnu/DEVELOPMENT_ARM64_BCM2837/kernel.development.bcm2837.unstripped',a/'images/pi5-crypto-01/kernel.arm64.unstripped')
shutil.copy2(a/'logs/kernel-build.log',a/'logs/kernel-build-pi5-crypto-01.log')
p=a/'tools/build-kernel.py';s=p.read_text();needle='str(root/"arm64/build/runtime/bootstrap-crypto/libbootstrap_crypto.a")';assert s.count(needle)==1;s=s.replace(needle,needle+'+" -Wl,-force_load,"+str(root/"arm64/build/runtime/hfs/libhfs_kernel.a")');p.write_text(s)
p=r/'src/ravynos/Kernel/xnu/iokit/KernelConfigTables.cpp';before=a/'build/source-before/KernelConfigTables-before-hfs.cpp';shutil.copy2(p,before);s=p.read_text();needle='    "   },"\n#endif';assert s.count(needle)==1;s=s.replace(needle,'''    "   },"
    "   {"
    "     'IOClass' = com_apple_filesystems_hfs;"
    "     'IOProviderClass' = IOResources;"
    "     'IOMatchCategory' = com_apple_filesystems_hfs;"
    "     'IOResourceMatch' = IOBSD;"
    "   },"
#endif''');p.write_text(s)
(a/'docs/arm-hfs-personality.patch').write_text(subprocess.run(['diff','-u',str(before),str(p)],capture_output=True,text=True).stdout)