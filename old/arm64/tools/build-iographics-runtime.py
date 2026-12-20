#!/usr/bin/env python3
"""Build static ARM64 IOGraphics with the same embedded C++ ABI as XNU/HFS."""
from pathlib import Path
import hashlib, json, plistlib, re, subprocess, tempfile
root = Path(__file__).resolve().parents[2]
arm = root / "arm64"
source = root / "src/ravynos/Kernel/Extensions/IOGraphics"
xnu = root / "src/ravynos/Kernel/xnu"
output = arm / "build/runtime/graphics"
objects_dir = output / "embedded-objects"
objects_dir.mkdir(parents=True, exist_ok=True)
# Reuse the successful HFS translation unit's target/board/private-header flags.
# Drop driver-specific includes, preserving header order and embedded ABI defines.
reference = json.loads((arm / "logs/hfs-build-commands.json").read_text())
base = next(c for c in reference if any(v.endswith("/hfs_iokit.cpp") for v in c))
base = base[:base.index("-DRAVYN_HFS_BUILTIN=1")]
base = [v for v in base if "/pthread" not in v]
base += ["-UMACH_KERNEL_PRIVATE", "-D__APPLE_API_PRIVATE=1", "-DRAVYN_ARM64_STATIC_IOGRAPHICS=1"]
includes = [
    source / "IOGraphicsFamily", source.parent / "IOHIDFamily/IOHIDSystem",
    source / "IOGraphicsFamily/IOKit/graphics/tl", source.parent / "IOPCIFamily",
    source.parent / "IOACPIFamily/include", source / "GTrace/Kernel",
    source / "GMetric", source, source / "IONDRVSupport",
    root / "src/ravynos/Developer/Default.xctoolchain/lzvndecode",
    xnu / "EXTERNAL_HEADERS",
]
base += ["-I" + str(p) for p in includes]
section = (source / "makefile").read_text().split("SRCS = ", 1)[1].split("SLF =", 1)[0]
names = re.findall(r"[A-Za-z0-9_/]+\.(?:cpp|c)", section)
commands = []
objects = []
log_path = arm / "logs/iographics-embedded-build.log"
with log_path.open("w") as log:
    for name in names:
        src = next((p for p in [
            source / name, source / "IOGraphicsFamily" / name,
            root / "src/ravynos/Developer/Default.xctoolchain/lzvndecode" / name
        ] if p.is_file()), None)
        if src is None:
            raise SystemExit("Missing source: " + name)
        obj = objects_dir / (name.replace("/", "_") + ".o")
        flags = list(base)
        if src.suffix == ".cpp":
            flags[0] = "/usr/bin/clang++"
            flags += ["-std=gnu++17", "-fno-exceptions", "-fno-rtti",
                      "-include", str(source / "shims.h"),
                      "-Wno-c++11-narrowing"]
        command = flags + ["-c", str(src), "-o", str(obj)]
        commands.append(command)
        log.write("SOURCE " + str(src) + "\n"); log.flush()
        rc = subprocess.run(command, stdout=log, stderr=subprocess.STDOUT).returncode
        (arm / "logs/iographics-embedded-commands.json").write_text(json.dumps(commands, indent=2))
        if rc:
            raise SystemExit("Compile failed: " + name + "; see " + str(log_path))
        objects.append(str(obj))
    for name in ["iographics-arm64-locks.c", "iographics-arm64-static-start.c"]:
        obj = objects_dir / (name + ".o")
        command = base + ["-std=gnu11", "-c", str(arm / "tools" / name), "-o", str(obj)]
        commands.append(command)
        subprocess.run(command, stdout=log, stderr=subprocess.STDOUT, check=True)
        if name.endswith("locks.c"):
            objects.append(str(obj))
        else:
            bootstrap_object = str(obj)
    # Assert the actual preprocessor ABI, rather than assume target=arm64 suffices.
    abi = subprocess.check_output(base + ["-x", "c++", "-std=gnu++17", "-dM", "-E", "-"],
        input=b"#include <libkern/c++/OSMetaClass.h>\n", stderr=log).decode()
    (output / "abi-defines.txt").write_text(abi)
    if "#define APPLE_KEXT_VTABLE_PADDING 0" not in abi:
        raise SystemExit("Embedded vtable ABI was not selected")
    # ar rcs updates members; a new archive is essential when object names/ABI change.
    with tempfile.TemporaryDirectory(prefix="archive-", dir=output) as temporary:
        for name, members in [("libiographics_kernel.a", objects),
                              ("libiographics_bootstrap.a", [bootstrap_object])]:
            archive = Path(temporary) / name
            subprocess.run(["llvm-ar", "rcs", str(archive)] + members,
                           stdout=log, stderr=subprocess.STDOUT, check=True)
            actual = subprocess.check_output(["llvm-ar", "t", str(archive)], text=True).splitlines()
            if actual != [Path(p).name for p in members]:
                raise SystemExit("Archive member inventory mismatch")
            archive.replace(output / name)
infos = [plistlib.loads((source / name).read_bytes())
         for name in ["IOGraphicsFamily/Info.plist", "Info-IOGOPArm64.plist"]]
# These classes are linked into the kernel, not registered as loadable OSKexts.
# Route personality ownership to the actual containing module, as HFS/platform do.
source_bundle_ids = [d["CFBundleIdentifier"] for d in infos]
for info in infos:
    for personality in info.get("IOKitPersonalities", {}).values():
        personality["CFBundleIdentifier"] = "com.apple.kernel"
(output / "builtin-info.xml").write_bytes(plistlib.dumps(infos, sort_keys=False) + b"\0")
(arm / "logs/iographics-embedded-commands.json").write_text(json.dumps(commands, indent=2))
digest = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
manifest = {
    "architecture": "arm64", "vtable_padding": 0, "static_module_owner": "com.apple.kernel", "source_bundle_ids": source_bundle_ids,
    "compile_reference": "arm64/logs/hfs-build-commands.json",
    "sources": {str(Path(c[c.index("-c")+1]).relative_to(root)): digest(Path(c[c.index("-c")+1])) for c in commands},
    "outputs": {name: digest(output / name) for name in
                ["libiographics_kernel.a", "libiographics_bootstrap.a", "builtin-info.xml"]},
    "objects": {Path(p).name: digest(Path(p)) for p in objects},
    "personality_categories": {n: p.get("IOMatchCategory") for d in infos for n, p in d.get("IOKitPersonalities", {}).items()},
    "scope": "Static kernel framebuffer slice; no desktop acceptance"
}
(output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
print("Built embedded ARM64 graphics archive:", len(objects), "objects; vtable padding=0")
print(json.dumps(manifest["outputs"], indent=2))
