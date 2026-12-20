#!/usr/bin/env python3
"""Build XNU with the project's released cross toolchain and local SDK."""
from pathlib import Path
import argparse, os, shutil, subprocess
root=Path(__file__).resolve().parent.parent
parser=argparse.ArgumentParser()
parser.add_argument("target",choices=["installhdrs","all","install"],default="all",nargs="?")
options=parser.parse_args()
src=root/"src/ravynos/Kernel/xnu"
sdk=root/"build/Developer/Platforms/ravynOS.platform/Developer/SDKs/ravynOS.sdk"
tc=root/"build/Toolchains/Default.xctoolchain"
obj=root/"build/obj/Kernel/xnu"
obj.mkdir(parents=True,exist_ok=True)
driverkit = obj/"RELEASE_X86_64/iokit/DriverKit"
driverkit.mkdir(parents=True,exist_ok=True)
for header in (src/"iokit/DriverKit").glob("*.h"):
    shutil.copy2(header,driverkit/header.name)
generated = obj/"RELEASE_X86_64/iokit/RELEASE/DriverKit"
generated.mkdir(parents=True,exist_ok=True)
for implementation in (src/"iokit/DriverKit").glob("*.iig.cpp"):
    shutil.copy2(implementation,generated/implementation.name)
# The released shell wrapper assumes macOS /usr/bin/arch; keep its Linux
# adaptation project-local, with MIGCOM and MIGCC passed explicitly below.
mig = root/"build/host/bin/mig-linux"
mig.parent.mkdir(parents=True,exist_ok=True)
mig.write_text((tc/"usr/bin/mig").read_text().replace("arch=`/usr/bin/arch`", "arch=`uname -m`"))
mig.chmod(0o755)
migcc = root/"build/host/bin/clang-darwin19"
migcc.write_text('#!/bin/sh\nexec "'+str(tc/"usr/bin/clang")+'" -target x86_64-apple-darwin19.6 "$@"\n')
migcc.chmod(0o755)
args=["make","-C",str(src),"-j6",options.target]
variables={
"CLANG_PROFILE_RUNTIME":str(root/"build/runtime/profile/libclang_rt.profile_osx.a"),"TOOLCHAIN":str(tc),"PLATFORM":"MacOSX","BUILD_LTO":"0","BUILD_PROFILE":"0","BUILD_WERROR":"0","DO_CTFMERGE":"0",
"SDKVERSION":"10.15","SRCROOT":str(src),"OBJROOT":str(obj),"DSTROOT":str(sdk),"SYMROOT":str(obj/"sym"),
"RAVYN_SDKROOT":str(sdk),"SDKROOT":str(sdk),"SDKROOT_RESOLVED":str(sdk),"HOST_SDKROOT":"/","HOST_SDKROOT_RESOLVED":"/",
"PLATFORMPATH":str(root/"build/Developer/Platforms/ravynOS.platform"),"DEVELOPER_DIR":str(root/"build/Developer"),
"CC":str(tc/"usr/bin/clang")+" -target x86_64-apple-darwin19.6",
"CXX":str(tc/"usr/bin/clang++")+" -target x86_64-apple-darwin19.6",
"MIGCC":str(migcc),
"LD":str(tc/"usr/bin/clang")+" -target x86_64-apple-darwin19.6 --ld-path="+str(tc/"usr/bin/ld64"),
"MIG":str(mig),"MIGCOM":str(tc/"usr/libexec/migcom"),"IIG":"/bin/true",
"HOST_CC":"/usr/bin/clang","HOST_CXX":"/usr/bin/clang++","HOST_LD":"/usr/bin/ld",
"HOST_FLEX":"flex","HOST_BISON":"bison","HOST_CODESIGN_ALLOCATE":"/bin/true","HOST_CODESIGN":"/bin/true",
"KERNEL_CONFIGS":"RELEASE","ARCH_CONFIGS":"X86_64","BUILD_STATIC_LINK":"1","HOST_OS_VERSION":"10.15",
"AVAILABILITY_PL":str(sdk/"usr/local/libexec/availability.pl"),"AVAILABILITY_PL_PATH":str(sdk/"usr/local/libexec/availability.pl"),
"XCRUN":str(tc/"usr/bin/xcrun"),"VERBOSE":"yes","LOGCOLORS":"n",
}
for name in ["unifdef","ctfconvert","ctfmerge","ctfinsert","ar","nm","nmedit","dsymutil","lipo","strip","libtool"]:
    variables[{"strip":"STRIP","ctfinsert":"CTFINSERT"}.get(name,name.upper())]=str(tc/"usr/bin"/name)
variables["AS"]=str(tc/"usr/bin/clang")+" -target x86_64-apple-darwin19.6"
args += [key+"="+value for key,value in variables.items()]
env=os.environ.copy()
env["PATH"]=str(tc/"usr/bin")+":"+env["PATH"]
env["LD_LIBRARY_PATH"]=str(root/"build/host/lib")+":"+str(tc/"usr/lib")
env["MACOSX_DEPLOYMENT_TARGET"]="10.15"
env["TMPDIR"]=str(root/"build/tmp")
Path(env["TMPDIR"]).mkdir(exist_ok=True)
(root/"logs"/("kernel-"+options.target+"-command.txt")).write_text("\n".join(args))
with (root/"logs"/("kernel-"+options.target+".log")).open("w") as log:
    result=subprocess.run(args,env=env,stdout=log,stderr=subprocess.STDOUT)
print("Kernel",options.target,"exit",result.returncode,flush=True)
raise SystemExit(result.returncode)
