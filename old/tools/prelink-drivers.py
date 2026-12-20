#!/usr/bin/env python3
"""Rebuild the demo cache with source-built drivers and original KPI interfaces."""
from pathlib import Path
import argparse, hashlib, json, os, plistlib, shutil, struct, subprocess
root = Path(__file__).resolve().parent.parent
parser = argparse.ArgumentParser()
parser.add_argument("--apple-diskimages", action="store_true")
parser.add_argument("--apple-security", action="store_true")
parser.add_argument("--apple-corecrypto", action="store_true", help="Use genuine staged corecrypto without adding the other security bundles")
parser.add_argument("--apple-sandbox", action="store_true")
parser.add_argument("--monterey-sandbox-v80", action="store_true",
                    help="explicitly alias the hash-pinned Monterey Sandbox import to the v80 kernel ABI")
parser.add_argument("--monterey-endpointsecurity-v80", action="store_true",
                    help="explicitly alias only the hash-pinned Monterey EndpointSecurity import to the v80 kernel ABI")
parser.add_argument("--apple-graphics", action="store_true")
parser.add_argument("--apple-quarantine", action="store_true")
parser.add_argument("--apple-endpointsecurity", action="store_true")
parser.add_argument("--endpointsecurity-kext", type=Path,
                    help="override the EndpointSecurity bundle used with --apple-endpointsecurity")
parser.add_argument("--apple-smc", action="store_true")
parser.add_argument("--apple-acpi", action="store_true")
parser.add_argument("--apple-keystore", action="store_true")
parser.add_argument("--mac-v80-probe", action="store_true", help="Include explicit version80 policy ABI lab driver and implemented registration KPI")
parser.add_argument("--monterey-mach-filter", action="store_true", help="Expose implemented Mach/KOBJ filter registration and index KPIs")
parser.add_argument("--monterey-iokit-allocator", action="store_true", help="Expose implemented external typed/data allocation APIs and read-only data ownership diagnostic")
parser.add_argument("--monterey-iokit-userclient-filter", action="store_true", help="Expose the implemented IOUserClient filter callback registration KPI")
parser.add_argument("--monterey-proc-ident", action="store_true", help="Export implemented Monterey process-identity KPIs through legacy interfaces")
parser.add_argument("--kernel",type=Path,default=root/"images/demo-kernel-bare.macho")
parser.add_argument("--plktool", type=Path, help="override the prelinker executable for isolated tool testing")
parser.add_argument("--cache-name")
parser.add_argument("--pseudo-dir", type=Path,
                    help="use a private pseudo-KPI bundle directory for an isolated cache")
options = parser.parse_args()
if options.monterey_sandbox_v80 and not options.apple_sandbox:
    parser.error("--monterey-sandbox-v80 requires --apple-sandbox")
if options.monterey_endpointsecurity_v80 and not options.monterey_sandbox_v80:
    parser.error("--monterey-endpointsecurity-v80 requires the exact --monterey-sandbox-v80 profile")
if options.monterey_endpointsecurity_v80 and not options.apple_endpointsecurity:
    parser.error("--monterey-endpointsecurity-v80 requires --apple-endpointsecurity")
if options.monterey_endpointsecurity_v80 and not options.apple_quarantine:
    parser.error("--monterey-endpointsecurity-v80 requires --apple-quarantine")
if (options.monterey_sandbox_v80 or options.monterey_endpointsecurity_v80) and not options.cache_name:
    parser.error("--monterey-sandbox-v80 requires a unique --cache-name")
if (options.monterey_sandbox_v80 or options.monterey_endpointsecurity_v80) and not options.pseudo_dir:
    parser.error("--monterey-sandbox-v80 requires an isolated --pseudo-dir")
if options.monterey_sandbox_v80:
    # Expose the complete custom KPI set imported by the exact Monterey Sandbox.
    options.monterey_mach_filter = True
    options.monterey_iokit_allocator = True
    options.monterey_iokit_userclient_filter = True
    options.monterey_proc_ident = True
if options.apple_keystore and not (options.apple_smc and options.apple_acpi):
    parser.error("--apple-keystore requires the staged --apple-smc --apple-acpi profile")
if options.endpointsecurity_kext and not options.apple_endpointsecurity:
    parser.error("--endpointsecurity-kext requires --apple-endpointsecurity")
