#!/usr/bin/env python3
"""Build XNU with the project's released cross toolchain and local SDK."""
from pathlib import Path
import argparse, os, plistlib, shutil, subprocess
root=Path(__file__).resolve().parents[2]
parser=argparse.ArgumentParser()
parser.add_argument("target",choices=["installhdrs","all","install","build"],default="all",nargs="?")
parser.add_argument("--with-iographics",action="store_true",help="Link experimental static ARM graphics and matching personality data")
parser.add_argument("--with-iohid", action="store_true", help="Link the ARM IOHIDSystem into the graphics kernel")
parser.add_argument("--with-iosurface", action="store_true", help="Link the ARM Recovery packed IOSurface service")
parser.add_argument("--with-recovery-ram-disk", action="store_true", help="Link the opt-in ARM Recovery volatile IOKit test disk")
options=parser.parse_args()
if options.with_iohid and not options.with_iographics:
    parser.error("--with-iohid requires --with-iographics")
if options.with_iosurface and not options.with_iographics:
    parser.error("--with-iosurface requires --with-iographics")
if options.with_recovery_ram_disk and not options.with_iosurface:
    parser.error("--with-recovery-ram-disk requires --with-iosurface")
src=root/"src/ravynos/Kernel/xnu"
sdk=root/"build/Developer/Platforms/ravynOS.platform/Developer/SDKs/ravynOS.sdk"
tc=root/"build/Toolchains/Default.xctoolchain"
obj=root/"arm64/build/xnu"
obj.mkdir(parents=True,exist_ok=True)
driverkit = obj/"DEVELOPMENT_ARM64_BCM2837/iokit/DriverKit"
driverkit.mkdir(parents=True,exist_ok=True)
for header in (src/"iokit/DriverKit").glob("*.h"):
    shutil.copy2(header,driverkit/header.name)
generated = obj/"DEVELOPMENT_ARM64_BCM2837/iokit/DEVELOPMENT/DriverKit"
generated.mkdir(parents=True,exist_ok=True)
for implementation in (src/"iokit/DriverKit").glob("*.iig.cpp"):
    shutil.copy2(implementation,generated/implementation.name)
