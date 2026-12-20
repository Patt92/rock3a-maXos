#!/usr/bin/env python3
"""Generate relocatable Mach-O object and PAC fixups for Big Sur com.apple.filesystems.apfs."""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
import mmap
from pathlib import Path
import struct
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ARM = HERE.parent
BUILD_APFS = ARM / "build/recovery-apfs-01"
BUILD_APFS.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ARM / "build/recovery-native-sandbox-82"))
from bootkc import KernelCollection, MachImage

BOOTKC = ARM / "build/bigsur-kc-20g165/kernelcache.release.mac13g.macho"
DEFAULT_HOST = ARM / "build/recovery-utilities-88/kernel-recovery-disk.candidate"

APFS_IDENT = "com.apple.filesystems.apfs"
KERNEL_IDENT = "com.apple.kernel"
STORAGE_IDENT = "com.apple.iokit.IOStorageFamily"
CRYPTO_IDENT = "com.apple.kec.corecrypto"
EFFACEABLE_IDENT = "com.apple.driver.AppleEffaceableStorage"
ANALYTICS_IDENT = "com.apple.iokit.CoreAnalyticsFamily"

BASE_ZTV_SPECS = [
    ('__ZTV9IOStorage', 'com.apple.iokit.IOStorageFamily', 0x950),
    ('__ZTV7IOMedia', 'com.apple.iokit.IOStorageFamily', 0xa28),
    ('__ZTV17IOPartitionScheme', 'com.apple.iokit.IOStorageFamily', 0xa68),
    ('__ZTV16IOMediaBSDClient', 'com.apple.iokit.IOStorageFamily', 0x930),
    ('__ZTV9IOService', 'com.apple.kernel', 0x890),
    ('__ZTV12IOUserClient', 'com.apple.kernel', 0x9a8),
    ('__ZTV25IOGeneralMemoryDescriptor', 'com.apple.kernel', 0x288),
    ('__ZTV12OSDictionary', 'com.apple.kernel', 0x2b0),
    ('__ZTV7OSArray', 'com.apple.kernel', 0x290),
    ('__ZTV5OSSet', 'com.apple.kernel', 0x290),
    ('__ZTV6OSData', 'com.apple.kernel', 0x230),
    ('__ZTV8OSString', 'com.apple.kernel', 0x228),
    ('__ZTV8OSSymbol', 'com.apple.kernel', 0x270),
    ('__ZTV8OSNumber', 'com.apple.kernel', 0x1f0),
    ('__ZTV11OSSerialize', 'com.apple.kernel', 0x1f8),
]
BASE_ZTV_NAMES = {name for name, _, _ in BASE_ZTV_SPECS}

LIBKERN_FACTORIES = {
    "__ZN12OSDictionary12withCapacityEj": "_rvn_apfs_OSDictionary_withCapacity",
    "__ZN9IOService15serviceMatchingEPKcP12OSDictionary": "_rvn_apfs_IOService_serviceMatching",
    "__ZN9IOService16resourceMatchingEPKcP12OSDictionary": "_rvn_apfs_IOService_resourceMatching",
    "__ZN9IOService23registryEntryIDMatchingEyP12OSDictionary": "_rvn_apfs_IOService_registryEntryIDMatching",
    "__ZN7OSArray12withCapacityEj": "_rvn_apfs_OSArray_withCapacity",
    "__ZN5OSSet12withCapacityEj": "_rvn_apfs_OSSet_withCapacity",
    "__ZN11OSSerialize12withCapacityEj": "_rvn_apfs_OSSerialize_withCapacity",
    "__ZN6OSData9withBytesEPKvj": "_rvn_apfs_OSData_withBytes",
    "__ZN8OSString11withCStringEPKc": "_rvn_apfs_OSString_withCString",
    "__ZN8OSString17withCStringNoCopyEPKc": "_rvn_apfs_OSString_withCStringNoCopy",
    "__ZN8OSSymbol17withCStringNoCopyEPKc": "_rvn_apfs_OSSymbol_withCStringNoCopy",
    "__ZN8OSNumber10withNumberEyj": "_rvn_apfs_OSNumber_withNumber",
}

CLASHING_SYMBOLS = {
    "_kmod_info", "_rl_collapse_backwards", "_UUID_NULL", "__GLOBAL__D_a",
    "_rl_add", "__start", "_rl_collapse_forwards", "_rl_remove", "_strstr"
}


def signed(value, bits):
    pivot = 1 << (bits - 1)
    return (value ^ pivot) - pivot


def address_range(segments, address):
    return next((name for name, (start, size, _, _) in segments.items()
                 if start <= address < start + size), None)


def provider_symbols(collection):
    owners = {}
    providers = (KERNEL_IDENT, STORAGE_IDENT, CRYPTO_IDENT, EFFACEABLE_IDENT, ANALYTICS_IDENT)
    for ident in providers:
        member = collection.member(ident)
        segments = {name: region for name, region in collection.segments(member).items()
                    if not name.startswith("__LINK")}
        by_address = defaultdict(set)
        for symbol, value in collection.symbols(member).items():
            by_address[value].add(symbol)
        owners[ident] = (segments, by_address)
    return owners