if options.apple_graphics or options.apple_quarantine:
    options.apple_sandbox = True
if options.apple_sandbox or options.apple_quarantine or options.apple_endpointsecurity or options.apple_smc:
    options.apple_security = True
original = (root / "images/reference-kernel.macho").read_bytes()
pseudo_root = options.pseudo_dir or (root / "build/prelink/pseudo")
if not pseudo_root.is_absolute():
    pseudo_root = root / pseudo_root
if options.monterey_sandbox_v80 or options.monterey_endpointsecurity_v80:
    if pseudo_root.exists():
        parser.error("refusing to reuse an existing Monterey v80 pseudo directory")
    shutil.copytree(root / "build/prelink/pseudo", pseudo_root)
# Find the original prelink text segment, instead of assuming file layout.
offset = 32
for _ in range(struct.unpack_from("<I", original, 16)[0]):
    command, size = struct.unpack_from("<II", original, offset)
    if command == 25 and original[offset+8:offset+24].rstrip(b"\0") == b"__PRELINK_TEXT":
        text_address, text_size, text_offset, file_size = struct.unpack_from("<QQQQ", original, offset+24)
        break
    offset += size
else:
    raise ValueError("Original cache has no prelinked text")
pseudos = []
for info in json.loads((root / "logs/demo-prelink-info.json").read_text()):
    if not info.get("OSKernelResource"):
        continue
    bundle = pseudo_root / (info["CFBundleIdentifier"] + ".kext")
    contents = bundle / "Contents"
    contents.mkdir(parents=True, exist_ok=True)
    if info.get("_PrelinkExecutableSize"):
        start = text_offset + info["_PrelinkExecutableSourceAddr"] - text_address
        length = info["_PrelinkExecutableSize"]
        assert text_offset <= start < text_offset + file_size
        data = original[start:start+length]
        assert len(data) == length and data[:4] == bytes.fromhex("cffaedfe")
        assert struct.unpack_from("<I", data, 12)[0] == 11, "Expected MH_KEXT_STUB interface"
        destination = contents / "MacOS" / bundle.stem
        destination.parent.mkdir(exist_ok=True)
        names = []
        if info["CFBundleIdentifier"] == "com.apple.kpi.iokit" and options.monterey_iokit_allocator:
            names += ["_IOMallocData", "_IOFreeData", "_IOMallocTypeImpl", "_IOFreeTypeImpl", "_IOMallocTypeVarImpl", "_IOFreeTypeVarImpl"]
        if info["CFBundleIdentifier"] == "com.apple.kpi.iokit" and options.monterey_endpointsecurity_v80:
            names += ["_IOMallocPageableZero"]
        if info["CFBundleIdentifier"] == "com.apple.kpi.libkern" and options.monterey_endpointsecurity_v80:
            names += ["_OSObject_typed_operator_new", "_OSObject_typed_operator_delete"]
        if info["CFBundleIdentifier"] == "com.apple.kpi.iokit" and options.monterey_iokit_userclient_filter:
            names += ["__ZN12IOUserClient23registerFilterCallbacksEPK19io_filter_callbacksm"]
        if info["CFBundleIdentifier"] == "com.apple.kpi.private":
            if options.monterey_iokit_allocator:
                names += ["_ravyn_kalloc_is_data"]
            if options.monterey_endpointsecurity_v80:
                names += [
                    "_fp_get_pipe_id",
                    "_kalloc_data",
                    "_kalloc_type_impl",
                    "_kfree_data",
                    "_kfree_type_impl",
                    "_proc_fdlist",
                    "_proc_parent_audit_token",
                    "_proc_starttime",
                ]
            if options.monterey_mach_filter:
                names += [
                    "_proc_get_syscall_filter_mask_size",
                    "_proc_set_syscall_filter_mask",
                    "_proc_set_syscall_filter_callbacks",
                    "_proc_set_syscall_filter_index",
                    "_proc_set_filter_message_flag",
                    "_mach_msg_filter_register_callback",
                    "_mac_labelzone_alloc",
                    "_mac_labelzone_free",
                    "_proc_parent",
                    "_proc_platform",
                    "_url_decode",
                    "_zalloc_ro",
                    "_zalloc_ro_mut",
                    "_zalloc_ro_mut_atomic",
                    "_zfree_ro",
                    "_zone_create_ro",
                    "_zone_require_ro",
                ]
            if options.apple_security or options.apple_corecrypto:
                names += ["_pmap_in_ppl", "_pmap_claim_reserved_ppl_page", "_pmap_free_reserved_ppl_page"]
            if options.monterey_proc_ident:
                names += ["_proc_is_translated", "_proc_isinitproc"]
        elif info["CFBundleIdentifier"] == "com.apple.kpi.bsd" and options.monterey_proc_ident:
            names += ["_proc_find_ident"]
        if (info["CFBundleIdentifier"] == "com.apple.kpi.dsep" and
                (options.mac_v80_probe or options.monterey_sandbox_v80 or options.monterey_endpointsecurity_v80)):
            names += ["_mac_policy_register_v80", "_mac_schedule_telemetry"]
        if names:
            # These real x86 kernel implementations are absent from the demo's
            # private-KPI whitelist. Extend only its undefined-symbol interface;
            # implementations remain in the source-built kernel.
            kernel_path = options.kernel if options.kernel.is_absolute() else root / options.kernel
            if not kernel_path.is_file():
                parser.error(f"kernel symbol source is missing: {kernel_path}")
            symbols = subprocess.check_output(
                ["llvm-nm", "--defined-only", str(kernel_path)], text=True)
            private_aliases = {
                "_kalloc_data": "_kalloc_data_external",
                "_kalloc_type_impl": "_kalloc_type_impl_external",
                "_kfree_data": "_kfree_data_external",
                "_kfree_type_impl": "_kfree_type_impl_external",
            }
            private_exports = (root / "src/ravynos/Kernel/xnu/config/Private.exports").read_text().splitlines()
            for name in names:
                implementation = private_aliases.get(name, name)
                assert any(line.split()[-1:] == [implementation] for line in symbols.splitlines()), (name, implementation)
                if name in private_aliases:
                    assert name + ":" + implementation in private_exports, (name, implementation)
            data = bytearray(data)
            command_offset = 32
            for _ in range(struct.unpack_from("<I", data, 16)[0]):
                command_type, command_size = struct.unpack_from("<II", data, command_offset)
                if command_type == 2:
                    sym_command = command_offset
                elif command_type == 25:
                    segment_command = command_offset
                elif command_type == 27:
                    uuid_command = command_offset
                command_offset += command_size
            symoff, nsyms, stroff, strsize = struct.unpack_from("<4I", data, sym_command + 8)
            assert symoff + nsyms * 16 == stroff and stroff + strsize == len(data)
            strings = bytes(data[stroff:])
            entries = bytearray()
            for name in names:
                encoded = name.encode()
                matching_types = []
                for index in range(nsyms):
                    string_index, n_type, _n_sect, _n_desc, _n_value = struct.unpack_from(
                        "<IBBHQ", data, symoff + index * 16)
                    if string_index >= len(strings):
                        continue
                    end = strings.find(b"\0", string_index)
                    if end >= 0 and strings[string_index:end] == encoded:
                        matching_types.append(n_type)
                if matching_types:
                    # A preexisting external undefined entry already imports this KPI.
                    assert any((n_type & 0x0e) == 0 and (n_type & 0x01)
                               for n_type in matching_types), name
                    continue
                entries += struct.pack("<IBBHQ", len(strings), 1, 0, 0, 0)
                strings += encoded + b"\0"
            original_size = len(data)
            data = data[:stroff] + entries + strings
            assert len(entries) % 16 == 0
            struct.pack_into("<4I", data, sym_command + 8, symoff,
                nsyms + len(entries) // 16, stroff + len(entries), len(strings))
            for field in [32, 48]:
                value = struct.unpack_from("<Q", data, segment_command + field)[0]
                struct.pack_into("<Q", data, segment_command + field, value + len(data) - original_size)
            data[uuid_command+8:uuid_command+24] = hashlib.sha256(data).digest()[:16]
        destination.write_bytes(data)
    clean = {key: value for key, value in info.items() if not key.startswith("_Prelink")}
    (contents / "Info.plist").write_bytes(plistlib.dumps(clean))
    pseudos.append(bundle)
drivers = [
    "AppleAPIC/AppleAPIC", "AppleFileSystemDriver/AppleFileSystemDriver",
    "AppleIntelPIIXATA/AppleIntelPIIXATA", "IOATAFamily/IOATAFamily",
    "IOPCIFamily/IOPCIFamily", "IOACPIFamily/IOACPIFamily",
    "IOStorageFamily/IOStorageFamily", "RavynAHCIPort/RavynAHCIPort",
    "IOGraphics/IOGOPFramebuffer", "corecrypto/corecrypto", "hfs/hfs",
    "hfs/hfs_encodings/hfs_encodings", "msdosfs/msdosfs", "pthread/pthread",
    "AppleI386PCI/AppleI386PCI", "IOHIDFamily/IOHIDFamily",
    "ApplePS2Controller/ApplePS2Controller",
]
if options.apple_security or options.apple_corecrypto:
    drivers.remove("corecrypto/corecrypto")
if options.apple_graphics:
    drivers.remove("IOGraphics/IOGOPFramebuffer")
    drivers += ["IOGraphics-family/IOGraphicsFamily", "IOGraphics-gop/IOGOPFramebuffer"]
if options.apple_acpi:
    drivers.remove("IOACPIFamily/IOACPIFamily")
    drivers.append("IOACPIFamily-platform/RavynACPIPlatform")
paths = [root / "build/obj" / (driver + ".kext") for driver in drivers]
if options.mac_v80_probe:
    paths.append(root / "build/obj/RavynMacPolicyProbe/RavynMacPolicyProbe.kext")
if options.apple_acpi:
    paths.append(root / "build/apple-acpi-reference/IOACPIFamily.kext")
if options.apple_diskimages:
    paths += sorted((root / "build/apple-link-inputs").glob("*.kext"))
if options.apple_security:
    paths += sorted((root / "build/apple-security-inputs").glob("*.kext"))
if options.apple_corecrypto and not options.apple_security:
    paths.append(root / "build/apple-security-inputs/corecrypto.kext")
if options.apple_sandbox:
    sandbox_inputs = sorted((root / "build/apple-sandbox-inputs").glob("*.kext"))
    if options.monterey_sandbox_v80:
        # Preserve AppleMatch and replace only the legacy Sandbox executable.
        sandbox_inputs = [
            path for path in sandbox_inputs
            if plistlib.loads((path / "Contents/Info.plist").read_bytes()).get("CFBundleIdentifier")
            != "com.apple.security.sandbox"
        ]
        v80_bundle = root / "build/apple-sandbox-v80-inputs/Sandbox.kext"
        v80_executable = v80_bundle / "Contents/MacOS/Sandbox"
        expected = "1a8465056f12799d6de02a5f42836d62411e4bf9edcfc654799fa5a45184f2c1"
        if not v80_executable.is_file() or hashlib.sha256(v80_executable.read_bytes()).hexdigest() != expected:
            parser.error("pinned Monterey Sandbox staging bundle is missing or has the wrong hash")
        v80_info = plistlib.loads((v80_bundle / "Contents/Info.plist").read_bytes())
        if (v80_info.get("CFBundleIdentifier") != "com.apple.security.sandbox" or
                v80_info.get("CFBundleVersion") != "300.0" or
                "com.apple.kpi.dsep" not in v80_info.get("OSBundleLibraries", {})):
            parser.error("staged Monterey Sandbox bundle metadata is invalid")
        sandbox_inputs.append(v80_bundle)
        selected_sandbox = [
            path for path in sandbox_inputs
            if plistlib.loads((path / "Contents/Info.plist").read_bytes()).get("CFBundleIdentifier")
            == "com.apple.security.sandbox"
        ]
        if selected_sandbox != [v80_bundle]:
            parser.error("the v80 profile must link exactly one Sandbox bundle")
    paths += sandbox_inputs
if options.apple_graphics:
    paths += sorted((root / "build/apple-graphics-inputs").glob("*.kext"))
if options.apple_quarantine:
    paths += sorted((root / "build/apple-quarantine-inputs").glob("*.kext"))
if options.apple_endpointsecurity:
    default_endpoint = ("build/monterey-endpoint-inputs/EndpointSecurity.kext"
                        if options.monterey_endpointsecurity_v80
                        else "build/apple-endpoint-inputs/EndpointSecurity.kext")
    endpoint_kext = options.endpointsecurity_kext or root / default_endpoint
    if not endpoint_kext.is_absolute():
        endpoint_kext = root / endpoint_kext
    if options.monterey_endpointsecurity_v80:
        endpoint_executable = endpoint_kext / "Contents/MacOS/EndpointSecurity"
        endpoint_info = plistlib.loads((endpoint_kext / "Contents/Info.plist").read_bytes())
        expected_endpoint = "9c78dbf3c1204a2b6460694e8ce0e99b3e588573c4a0cd5348828bd0a0b1a47d"
        if (not endpoint_executable.is_file() or
                hashlib.sha256(endpoint_executable.read_bytes()).hexdigest() != expected_endpoint or
                endpoint_info.get("CFBundleIdentifier") != "com.apple.iokit.EndpointSecurity" or
                "com.apple.kpi.dsep" not in endpoint_info.get("OSBundleLibraries", {}) or
                "com.apple.security.quarantine" not in endpoint_info.get("OSBundleLibraries", {})):
            parser.error("pinned Monterey EndpointSecurity bundle identity or dependencies are invalid")
    paths.append(endpoint_kext)
if options.apple_smc:
    paths += sorted((root / "build/apple-smc-inputs").glob("*.kext"))
    paths.append(root / "build/acidanthera-smc-inputs/Lilu.kext")
    paths.append(root / "build/acidanthera-smc-inputs/Kexts/VirtualSMC.kext")
if options.apple_keystore:
    closure = json.loads((root / "logs/apple-keystore-closure.json").read_text())
    for identifier, entry in closure["selected"].items():
        relative = Path(entry["link_path"])
        assert not relative.is_absolute() and ".." not in relative.parts
        assert relative.parts[:2] == ("build", "apple-keystore-link-inputs")
        path = root / relative
        info = plistlib.loads((path / "Contents/Info.plist").read_bytes())
        assert info["CFBundleIdentifier"] == identifier
        paths.append(path)
for path in paths:
    assert (path / "Contents/Info.plist").is_file(), path
cache_name = options.cache_name or ("kernelcache-apple-graphics" if options.apple_graphics else "kernelcache-apple-sandbox" if options.apple_sandbox else "kernelcache-apple-security" if options.apple_security else "kernelcache-apple-services" if options.apple_diskimages else "kernelcache-drivers-current")
assert Path(cache_name).name == cache_name
output = root / "images" / cache_name
fat_output = root / "images" / (cache_name + "-fat")
if (options.monterey_sandbox_v80 or options.monterey_endpointsecurity_v80) and (output.exists() or fat_output.exists()):
    parser.error("refusing to overwrite an existing Monterey v80 cache; choose a new --cache-name")
# Remove stale output before invoking a tool whose historical convention is true=1.
output.unlink(missing_ok=True)
plktool = options.plktool or root / "build/Toolchains/Default.xctoolchain/usr/bin/plktool"
if not plktool.is_absolute():
    plktool = root / plktool
args = [str(plktool)]
if options.monterey_sandbox_v80:
    args.append("--monterey-sandbox-v80")
if options.monterey_endpointsecurity_v80:
    args.append("--monterey-endpointsecurity-v80")
args += [str(output), str(options.kernel)]
args += [str(path) for path in pseudos + paths]
(root / ("logs/" + cache_name + "-command.txt")).write_text("\n".join(args) + "\n")
env = os.environ.copy()
env["LD_LIBRARY_PATH"] = str(root / "build/host/lib") + ":" + str(root / "build/Toolchains/Default.xctoolchain/usr/lib")
with (root / ("logs/" + cache_name + ".log")).open("w") as log:
    result = subprocess.run(args, env=env, stdout=log, stderr=subprocess.STDOUT)
assert output.is_file(), f"No output; tool exit={result.returncode}"
data = output.read_bytes()
assert data[:8] == b"compnull"
assert len(data) == 384 + struct.unpack_from(">I", data, 12)[0]
assert data[384:388] == bytes.fromhex("cffaedfe")
assert "Finished!" in (root / ("logs/" + cache_name + ".log")).read_text()
fat = root / "images" / (cache_name + "-fat")
fat.write_bytes(struct.pack(">7I", 0xcafebabe, 1, 0x1000007, 3, 28, len(data), 0) + data)
print("Tool exit:", result.returncode, "(historical true=1)")
print("Verified cache:", fat, fat.stat().st_size, hashlib.sha256(fat.read_bytes()).hexdigest())