# The released shell wrapper assumes macOS /usr/bin/arch; keep its Linux
# adaptation project-local, with MIGCOM and MIGCC passed explicitly below.
mig = root/"arm64/build/host/bin/mig-linux"
mig.parent.mkdir(parents=True,exist_ok=True)
mig.write_text((tc/"usr/bin/mig").read_text().replace("arch=`/usr/bin/arch`", "arch=arm64"))
mig.chmod(0o755)
migcc = root/"arm64/build/host/bin/clang-darwin-arm64"
migcc.write_text('#!/bin/sh\nexec "'+"/usr/bin/clang"+'" -target aarch64-apple-darwin19.6 -mcpu=cortex-a53 "$@"\n')
migcc.chmod(0o755)
# ARM-only overlay for an old external header that predates AArch64.
# Keep the shared x86 source/SDK unchanged.
arm_include = root/"arm64/build/include"
arm_include.mkdir(parents=True, exist_ok=True)
legacy = (src/"EXTERNAL_HEADERS/TargetConditionals.h").read_text()
arm_branch = """     #elif defined(__arm64__) || defined(__aarch64__)
        #define TARGET_CPU_PPC          0
        #define TARGET_CPU_PPC64        0
        #define TARGET_CPU_68K          0
        #define TARGET_CPU_X86          0
        #define TARGET_CPU_X86_64       0
        #define TARGET_CPU_ARM          0
        #define TARGET_CPU_ARM64        1
        #define TARGET_CPU_MIPS         0
        #define TARGET_CPU_SPARC        0
        #define TARGET_CPU_ALPHA        0
        #define TARGET_RT_MAC_CFM       0
        #define TARGET_RT_MAC_MACHO     1
        #define TARGET_RT_LITTLE_ENDIAN 1
        #define TARGET_RT_BIG_ENDIAN    0
        #define TARGET_RT_64_BIT        1
"""
assert legacy.count("     #elif defined(__arm__)") == 1
(arm_include/"TargetConditionals.h").write_text(legacy.replace("     #elif defined(__arm__)", arm_branch+"     #elif defined(__arm__)"))
force_header = " -include " + str(arm_include/"TargetConditionals.h")
args=["make","-C",str(src),"-j6",options.target]
variables={
"LD_KERNEL_ARCHIVES":str(root/"arm64/build/runtime/firehose/libfirehose_kernel.a")+" "+str(root/"arm64/build/runtime/cxa/libcxa_kernel.a")+" "+str(root/"arm64/build/runtime/pthread/libpthread_kernel.a")+" "+str(root/"arm64/build/runtime/bootstrap-crypto/libbootstrap_crypto.a")+" -Wl,-force_load,"+str(root/"arm64/build/runtime/hfs/libhfs_kernel.a"),
"CLANG_PROFILE_RUNTIME":str(root/"arm64/build/runtime/profile/libclang_rt.profile_osx.a"),"TOOLCHAIN":str(tc),"PLATFORM":"MacOSX","BUILD_LTO":"0","BUILD_PROFILE":"0","BUILD_WERROR":"0","DO_CTFMERGE":"0",
"SDKVERSION":"10.15","SRCROOT":str(src),"OBJROOT":str(obj),"DSTROOT":str(root/"arm64/build/sdk-stage"),"SYMROOT":str(obj/"sym"),
"RAVYN_SDKROOT":str(sdk),"SDKROOT":str(sdk),"SDKROOT_RESOLVED":str(sdk),"HOST_SDKROOT":"/","HOST_SDKROOT_RESOLVED":"/",
"PLATFORMPATH":str(root/"build/Developer/Platforms/ravynOS.platform"),"DEVELOPER_DIR":str(root/"build/Developer"),
"CC":"/usr/bin/clang"+" -target aarch64-apple-darwin19.6 -mcpu=cortex-a53"+force_header,
"CXX":"/usr/bin/clang++"+" -target aarch64-apple-darwin19.6 -mcpu=cortex-a53"+force_header,
"MIGCC":str(migcc),
"GENASSYM_KCC":"/usr/bin/clang -target aarch64-apple-darwin19.6 -mcpu=cortex-a53 -fno-integrated-as"+force_header,
"LD":"/usr/bin/clang"+" -target aarch64-apple-darwin19.6 -mcpu=cortex-a53 --ld-path="+str(tc/"usr/bin/ld64"),
"MIG":str(mig),"MIGCOM":str(tc/"usr/libexec/migcom"),"IIG":"/bin/true",
"HOST_CC":"/usr/bin/clang","HOST_CXX":"/usr/bin/clang++","HOST_LD":"/usr/bin/ld",
"HOST_FLEX":"flex","HOST_BISON":"bison","HOST_CODESIGN_ALLOCATE":"/bin/true","HOST_CODESIGN":"/bin/true",
"KERNEL_CONFIGS":"DEVELOPMENT","ARCH_CONFIGS":"ARM64","MACHINE_CONFIGS":"BCM2837","ARCH_STRING_FOR_CURRENT_MACHINE_CONFIG":"armv8-a","ARCH_FLAGS_ARM64":"-arch arm64","WILL_BUILD_STATIC_KC":"0","BUILD_STATIC_LINK":"1","HOST_OS_VERSION":"10.15",
"AVAILABILITY_PL":str(sdk/"usr/local/libexec/availability.pl"),"AVAILABILITY_PL_PATH":str(sdk/"usr/local/libexec/availability.pl"),
"XCRUN":str(tc/"usr/bin/xcrun"),"VERBOSE":"yes","LOGCOLORS":"n",
}
if options.with_iographics:
    graphics = root/"arm64/build/runtime/graphics"
    for archive in ["libiographics_kernel.a","libiographics_bootstrap.a"]:
        if not (graphics/archive).is_file():
            parser.error("Build graphics first: arm64/tools/build-iographics-runtime.py")
        variables["LD_KERNEL_ARCHIVES"] += " -Wl,-force_load,"+str(graphics/archive)
    personalities = graphics / "builtin-info.xml"
    if options.with_iohid:
        hid = root / "arm64/build/runtime/hid"
        archive = hid / "libiohid_kernel.a"
        if not archive.is_file():
            parser.error("Build HID first: arm64/tools/build-iohid-runtime.py")
        variables["LD_KERNEL_ARCHIVES"] += " -Wl,-force_load," + str(archive)
        graphics_info = plistlib.loads(personalities.read_bytes().rstrip(bytes([0])))
        driver = src.parent / "Extensions/IOHIDFamily/IOHIDFamily/Info-IOHIDFamily.plist"
        hid_info = plistlib.loads(driver.read_bytes())
        system = hid_info["IOKitPersonalities"]["IOHIDSystem"]
        system["CFBundleIdentifier"] = "com.apple.kernel"
        hid_info["IOKitPersonalities"] = {"IOHIDSystem": system}
        personalities = hid / "builtin-info.xml"
        personalities.write_bytes(plistlib.dumps(graphics_info + [hid_info], sort_keys=False) + bytes([0]))
    if options.with_iosurface:
        surface = root / "arm64/build/runtime/iosurface"
        archive = surface / "libiosurface_kernel.a"
        if not archive.is_file():
            parser.error("Build IOSurface first: arm64/tools/build-iosurface-runtime.py")
        variables["LD_KERNEL_ARCHIVES"] += " -Wl,-force_load," + str(archive)
        info = plistlib.loads(personalities.read_bytes().rstrip(bytes([0])))
        info.append({
            "CFBundleIdentifier": "org.ravynos.lab.iosurface",
            "IOKitPersonalities": {
                "IOSurfaceRoot": {
                    "CFBundleIdentifier": "com.apple.kernel",
                    "IOClass": "IOSurfaceRoot",
                    "IOMatchCategory": "IOSurfaceRoot",
                    "IOProviderClass": "IOResources",
                    "IOResourceMatch": "IOBSD",
                },
            },
        })
        personalities = surface / "builtin-info.xml"
        personalities.write_bytes(plistlib.dumps(info, sort_keys=False) + bytes([0]))
    if options.with_recovery_ram_disk:
        storage = root / "arm64/build/runtime/storage"
        archive = storage / "libiostorage_kernel.a"
        if not archive.is_file():
            parser.error("Build storage first: arm64/tools/build-iostorage-runtime.py")
        variables["LD_KERNEL_ARCHIVES"] += " -Wl,-force_load," + str(archive)
        info = plistlib.loads(personalities.read_bytes().rstrip(bytes([0])))
        family = plistlib.loads((src.parent / "Extensions/IOStorageFamily/Info.plist").read_bytes())
        storage_personalities = family["IOKitPersonalities"]
        for personality in storage_personalities.values():
            personality["CFBundleIdentifier"] = "com.apple.kernel"
        storage_personalities["RavynRecoveryRAMDisk"] = {
            "CFBundleIdentifier": "com.apple.kernel",
            "IOClass": "RavynRecoveryRAMDisk",
            "IOMatchCategory": "RavynRecoveryRAMDisk",
            "IOProviderClass": "IOResources",
            "IOResourceMatch": "IOBSD",
        }
        info.append({"CFBundleIdentifier": "org.ravynos.lab.recovery-storage",
                     "IOKitPersonalities": storage_personalities})
        personalities = storage / "builtin-info.xml"
        personalities.write_bytes(plistlib.dumps(info, sort_keys=False) + bytes([0]))
    variables["LD_KERNEL_ARCHIVES"] += " -Wl,-sectcreate,__DATA_CONST,__builtin_info," + str(personalities)
    for compiler in ["CC","CXX"]:
        variables[compiler] += " -DRAVYN_ARM64_STATIC_IOGRAPHICS=1"
        if options.with_recovery_ram_disk:
            variables[compiler] += " -DRAVYN_ARM64_STATIC_IOSTORAGE=1"
