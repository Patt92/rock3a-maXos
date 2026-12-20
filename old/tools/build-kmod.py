#!/usr/bin/env python3
"""Build the source-matched startup archive inside this project's disposable SDK."""
from pathlib import Path
import subprocess
root = Path(__file__).resolve().parent.parent
sdk = root / "build/Developer/Platforms/ravynOS.platform/Developer/SDKs/ravynOS.sdk"
tc = root / "build/Toolchains/Default.xctoolchain/usr/bin"
src = root / "src/ravynos/Kernel/xnu/libkern/kmod"
output = root / "build/obj/kmod"
output.mkdir(parents=True, exist_ok=True)
library = sdk / "usr/local/lib/kernel/libkmod.a"
backup = root / "build/prelink/sdk-original-libkmod.a"
backup.parent.mkdir(parents=True, exist_ok=True)
if not backup.exists():
    backup.write_bytes(library.read_bytes())
objects = []
for name in ("c_start", "c_stop", "pure"):
    obj = output / (name + ".o")
    subprocess.run([str(tc / "clang"), "-target", "x86_64-apple-darwin19.6",
        "-DKERNEL", "-DKERNEL_PRIVATE", "-mmacos-version-min=10.15",
        "--sysroot=" + str(sdk),
        "-I" + str(sdk / "System/Library/Frameworks/Kernel.framework/Headers"),
        "-I" + str(sdk / "usr/local/include/kernel"),
        "-c", str(src / (name + ".c")), "-o", str(obj)], check=True)
    objects.append(str(obj))
subprocess.run([str(tc / "llvm-ar"), "rcs", str(output / "libkmod.a")] + objects, check=True)
library.write_bytes((output / "libkmod.a").read_bytes())