def bridge_apfs_vtables(collection, signed_slots, host_path):
    nm_raw = subprocess.check_output(['llvm-nm', '-n', str(host_path)], text=True)
    syms = {int(p[0], 16): p[2] for p in (l.strip().split() for l in nm_raw.splitlines()) if len(p) >= 3}
    data = Path(host_path).read_bytes()

    ztv_ioservice = [a for a, n in syms.items() if n == '__ZTV9IOService'][0]
    file_off = ztv_ioservice - 0xfffffff007004000
    vtable_host_ioservice = data[file_off + 16 : file_off + 16 + 1352]
    host_ioservice_slots = {idx: syms.get(struct.unpack_from('<Q', vtable_host_ioservice, idx)[0], '') 
                            for idx in range(0, len(vtable_host_ioservice), 8)}

    ztv_osobject = [a for a, n in syms.items() if n == '__ZTV8OSObject'][0]
    file_off_obj = ztv_osobject - 0xfffffff007004000
    vtable_host_osobject = data[file_off_obj + 16 : file_off_obj + 16 + 128]
    host_osobject_slots = {idx: syms.get(struct.unpack_from('<Q', vtable_host_osobject, idx)[0], '')
                           for idx in range(0, len(vtable_host_osobject), 8)}

    ztv_iouserclient = [a for a, n in syms.items() if n == '__ZTV12IOUserClient'][0]
    file_off_uc = ztv_iouserclient - 0xfffffff007004000
    vtable_host_iouserclient = data[file_off_uc + 16 : file_off_uc + 16 + 1496]
    host_iouserclient_slots = {idx: syms.get(struct.unpack_from('<Q', vtable_host_iouserclient, idx)[0], '')
                               for idx in range(0, len(vtable_host_iouserclient), 8)}

    slots_by_addr = {addr: (idx, slot, dest, fixup) for idx, (addr, slot, dest, fixup) in enumerate(signed_slots)}

    member = collection.member(APFS_IDENT)
    apfs_symbols = collection.symbols(member)
    
    ztv_classes = {}
    for sym_name, sym_addr in apfs_symbols.items():
        if sym_name.startswith("__ZTV") and not "MetaClass" in sym_name:
            cname = sym_name[5:]
            ztv_classes[cname] = sym_addr + 16

    # Demangle all symbols using llvm-cxxfilt
    all_symbols_to_demangle = set(host_ioservice_slots.values()) | set(host_osobject_slots.values()) | set(host_iouserclient_slots.values())
    for addr, slot, dest, fixup in signed_slots:
        if dest:
            all_symbols_to_demangle.add(dest)

    filt_proc = subprocess.Popen(['llvm-cxxfilt'], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    dem_raw, _ = filt_proc.communicate('\n'.join(all_symbols_to_demangle))
    dem_map = dict(zip(all_symbols_to_demangle, dem_raw.splitlines()))

    def get_sig(mangled):
        dem = dem_map.get(mangled, mangled)
        if '::' in dem:
            return dem.split('::', 1)[1]
        return dem

    total_bridged = 0
    for cname, vtable_base in ztv_classes.items():
        class_slots = {}
        for off in range(0, 350 * 8, 8):
            addr = vtable_base + off
            if addr in slots_by_addr:
                idx, slot, dest, fixup = slots_by_addr[addr]
                class_slots[off] = (addr, idx, slot, dest, fixup)
            else:
                break
        
        if len(class_slots) < 16:
            continue

        bs_by_sig = {}
        for off, (addr, idx, slot, dest, fixup) in class_slots.items():
            if dest and "RESERVED" not in dest:
                sig = get_sig(dest)
                bs_by_sig[sig] = (dest, fixup)

        if "UserClient" in cname:
            host_template = host_iouserclient_slots
        elif len(class_slots) >= 169:
            host_template = host_ioservice_slots
        else:
            host_template = host_osobject_slots

        cls_count = 0
        for h_off, h_name in sorted(host_template.items()):
            if h_off not in class_slots:
                continue
            addr, idx, slot, current_dest, fixup = class_slots[h_off]
            if "RESERVED" not in current_dest and current_dest != "__ZN8OSObject4initEv":
                continue

            h_sig = get_sig(h_name)
            matched = bs_by_sig.get(h_sig)
            if matched:
                matched_dest, matched_fixup = matched
                if matched_dest != current_dest:
                    signed_slots[idx] = (addr, slot, matched_dest, matched_fixup)
                    cls_count += 1
                    total_bridged += 1

        print(f"  Vtable {cname} ({len(class_slots)} slots): bridged {cls_count} Darwin 19 call slots")

    print(f"Total VTable call slots bridged across all APFS classes: {total_bridged}")
    return total_bridged


def build_base_vtables(collection, host_symbols, signed_slots, missing_host, prefix):
    all_syms = {}
    for ident in (KERNEL_IDENT, STORAGE_IDENT):
        m = collection.member(ident)
        all_syms.update({v: k for k, v in collection.symbols(m).items()})

    # Build host vtable mapping from host kernel candidate for unpadded method overlay
    host_vtable_methods = {}
    try:
        with open(DEFAULT_HOST, 'rb') as f:
            cand_bytes = f.read()
        res = subprocess.run(['llvm-nm', '-n', str(DEFAULT_HOST)], capture_output=True, text=True, check=True)
        cand_syms = []
        for line in res.stdout.splitlines():
            parts = line.strip().split()
            if len(parts) >= 3:
                try: cand_syms.append((int(parts[0], 16), parts[2]))
                except ValueError: pass
        sym_by_addr = dict(cand_syms)
        addr_by_sym = {s[1]: s[0] for s in cand_syms}

        for ztv_name, _, _ in BASE_ZTV_SPECS:
            host_ztv_addr = addr_by_sym.get(ztv_name)
            if not host_ztv_addr: continue
            host_vptr_off = (host_ztv_addr - 0xfffffff007004000) + 0x10
            slots = {}
            for off in range(0, 0x180, 8):
                val = struct.unpack_from('<Q', cand_bytes, host_vptr_off + off)[0]
                if val == 0:
                    break
                name = sym_by_addr.get(val)
                if name and not name.endswith('MetaClassD1Ev') and not name.endswith('gMetaClassE'):
                    slots[off] = name
            host_vtable_methods[ztv_name] = slots
        print(f"Loaded host vtable methods for {len(host_vtable_methods)} classes")
    except Exception as e:
        print(f"Warning: could not load host vtable methods: {e}")

    asm_lines = [
        f".section __DATA_CONST,{prefix}_ztv,regular",
        ".p2align 3",
    ]

    overlay_count = 0
    for ztv_name, owner_ident, vtable_size in BASE_ZTV_SPECS:
        m = collection.member(owner_ident)
        vstart = collection.symbols(m)[ztv_name]
        region = collection.segments(m)['__DATA_CONST']
        fixups = {region[0] + f.offset: f for f in collection.fixups(region)
                  if vstart <= region[0] + f.offset < vstart + vtable_size}

        asm_lines += [
            f".globl {prefix}_base_{ztv_name}",
            f"{prefix}_base_{ztv_name}:",
        ]
        for off in range(0, vtable_size, 8):
            slot_addr = vstart + off
            slot_label = f"{prefix}_base_{ztv_name}_{off:x}"
            vptr_off = off - 0x10
            if slot_addr in fixups:
                f = fixups[slot_addr]
                if f.authenticated:
                    sym = all_syms.get(f.target)
                    if not sym and off == 0x10:
                        if ztv_name == '__ZTV9IOService': sym = '__ZN9IOServiceD1Ev'
                        elif ztv_name == '__ZTV12IOUserClient': sym = '__ZN12IOUserClientD1Ev'
                        elif ztv_name == '__ZTV25IOGeneralMemoryDescriptor': sym = '__ZN25IOGeneralMemoryDescriptorD1Ev'
                        elif ztv_name == '__ZTV12OSDictionary': sym = '__ZN12OSDictionaryD1Ev'
                        elif ztv_name == '__ZTV7OSArray': sym = '__ZN7OSArrayD1Ev'
                        elif ztv_name == '__ZTV5OSSet': sym = '__ZN5OSSetD1Ev'
                        elif ztv_name == '__ZTV6OSData': sym = '__ZN6OSDataD1Ev'
                        elif ztv_name == '__ZTV8OSString': sym = '__ZN8OSStringD1Ev'
                        elif ztv_name == '__ZTV8OSSymbol': sym = '__ZN8OSSymbolD1Ev'
                        elif ztv_name == '__ZTV8OSNumber': sym = '__ZN8OSNumberD1Ev'
                        elif ztv_name == '__ZTV11OSSerialize': sym = '__ZN11OSSerializeD1Ev'
                    if not sym:
                        raise RuntimeError(f"Could not resolve authenticated target for {ztv_name} + 0x{off:x}")

                    # Check if this is a _RESERVED padding slot that can be overlaid with a host method
                    is_os_container = ztv_name in ('__ZTV12OSDictionary', '__ZTV7OSArray', '__ZTV5OSSet', '__ZTV6OSData', '__ZTV8OSString', '__ZTV8OSSymbol', '__ZTV8OSNumber', '__ZTV11OSSerialize')
                    is_osdict_host_lookup = (ztv_name == '__ZTV12OSDictionary' and vptr_off in (0x138, 0x140, 0x148))
                    if ('_RESERVED' in sym or sym == '__ZN8OSObject4initEv' or (is_os_container and vptr_off == 0xb0) or is_osdict_host_lookup) and ztv_name in host_vtable_methods and vptr_off in host_vtable_methods[ztv_name]:
                        host_override = host_vtable_methods[ztv_name][vptr_off]
                        asm_lines += [f"{slot_label}:", f".quad {host_override}"]
                        overlay_count += 1
                        continue

                    if sym not in host_symbols:
                        missing_host.add(sym)
                    signed_slots.append((slot_addr, slot_label, sym, f))
                    asm_lines += [f"{slot_label}:", ".quad 0"]
                else:
                    target_sym = all_syms.get(f.target, '0')
                    asm_lines += [f"{slot_label}:", f".quad {target_sym}"]
            else:
                asm_lines += [f"{slot_label}:", ".quad 0"]

    print(f"Synthesized {len(BASE_ZTV_SPECS)} Big Sur base vtables with {overlay_count} host method overlays ({len(asm_lines)} asm lines)")
    return asm_lines


def build_apfs_object(collection, host_symbols, adapt_probe=False):
    prefix = "_rvn_apfs"
    owners = provider_symbols(collection)

    mach_sections = {
        "__TEXT": f"__TEXT,{prefix}_ro,regular",
        "__TEXT_EXEC": "__TEXT,__text,regular,pure_instructions",
        "__DATA_CONST": f"__DATA_CONST,{prefix}_const,regular",
        "__DATA": f"__DATA,{prefix}_data,regular",
    }

    member = collection.member(APFS_IDENT)
    native = collection.segments(member)
    sections = {name: native[name] for name in mach_sections}
    assert set(native) == {*sections, "__LINKEDIT"}

    all_symbols = collection.symbols(member)
    labels = defaultdict(set)
    aliases = set()

    # Map defined APFS symbols
    for sym_name, sym_addr in all_symbols.items():
        if sym_name in CLASHING_SYMBOLS:
            # Keep clashing symbols internal / private
            labels[sym_addr].add(f"{prefix}_local_{sym_name.lstrip('_')}")
            if sym_name == "_kmod_info":
                labels[sym_addr].add("_apfs_kmod_info")
                aliases.add("_apfs_kmod_info")
            elif sym_name == "__start":
                labels[sym_addr].add(f"{prefix}_start")
                aliases.add(f"{prefix}_start")
        else:
            labels[sym_addr].add(sym_name)
            aliases.add(sym_name)

    edits = {}
    external = {}
    missing_host = set()
    signed_slots = []
    fixup_summary = Counter()

    def local(address):
        assert address_range(sections, address) is not None, hex(address)
        name = f"{prefix}_{address - sections['__TEXT'][0]:x}"
        labels[address].add(name)
        return name

    def target_symbol(address):
        if address_range(sections, address) is not None:
            # Check if there is already a label at this address
            if address in labels:
                return sorted(labels[address])[0]
            return local(address)
        if address in external:
            return external[address]["symbol"]

        matching = [ident for ident, (segments, _) in owners.items()
                    if address_range(segments, address) is not None]
        assert matching, f"No provider for external address {hex(address)}"
        owner = matching[0]
        names = sorted(owners[owner][1][address])
        assert names, f"No symbol name for address {hex(address)} in {owner}"

        ztv_matches = [n for n in names if n in BASE_ZTV_NAMES]
        if ztv_matches:
            ztv_name = ztv_matches[0]
            chosen = f"{prefix}_base_{ztv_name}"
            original = ztv_name
        elif any(n in LIBKERN_FACTORIES for n in names):
            factory = next(n for n in names if n in LIBKERN_FACTORIES)
            chosen = LIBKERN_FACTORIES[factory]
            original = factory
        elif owner == CRYPTO_IDENT:
            original = names[0]
            chosen = "_rvn_cc_" + original[1:]
        elif "_zone_create" in names:
            chosen = "_rvn_apfs_zone_create"
            original = "_zone_create"
        elif adapt_probe and "_kmem_alloc_external" in names:
            original = "_kmem_alloc_external"
            chosen = "_rvn_apfs_kmem_alloc"
        else:
            # If any alias is in host_symbols, prefer it
            available = [n for n in names if n in host_symbols]
            if available:
                chosen = available[0]
                original = chosen
            else:
                original = names[0]
                chosen = original

        if chosen not in host_symbols and not chosen.startswith(f"{prefix}_base_"):
            missing_host.add(chosen)
        external[address] = {"provider": owner, "original": original, "aliases": names, "symbol": chosen}
        return chosen

    # Process fixups in data segments
    for name in ("__DATA_CONST", "__DATA"):
        region = sections[name]
        for fixup in collection.fixups(region):
            address = region[0] + fixup.offset
            destination = target_symbol(fixup.target)
            if fixup.authenticated:
                signed_slots.append((address, local(address), destination, fixup))
                replacement = ".quad 0"
                fixup_summary["authenticated"] += 1
            else:
                replacement = f".quad {destination}"
                fixup_summary["plain"] += 1
            assert address not in edits, hex(address)
            edits[address] = (8, replacement)

    # Bridge Darwin 19 OSMetaClass::allocClassWithName ABI shift
    # In Darwin 19, allocClassWithName invokes metaClass->alloc() at [vtable + 0x68].
    # In Big Sur (Darwin 20), Apple inserted 8 reserved virtual methods in OSMetaClassBase,
    # pushing alloc() down to 0xa8 (offset diff = +0x40 bytes) and leaving offset 0x68
    # occupied by _RESERVEDOSMetaClassBase0.
    # We bridge Darwin 19 callers by pointing offset 0x68 (alloc_addr - 0x40) to MetaClass::alloc
    # for all 11 APFS metaclasses while keeping Big Sur's native offset 0xa8 intact.
    alloc_slots = {addr: (dest, fixup) for addr, slot, dest, fixup in signed_slots if dest.endswith("MetaClass5allocEv")}
    remapped_count = 0
    for alloc_addr, (alloc_dest, alloc_fixup) in alloc_slots.items():
        d19_addr = alloc_addr - 0x40
        for idx, (s_addr, s_slot, s_dest, s_fixup) in enumerate(signed_slots):
            if s_addr == d19_addr:
                signed_slots[idx] = (s_addr, s_slot, alloc_dest, alloc_fixup)
                remapped_count += 1
                break
    print(f"Remapped {remapped_count}/{len(alloc_slots)} Darwin 19 OSMetaClass alloc slots (offset 0x68)")

    # Bridge Darwin 19 IOService and OSObject VTable padding methods
    # In Big Sur, Apple inserted 128 reserved dummy virtual methods (OSMetaClassBase: 8,
    # OSObject: 16, IORegistryEntry: 32, IOService: 64, IOStorage: 8) as compatibility padding.
    # The host Darwin 19 kernel was built with APPLE_KEXT_VTABLE_PADDING=0 (embedded ABI),
    # meaning host virtual call sites call through the unpadded offsets.
    # We bridge all host call sites by populating the unused _RESERVED dummy slots
    # with the actual implementation pointers so host callers execute the real methods.
    bridge_apfs_vtables(collection, signed_slots, DEFAULT_HOST)

    # Synthesize Big Sur padded base class vtables for superclass calls
    base_vtable_lines = build_base_vtables(collection, host_symbols, signed_slots, missing_host, prefix)

    # Process ADRP instructions in __TEXT_EXEC
    text_start, _, file_offset, text_size = sections["__TEXT_EXEC"]
    code = collection.image[file_offset:file_offset + text_size]

    if adapt_probe:
        # In this pinned provider, probe() receives the source-built GPT IOMedia.
        # Translate only calls on that receiver. Calls on APFS-owned objects
        # continue through their original authenticated vtables.
        probe = collection.symbols(member)["__ZN24AppleAPFSContainerScheme5probeEP9IOServicePi"]
        media_calls = {
            0x094: "get_property",
            0x0d0: "is_formatted",
            0x12c: "block_size",
            0x16c: "block_size",
            0x1a0: "block_size",
            0x1f4: "open",
            0x29c: "read",
            0x3b4: "block_size",
            0x588: "close",
            0x83c: "size",
        }
        crypto_check = collection.symbols(member)["__ZL13isDevHWCryptoP7IOMedia"]
        sites = {probe + offset: method for offset, method in media_calls.items()}
        sites[crypto_check + 0x58] = "get_property_in_plane"
        start = collection.symbols(member)["__ZN24AppleAPFSContainerScheme5startEP9IOService"]
        for offset, method in {
            0x4d4: "get_property_in_plane",
            0x684: "block_size",
            0x6d0: "set_string_property",
            0x82c: "attributes",
            0x868: "is_writable",
        }.items():
            sites[start + offset] = method
        # The synthesized media's UUID property can come from a source-built
        # OSString even though the enclosing media has a Big Sur vtable.
        container_probe = collection.symbols(member)["__ZN18AppleAPFSContainer5probeEP9IOServicePi"]
        sites[container_probe + 0x480] = "string_cstr"
        # These property searches climb into the host partition and device
        # registry, where both registry layouts can appear.
        property_probe = collection.symbols(member)["__ZL27search_for_boolean_propertyP15IORegistryEntryPKc"]
        sites[property_probe + 0x50] = "copy_property_in_plane"
        external_probe = collection.symbols(member)["__ZL22_container_is_externalPvP10dev_handle"]
        sites[external_probe + 0x234] = "iterator_next_object"  # slot 0x148 on the getParentIterator result
        # Same loop: parent walk over host registry entries.
        sites[external_probe + 0x2c8] = "copy_property_in_plane"  # entry->copyProperty(char*, plane, 3)
        sites[external_probe + 0x3d4] = "iterator_next_object"    # iter->getNextObject() (loop tail)
        # iokit_read: descriptor prepare/complete and IOStorage::read on host objects.
        iokit_read = collection.symbols(member)["__ZL10iokit_readP10dev_handlexmPvP12crypto_statei"]
        sites[iokit_read + 0xd4] = "md_prepare"
        sites[iokit_read + 0x128] = "read"
        sites[iokit_read + 0x160] = "md_complete"
        # AppleAPFSContainerScheme::read forwards host-built descriptors and
        # host partition media through Big Sur slots.
        scheme_read = collection.symbols(member)["__ZN24AppleAPFSContainerScheme4readEP9IOServiceyP18IOMemoryDescriptorP19IOStorageAttributesP19IOStorageCompletion"]
        sites[scheme_read + 0x088] = "number_add"
        sites[scheme_read + 0x0c8] = "md_get_length"
        sites[scheme_read + 0x104] = "number_add"
        sites[scheme_read + 0x164] = "md_get_length"
        sites[scheme_read + 0x200] = "async_read"
        tail = scheme_read + 0x364
        instruction, = struct.unpack_from("<I", code, tail - text_start)
        if instruction != 0xd71f08e6 or tail in edits:  # braa x7, x6
            raise ValueError(f"Unexpected tail call at {tail:#x}: {instruction:#x}")
        edits[tail] = (4, "b _rvn_apfs_host_media_async_read")
        # Scheme open/close forward to the host partition media.
        scheme_open = collection.symbols(member)["__ZN24AppleAPFSContainerScheme10handleOpenEP9IOServicejPv"]
        for off in (0x15c, 0x1b8, 0x294):
            sites[scheme_open + off] = "open"
        sites[scheme_open + 0x2d4] = "close"
        scheme_close = collection.symbols(member)["__ZN24AppleAPFSContainerScheme11handleCloseEP9IOServicej"]
        for off in (0x224, 0x274):
            sites[scheme_close + off] = "open"
        for off in (0x2b4, 0x2f8):
            sites[scheme_close + off] = "close"
        # Downstream host-object property/string/dictionary call sites after _nx_kernel_mount.
        fetch_bsd = collection.symbols(member)["__ZN18AppleAPFSContainer12fetchBSDNameEv"]
        sites[fetch_bsd + 0x0b8] = "string_cstr"
        clear_crypto = collection.symbols(member)["__ZN15AppleAPFSVolume11clearCryptoEv"]
        sites[clear_crypto + 0x0d8] = "string_cstr"
        set_props = collection.symbols(member)["__ZN18AppleAPFSContainer22setContainerPropertiesEPK2nx"]
        sites[set_props + 0x1d0] = "string_equals_cstr"
        sites[set_props + 0x20c] = "string_equals_cstr"
        sites[external_probe + 0x148] = "dict_get_object"
        sites[external_probe + 0x318] = "dict_get_object"
        sites[external_probe + 0x360] = "string_equals_cstr"
        # DeviceTree (/chosen), _ScanForMediumType, and volume helper call sites.
        hib_unlock = collection.symbols(member)["_apfs_is_hibernate_unlock"]
        sites[hib_unlock + 0x080] = "get_property"
        sites[hib_unlock + 0x0b8] = "data_bytes"
        scan_med = collection.symbols(member)["_ScanForMediumType"]
        sites[scan_med + 0x0b8] = "get_parent_entry"
        sites[scan_med + 0x110] = "copy_property_in_plane"
        sites[scan_med + 0x168] = "dict_get_object"
        sites[scan_med + 0x1b4] = "string_cstr"
        root_vol = collection.symbols(member)["_apfs_is_root_volume"]
        sites[root_vol + 0x09c] = "get_property"
        sites[root_vol + 0x0e0] = "get_property"
        sites[root_vol + 0x118] = "data_bytes"
        sites[root_vol + 0x184] = "data_bytes"
        dt_prop = collection.symbols(member)["__ZL11DT_propertyPKcS0_PP8OSObject"]
        sites[dt_prop + 0x07c] = "copy_property_cstr"
        extract_rh = collection.symbols(member)["_apfs_extract_root_hash_arm"]
        sites[extract_rh + 0x094] = "data_length"
        sites[extract_rh + 0x0dc] = "data_length"
        sites[extract_rh + 0x118] = "data_bytes"
        gpt_guid = collection.symbols(member)["__ZL12get_gpt_guidP15IORegistryEntry"]
        sites[gpt_guid + 0x0a4] = "copy_property_in_plane"
        sites[gpt_guid + 0x0f4] = "get_parent_entry"
        vnode_dev = collection.symbols(member)["__ZL17get_vnode_for_devPKcPK7IOMediabPb"]
        sites[vnode_dev + 0x0dc] = "get_property"
        sites[vnode_dev + 0x120] = "get_property"
        sites[vnode_dev + 0x184] = "number_u32"
        sites[vnode_dev + 0x1c0] = "number_u32"
        nx_mount = collection.symbols(member)["_nx_kernel_mount"]
        sites[nx_mount + 0x2330] = "get_property"
        sites[nx_mount + 0x236c] = "get_property"
        meta_crypto = collection.symbols(member)["_apfs_meta_crypto_state_init"]
        sites[meta_crypto + 0x6f4] = "string_cstr"
        container_load = collection.symbols(member)["_container_load"]
        sites[container_load + 0x2d0] = "string_cstr"
        sites[container_load + 0x568] = "string_cstr"
        sites[container_load + 0x610] = "number_u32"
        lookup_devno = collection.symbols(member)["__ZL21lookup_registry_devnoiPciPb"]
        sites[lookup_devno + 0x258] = "get_property"
        sites[lookup_devno + 0x294] = "string_cstr"
        vfs_mount = collection.symbols(member)["_apfs_vfsop_mount"]
        sites[vfs_mount + 0x0aac] = "number_u32"
        sites[vfs_mount + 0x0ae8] = "number_u32"
        sites[vfs_mount + 0x1858] = "copy_property_in_plane"
        sites[vfs_mount + 0x1890] = "string_cstr"
        sites[vfs_mount + 0x197c] = "number_u32"
        sites[vfs_mount + 0x19b8] = "number_u32"
        sites[vfs_mount + 0x2abc] = "get_property"
        sites[vfs_mount + 0x2afc] = "get_property"
        sites[vfs_mount + 0x2b3c] = "number_u32"
        sites[vfs_mount + 0x2b78] = "number_u32"
        handle_mount = collection.symbols(member)["_handle_mount"]
        sites[handle_mount + 0x0858] = "string_equals_cstr"
        copy_child_cont = collection.symbols(member)["__ZL20copy_child_containerP9IOService"]
        sites[copy_child_cont + 0x0050] = "get_child_iterator"
        sites[copy_child_cont + 0x0098] = "iterator_next_object"
        get_child_ent = collection.symbols(member)["__ZL15get_child_entryP9IOServicePKc"]
        sites[get_child_ent + 0x0058] = "get_child_iterator"
        sites[get_child_ent + 0x00a4] = "iterator_next_object"
        set_ext_info = collection.symbols(member)["__ZL24setContainerExtentedInfoPKcP12OSDictionary"]
        sites[set_ext_info + 0x009c] = "get_child_iterator"
        sites[set_ext_info + 0x00e4] = "iterator_next_object"
        # Mount & container_load host IOMedia / OSString / OSDictionary call sites
        sites[container_load + 0x0280] = "copy_property_in_plane"
        sites[container_load + 0x0530] = "get_property"
        sites[container_load + 0x05d4] = "get_property"
        sites[vfs_mount + 0x0960] = "get_parent_entry"
        sites[vfs_mount + 0x0a2c] = "get_property"
        sites[vfs_mount + 0x0a6c] = "get_property"
        sites[vfs_mount + 0x18fc] = "get_property"
        sites[vfs_mount + 0x193c] = "get_property"
        sites[vfs_mount + 0x1b88] = "get_property_in_plane"
        update_mntfrom = collection.symbols(member)["__ZL14update_mntfromP5mountP7IOMediab"]
        sites[update_mntfrom + 0x0064] = "get_property"
        sites[update_mntfrom + 0x00a0] = "string_cstr"
        nx_is_virtual = collection.symbols(member)["_nx_is_virtual"]
        sites[nx_is_virtual + 0x0068] = "copy_property_in_plane"
        sites[nx_is_virtual + 0x00c0] = "dict_get_object"
        sites[nx_is_virtual + 0x010c] = "string_cstr"
        for address, method in sites.items():
            instruction, = struct.unpack_from("<I", code, address - text_start)
            if instruction != 0xd73f0928 or address in edits:
                raise ValueError(f"Unexpected instruction at APFS host media call {address:#x}")
            edits[address] = (4, f"bl _rvn_apfs_host_media_{method}")
    adrp = Counter()
    for i in range(0, text_size, 4):
        word = struct.unpack_from("<I", code, i)[0]
        address = text_start + i
        if (word & 0x9f000000) == 0x90000000:  # ADRP
            imm = signed((((word >> 5) & 0x7ffff) << 2) | ((word >> 29) & 3), 21)
            target = (address & ~4095) + imm * 4096
            region = address_range(sections, target)
            assert region is not None, (hex(address), hex(target))
            if region != "__TEXT_EXEC":
                edits[address] = (4, f"adrp x{word & 31}, {local(target)}@PAGE")
                adrp[region] += 1

    boundary_names = {"__TEXT_EXEC": "text", "__DATA_CONST": "const", "__DATA": "data"}

    def emit_body(name, region):
        start, virtual_size, file_off, file_size = region
        end = start + virtual_size
        file_end = start + file_size
        assert start % 0x4000 == 0 and virtual_size % 0x4000 == 0
        at = start
        lines = [f".section {mach_sections[name]}", ".p2align 14"]
        boundary = boundary_names.get(name)
        if boundary:
            lines += [f".globl {prefix}_{boundary}_begin, {prefix}_{boundary}_end",
                      f"{prefix}_{boundary}_begin:"]
        events = sorted(address for address in (labels.keys() | edits.keys() | {end})
                        if start <= address < end or address == end)
        for address in events:
            assert address >= at, (name, hex(address), hex(at))
            if at < min(address, file_end):
                size = min(address, file_end) - at
                lines.append(f'.incbin "{BOOTKC}", {file_off + at - start}, {size}')
                at += size
            if address > at:
                lines.append(f".zero {address - at}")
                at = address
            if address == end:
                continue
            for label in sorted(labels.get(address, [])):
                lines += [f".globl {label}" if label in aliases else f".private_extern {label}",
                          f"{label}:"]
            if address in edits:
                width, replacement = edits[address]
                lines.append(replacement)
                at += width
        if boundary:
            lines.append(f"{prefix}_{boundary}_end:")
        return lines

    assembly = []
    for name, region in sections.items():
        assembly.extend(emit_body(name, region))

    # Emit synthesized base class vtables
    assembly.extend(base_vtable_lines)

    # Emit PAC fixup table
    assembly += [
        f".section __DATA_CONST,{prefix}_fix,regular",
        ".p2align 3",
        f".globl {prefix}_fixups_begin, {prefix}_fixups_end",
        f"{prefix}_fixups_begin:",
    ]
    for _, slot, destination, fixup in signed_slots:
        assembly += [
            f".quad {slot}, {destination}",
            f".short {fixup.diversity}",
            f".byte {fixup.key}, {int(fixup.address_diversity)}",
            ".long 0",
        ]
    assembly.append(f"{prefix}_fixups_end:")

    return assembly, {
        "module": APFS_IDENT,
        "fixup_counts": dict(fixup_summary),
        "relocated_adrp_counts": dict(adrp),
        "external_targets": external,
        "missing_from_host": sorted(missing_host),
        "defined_symbols": len(all_symbols),
        "exported_aliases": len(aliases),
    }



ZLIB_IDENT = "com.apple.AppleFSCompression.AppleFSCompressionTypeZlib"


def build_fscomp_zlib_object(collection, host_symbols):
    """Extract AppleFSCompressionTypeZlib from Big Sur KC and emit relocatable assembly."""
    prefix = "_rvn_zlib"
    owners = provider_symbols(collection)
    mach_sections = {
        "__TEXT": f"__TEXT,{prefix}_ro,regular",
        "__TEXT_EXEC": "__TEXT,__text,regular,pure_instructions",
        "__DATA_CONST": f"__DATA_CONST,{prefix}_const,regular",
        "__DATA": f"__DATA,{prefix}_data,regular",
    }

    member = collection.member(ZLIB_IDENT)
    native = collection.segments(member)
    sections = {name: native[name] for name in mach_sections}
    all_symbols = collection.symbols(member)

    labels = defaultdict(set)
    aliases = set()
    for sym_name, sym_addr in all_symbols.items():
        if sym_name in CLASHING_SYMBOLS:
            labels[sym_addr].add(f"{prefix}_local_{sym_name.lstrip('_')}")
            if sym_name == "_kmod_info":
                labels[sym_addr].add("_fscomp_zlib_kmod_info")
                aliases.add("_fscomp_zlib_kmod_info")
        else:
            labels[sym_addr].add(f"{prefix}_{sym_name.lstrip('_')}")

    edits = {}
    external = {}
    missing_host = set()
    signed_slots = []

    def local(address):
        assert address_range(sections, address) is not None, hex(address)
        name = f"{prefix}_{address - sections['__TEXT'][0]:x}"
        labels[address].add(name)
        return name

    def target_symbol(address):
        if address_range(sections, address) is not None:
            if address in labels:
                return sorted(labels[address])[0]
            return local(address)
        if address in external:
            return external[address]["symbol"]
        matching = [ident for ident, (segments, _) in owners.items()
                    if address_range(segments, address) is not None]
        if len(matching) != 1:
            raise ValueError(f"External target {address:#x} owned by {matching}")
        ident = matching[0]
        _, by_address = owners[ident]
        candidates = sorted(by_address.get(address, []))
        chosen = next((c for c in candidates if c in host_symbols), None)
        if not chosen:
            chosen = candidates[0] if candidates else f"_missing_{address:x}"
            missing_host.add(chosen)
        external[address] = {"symbol": chosen, "owner": ident}
        return chosen

    for name, region in sections.items():
        if name not in ("__DATA_CONST", "__DATA"):
            continue
        start = region[0]
        for fixup in collection.fixups(region):
            slot_addr = start + fixup.offset
            slot = local(slot_addr)
            dest = target_symbol(fixup.target)
            if fixup.authenticated:
                signed_slots.append((slot_addr, slot, dest, fixup))
                edits[slot_addr] = (8, ".quad 0")
            else:
                edits[slot_addr] = (8, f".quad {dest}")

    # Export AppleFSCompressionTypeZlib::start as _fscomp_zlib_register_all and bypass
    # super::start(provider) / provider->retain() so it can register decompressors directly.
    start_fn = sections["__TEXT_EXEC"][0] + 0x9840
    labels[start_fn].add("_fscomp_zlib_register_all")
    aliases.add("_fscomp_zlib_register_all")
    edits[start_fn + 0xa0] = (4, f"b {local(start_fn + 0xf8)}")

    text_start, _, file_off, file_size = sections["__TEXT_EXEC"]
    code = collection.image[file_off:file_off + file_size]
    for off in range(0, len(code), 4):
        word, = struct.unpack_from("<I", code, off)
        address = text_start + off
        if address in edits:
            continue
        if (word & 0x9f000000) == 0x90000000:
            imm = signed((((word >> 5) & 0x7ffff) << 2) | ((word >> 29) & 3), 21)
            target = (address & ~4095) + imm * 4096
            region = address_range(sections, target)
            assert region is not None, (hex(address), hex(target))
            if region != "__TEXT_EXEC":
                edits[address] = (4, f"adrp x{word & 31}, {local(target)}@PAGE")

    boundary_names = {"__TEXT_EXEC": "text", "__DATA_CONST": "const", "__DATA": "data"}
    assembly = []
    for name, region in sections.items():
        start, virtual_size, seg_off, seg_fsize = region
        end = start + virtual_size
        file_end = start + seg_fsize
        at = start
        lines = [f".section {mach_sections[name]}", ".p2align 14"]
        boundary = boundary_names.get(name)
        if boundary:
            lines += [f".globl {prefix}_{boundary}_begin, {prefix}_{boundary}_end",
                      f"{prefix}_{boundary}_begin:"]
        events = sorted(address for address in (labels.keys() | edits.keys() | {end})
                        if start <= address < end or address == end)
        for address in events:
            if at < min(address, file_end):
                size = min(address, file_end) - at
                lines.append(f'.incbin "{BOOTKC}", {seg_off + at - start}, {size}')
                at += size
            if address > at:
                lines.append(f".zero {address - at}")
                at = address
            if address == end:
                continue
            for label in sorted(labels.get(address, [])):
                lines += [f".globl {label}" if label in aliases else f".private_extern {label}",
                          f"{label}:"]
            if address in edits:
                width, replacement = edits[address]
                lines.append(replacement)
                at += width
        if boundary:
            lines.append(f"{prefix}_{boundary}_end:")
        assembly.extend(lines)

    assembly += [
        f".section __DATA_CONST,{prefix}_fix,regular",
        ".p2align 3",
        f".globl {prefix}_fixups_begin, {prefix}_fixups_end",
        f"{prefix}_fixups_begin:",
    ]
    for _, slot, destination, fixup in signed_slots:
        assembly += [
            f".quad {slot}, {destination}",
            f".short {fixup.diversity}",
            f".byte {fixup.key}, {int(fixup.address_diversity)}",
            ".long 0",
        ]
    assembly.append(f"{prefix}_fixups_end:")
    return assembly, missing_host, len(signed_slots)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--adapt-probe", action="store_true")
    options = parser.parse_args()
    output = BUILD_APFS / "host-media-probe" if options.adapt_probe else BUILD_APFS
    output.mkdir(exist_ok=True)
    print(f"Reading host symbols from {DEFAULT_HOST}...")
    nm_out = subprocess.check_output(["llvm-nm", str(DEFAULT_HOST)], text=True)
    host_symbols = set()
    for line in nm_out.splitlines():
        parts = line.strip().split()
        if len(parts) >= 3 and parts[1] not in ("U", "u"):
            host_symbols.add(parts[2])
    print(f"Loaded {len(host_symbols)} host symbols.")

    with BOOTKC.open("rb") as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as image:
        collection = KernelCollection(stream, image)
        assembly, report = build_apfs_object(collection, host_symbols, options.adapt_probe)
        zlib_asm, zlib_missing, zlib_slots = build_fscomp_zlib_object(collection, host_symbols)

    source_path = output / "apfs-kernel.S"
    print(f"Writing assembly to {source_path} ({len(assembly)} lines)...")
    source_path.write_text("\n".join(assembly) + "\n")

    obj_path = output / "apfs-kernel.o"
    print(f"Compiling {source_path} to {obj_path}...")
    compile_cmd = [
        "/usr/bin/clang", "-target", "aarch64-apple-darwin19.6",
        "-c", str(source_path), "-o", str(obj_path)
    ]
    subprocess.run(compile_cmd, check=True)

    zlib_s = output / "fscomp-zlib-kernel.S"
    zlib_o = output / "fscomp-zlib-kernel.o"
    zlib_s.write_text("\n".join(zlib_asm) + "\n")
    subprocess.run([
        "/usr/bin/clang", "-target", "aarch64-apple-darwin19.6",
        "-c", str(zlib_s), "-o", str(zlib_o)
    ], check=True)
    print(f"Built {zlib_o} (signed_slots={zlib_slots}, missing_host={sorted(zlib_missing)})")

    undef = subprocess.check_output(["llvm-nm", "-u", str(obj_path)], text=True).split()
    report["host_media_probe_adapter"] = options.adapt_probe
    report["object"] = str(obj_path)
    report["object_sha256"] = hashlib.sha256(obj_path.read_bytes()).hexdigest()
    report["undefined_count"] = len(undef)
    report["undefined_symbols"] = sorted(undef)

    report_path = output / "apfs-kernel-object.json"
    report_path.write_text(json.dumps(report, indent=2) + "\n")

    print(json.dumps({
        "status": "APFS Mach-O object successfully built",
        "object": str(obj_path),
        "size": obj_path.stat().st_size,
        "sha256": report["object_sha256"],
        "fixup_counts": report["fixup_counts"],
        "adrp_counts": report["relocated_adrp_counts"],
        "undefined_count": report["undefined_count"],
        "missing_from_host": len(report["missing_from_host"])
    }, indent=2))


if __name__ == "__main__":
    main()