for name in ["unifdef","ctfconvert","ctfmerge","ctfinsert","ar","nm","nmedit","dsymutil","lipo","strip","libtool"]:
    variables[{"strip":"STRIP","ctfinsert":"CTFINSERT"}.get(name,name.upper())]=str(tc/"usr/bin"/name)
variables["DSYMUTIL"]="/usr/bin/dsymutil"
variables["AS"]="/usr/bin/clang"+" -target aarch64-apple-darwin19.6 -mcpu=cortex-a53"
args += [key+"="+value for key,value in variables.items()]
env=os.environ.copy()
env["PATH"]=str(tc/"usr/bin")+":"+env["PATH"]
env["LD_LIBRARY_PATH"]=str(root/"build/host/lib")+":"+str(tc/"usr/lib")
env["MACOSX_DEPLOYMENT_TARGET"]="10.15"
env["TMPDIR"]=str(root/"arm64/build/tmp")
Path(env["TMPDIR"]).mkdir(exist_ok=True)
(root/"arm64/logs"/("kernel-"+options.target+"-command.txt")).write_text("\n".join(args))
with (root/"arm64/logs"/("kernel-"+options.target+".log")).open("w") as log:
    result=subprocess.run(args,env=env,stdout=log,stderr=subprocess.STDOUT)
print("ARM64 BCM2837 kernel",options.target,"exit",result.returncode,flush=True)
raise SystemExit(result.returncode)
