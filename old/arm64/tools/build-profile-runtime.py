#!/usr/bin/env python3
"""Build LLVM's actual profile archive required by XNU's kext PGO APIs."""
from pathlib import Path
import re, subprocess
root=Path(__file__).resolve().parents[2]
compiler_rt=root/"src/ravynos/Developer/Default.xctoolchain/llvm/compiler-rt"
src=compiler_rt/"lib/profile"
tc=root/"build/Toolchains/Default.xctoolchain/usr/bin"
sdk=root/"build/Developer/Platforms/ravynOS.platform/Developer/SDKs/ravynOS.sdk"
out=root/"arm64/build/runtime/profile"
out.mkdir(parents=True,exist_ok=True)
sources=re.search(r"set\(PROFILE_SOURCES(.*?)\)", (src/"CMakeLists.txt").read_text(),re.S).group(1).split()
objects=[]
for name in sources:
    source=src/name
    obj=out/(name+".o")
    compiler=Path("/usr/bin/clang++" if name.endswith(".cpp") else "/usr/bin/clang")
    args=[str(compiler),"-target","aarch64-apple-darwin19.6","-mcpu=cortex-a53","-ffreestanding","-fno-stack-protector","-O2","-mmacos-version-min=10.15","--sysroot="+str(sdk),"-I"+str(compiler_rt/"include"),"-I"+str(compiler_rt/"lib"),"-I"+str(root/"arm64/build/user-include"),"-I"+str(sdk/"usr/include"),"-DCOMPILER_RT_HAS_ATOMICS=1","-c",str(source),"-o",str(obj)]
    subprocess.run(args,check=True)
    objects.append(str(obj))
subprocess.run([str(tc/"llvm-ar"),"rcs",str(out/"libclang_rt.profile_osx.a")]+objects,check=True)
print("Built",out/"libclang_rt.profile_osx.a")
