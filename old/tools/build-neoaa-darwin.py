#!/usr/bin/env python3
"""Cross-build NeoAA as a standalone macOS 10.15 Mach-O for the Catalina guest."""
from pathlib import Path
import json
import os
import subprocess

root = Path("/mnt/build/ravynOS")
vendor = root / "tools/vendor/neoaa"
tc = root / "build/Toolchains/Default.xctoolchain"
sdk = root / "build/Developer/Platforms/ravynOS.platform/Developer/SDKs/ravynOS.sdk"
work = root / "build/neoaa-darwin19"
objdir = work / "obj"
objdir.mkdir(parents=True, exist_ok=True)
out = work / "neoaa"
cc = tc / "usr/bin/clang"
ld = tc / "usr/bin/ld64"
lib = vendor / "src/lib/libNeoAppleArchive"
lzfse = lib / "compression/lzfse/src"
zbitmap = lib / "compression/libzbitmap"
zlib = root / "src/ravynos/Libraries/zlib"
sources = [
    vendor / "src/cli/main.c",
    lib / "neo_aa_header.c",
    lib / "libNeoAppleArchive_internal.c",
    lib / "libNeoAppleArchive.c",
    zlib / "adler32.c",
    zlib / "compress.c",
    zlib / "crc32.c",
    zlib / "deflate.c",
    zlib / "gzclose.c",
    zlib / "gzlib.c",
    zlib / "gzread.c",
    zlib / "gzwrite.c",
    zlib / "infback.c",
    zlib / "inffast.c",
    zlib / "inflate.c",
    zlib / "inftrees.c",
    zlib / "trees.c",
    zlib / "uncompr.c",
    zlib / "zutil.c",
    lzfse / "lzfse_decode.c",
    lzfse / "lzfse_decode_base.c",
    lzfse / "lzfse_fse.c",
    lzfse / "lzfse_encode.c",
    lzfse / "lzfse_encode_base.c",
    lzfse / "lzvn_decode_base.c",
    lzfse / "lzvn_encode_base.c",
    zbitmap / "libzbitmap.c",
]
flags = [
    "-target", "x86_64-apple-darwin19.6",
    "-mmacos-version-min=10.15",
    "--sysroot=" + str(sdk),
    "-O2", "-DEXCLUDE_AEA_SUPPORT=1", "-fno-common",
    "-Wno-deprecated-declarations",
    "-I" + str(lib),
    "-I" + str(lzfse),
    "-I" + str(zbitmap),
    "-I" + str(zlib),
]
env = os.environ.copy()
env["LD_LIBRARY_PATH"] = str(root / "build/host/lib") + ":" + str(tc / "usr/lib")
env["PATH"] = str(tc / "usr/bin") + ":" + env["PATH"]
commands = []
objects = []
for source in sources:
    target = objdir / (source.stem + ".o")
    cmd = [str(cc), *flags, "-c", str(source), "-o", str(target)]
    commands.append(cmd)
    subprocess.run(cmd, check=True, env=env)
    objects.append(str(target))
link = [
    str(cc), "-target", "x86_64-apple-darwin19.6",
    "-mmacos-version-min=10.15", "--sysroot=" + str(sdk),
    "--ld-path=" + str(ld),
    *objects, "-o", str(out),
]
commands.append(link)
subprocess.run(link, check=True, env=env)
manifest = {
    "target": "x86_64-apple-darwin19.6",
    "deployment_target": "10.15",
    "sdk": str(sdk),
    "sources": [str(p) for p in sources],
    "commands": commands,
    "output": str(out),
    "size": out.stat().st_size,
}
(work / "build-manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
print(out)
print("size", out.stat().st_size)