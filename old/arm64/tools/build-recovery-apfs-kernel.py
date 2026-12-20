#!/usr/bin/env python3
"""Build and package the isolated APFS-enabled Recovery kernel and profile for ravynOS ARM64."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import plistlib
import re
import shlex
import shutil
import subprocess

HERE = Path(__file__).resolve().parent
ARM = HERE.parent
ROOT = ARM.parent
NATIVE = ARM / "build/recovery-native-sandbox-85"
UTIL = ARM / "build/recovery-utilities-88"
APFS_BUILD = ARM / "build/recovery-apfs-01"
IMAGES = ARM / "images"
XNU = ARM / "build/xnu/DEVELOPMENT_ARM64_BCM2837"
TC = ROOT / "build/Toolchains/Default.xctoolchain/usr"
STEM = "kernel-recovery-85-native-quarantine-objects-hardware"
SOURCE = NATIVE / "libiosurface-native-surface.a"
ARCHIVE = UTIL / "libiosurface-with-pl050.a"
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--name", required=True, help="Name of a fresh APFS Recovery profile")
parser.add_argument("--adapt-probe", action="store_true", help="Use the isolated host IOMedia probe adapter")
options = parser.parse_args()
library_directory = APFS_BUILD / "host-media-probe" if options.adapt_probe else APFS_BUILD
APFS_LIB = library_directory / "libapfs_kernel.a"
OUT_PROFILE_NAME = options.name
if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", OUT_PROFILE_NAME):
    parser.error("profile name must contain only letters, digits, underscores, or hyphens")
out_profile_dir = IMAGES / OUT_PROFILE_NAME
if out_profile_dir.exists():
    parser.error(f"profile already exists: {out_profile_dir}")
OUTPUT = APFS_BUILD / OUT_PROFILE_NAME
OUTPUT.mkdir(exist_ok=True)
CANDIDATE = OUTPUT / "kernel-recovery-apfs.candidate"

assert APFS_LIB.exists(), f"APFS library missing: {APFS_LIB}"
assert ARCHIVE.exists(), f"Storage/pointer archive missing: {ARCHIVE}"

print("Step 1: Generate builtin-info-apfs.xml...")
src_xml = ARM / "build/runtime/storage/builtin-info.xml"
apfs_plist = ARM / "build/recovery-base-full-01/files/System/Library/Extensions/apfs.kext/Contents/Info.plist"
out_xml = OUTPUT / "builtin-info-apfs.xml"

base_data = src_xml.read_bytes().rstrip(b"\x00 \t\r\n")
entries = plistlib.loads(base_data)
apfs_dict = plistlib.loads(apfs_plist.read_bytes())

apfs_personalities = apfs_dict.get("IOKitPersonalities", {})
for p_name, p_val in apfs_personalities.items():
    p_val["CFBundleIdentifier"] = "com.apple.kernel"

apfs_entry = {
    "CFBundleDevelopmentRegion": apfs_dict.get("CFBundleDevelopmentRegion", "English"),
    "CFBundleExecutable": apfs_dict.get("CFBundleExecutable", "apfs"),
    "CFBundleIdentifier": "com.apple.kernel",
    "CFBundleInfoDictionaryVersion": apfs_dict.get("CFBundleInfoDictionaryVersion", "6.0"),
    "CFBundleName": apfs_dict.get("CFBundleName", "apfs"),
    "CFBundlePackageType": apfs_dict.get("CFBundlePackageType", "KEXT"),
    "CFBundleShortVersionString": apfs_dict.get("CFBundleShortVersionString", "1677.141.2"),
    "CFBundleSignature": apfs_dict.get("CFBundleSignature", "????"),
    "CFBundleVersion": apfs_dict.get("CFBundleVersion", "1677.141.2"),
    "IOKitPersonalities": apfs_personalities,
}
entries.append(apfs_entry)
out_xml.write_bytes(plistlib.dumps(entries, fmt=plistlib.FMT_XML))
print(f"Generated {out_xml} with {len(entries)} kext entries.")

print("Step 2: Prepare and compile kern_ravyn_rootless.c with APFS startup hook...")
rootless_src = ROOT / "src/ravynos/Kernel/xnu/bsd/kern/kern_ravyn_rootless.c"
patched_src = OUTPUT / "kern_ravyn_rootless.c"
content = rootless_src.read_text()

hook_target = "void\nravyn_rootless_compat_init(void)\n{"
hook_code = """void
ravyn_rootless_compat_init(void)
{
#if defined(__arm64__) && defined(ARM64_BOARD_CONFIG_BCM2837)
	extern int ravyn_native_apfs_init(void);
	int apfs_enabled = 1;
	PE_parse_boot_argn("ravyn_apfs", &apfs_enabled, sizeof(apfs_enabled));
	if (apfs_enabled) {
		ravyn_native_apfs_init();
	}
#endif"""

assert hook_target in content, "Could not find hook_target in kern_ravyn_rootless.c"
content = content.replace(hook_target, hook_code)
patched_src.write_text(content)

patched_obj = OUTPUT / "kern_ravyn_rootless.o"
rootless_cmd = [
    "/usr/bin/clang", "-DARM64_BOARD_CONFIG_BCM2837", "-target", "aarch64-apple-darwin19.6",
    "-mcpu=cortex-a53", "-include", str(ARM / "build/include/TargetConditionals.h"),
    "-DRAVYN_ARM64_STATIC_IOGRAPHICS=1", "-DRAVYN_ARM64_STATIC_IOSTORAGE=1",
    "-c", "-g", "-nostdinc", "-w", "-ferror-limit=10000", "-fno-builtin", "-fblocks",
    "-fno-common", "-fsigned-bitfields", "-fmerge-all-constants", "-fno-stack-clash-protection",
    "-fno-stack-check", "-mno-stack-arg-probe", "-mmacosx-version-min=10.15",
    "-DXNU_TARGET_OS_OSX", "-DPLATFORM_MacOSX", "-DAPPLE", "-DKERNEL", "-DKERNEL_PRIVATE",
    "-DXNU_KERNEL_PRIVATE", "-DPRIVATE", "-D__MACHO__=1", "-Dvolatile=__volatile", "-DMACH",
    "-DNO_DIRECT_RPC", "-DAH_ALL_CRYPTO", "-DTRAFFIC_MGT", "-DMULTICAST", "-DTCP_DROP_SYNFIN",
    "-DICMP_BANDLIM", "-DPSYNCH", "-DFLOW_DIVERT", "-DNECP", "-DCONTENT_FILTER",
    "-DPACKET_MANGLER", "-DOLD_SEMWAIT_SIGNAL", "-DCONFIG_WORKQUEUE", "-DNAMEDSTREAMS",
    "-DCONFIG_MNT_ROOTSNAP", "-DCONFIG_ROSV_STARTUP", "-DCONFIG_FIRMLINKS", "-DCONFIG_NFS_GSS", "-DCONFIG_NETBOOT", "-DIPSEC", "-DIPSEC_ESP",
    "-DCRYPTO_SHA2", "-DCONFIG_KN_HASHSIZE=48", "-DCONFIG_NC_HASH=2048", "-DCONFIG_VFS_NAMES=3072",
    "-DCONFIG_MAX_CLUSTERS=4", "-DCONFIG_MIN_NBUF=80", "-DCONFIG_MIN_NIOBUF=64",
    "-DCONFIG_NMBCLUSTERS=((1024 * 256) / MCLBYTES)", "-DCONFIG_TCBHASHSIZE=128",
    "-DCONFIG_ICMP_BANDLIM=50", "-DCONFIG_AIO_MAX=20", "-DCONFIG_AIO_PROCESS_MAX=8",
    "-DCONFIG_AIO_THREAD_COUNT=2", "-DCONFIG_MAXVIFS=16", "-DCONFIG_MFCTBLSIZ=128",
    "-DCONFIG_MSG_BSIZE_REL=4096", "-DCONFIG_MSG_BSIZE_DEV=4096",
    "-DCONFIG_MSG_BSIZE=CONFIG_MSG_BSIZE_DEV", "-DCONFIG_IPC_TABLE_ENTRIES_STEPS=64",
    "-DCONFIG_EMBEDDED", "-DCONFIG_DYNAMIC_CODE_SIGNING", "-DCONFIG_ENFORCE_LIBRARY_VALIDATION",
    "-DCONFIG_CODE_DECRYPTION", "-DCONFIG_PROTECT", "-DCONFIG_MEMORYSTATUS", "-DCONFIG_JETSAM",
    "-DCONFIG_FREEZE", "-DCHECK_CS_VALIDATION_BITMAP", "-DCONFIG_PHANTOM_CACHE",
    "-DVM_PRESSURE_EVENTS", "-DCONFIG_SECLUDED_MEMORY", "-DCONFIG_BACKGROUND_QUEUE",
    "-DCONFIG_IOSCHED", "-DCONFIG_IO_ACCOUNTING", "-DIMPORTANCE_TRACE", "-DCONFIG_TELEMETRY",
    "-DCONFIG_PROC_UUID_POLICY", "-DCONFIG_COREDUMP", "-DCONFIG_VNGUARD", "-DIOKITCPP",
    "-DIOKITSTATS", "-DIOTRACKING", "-DCONFIG_SLEEP", "-DCONFIG_MAX_THREADS=64", "-DNO_KEXTD",
    "-DNO_KERNEL_HID", "-DLIBKERNCPP", "-DCONFIG_BLOCKS", "-DCONFIG_KEC_FIPS",
    "-DCONFIG_PERSONAS", "-DCONFIG_ZCACHE", "-DCONFIG_ZLEAKS", "-DCONFIG_TASK_ZONE_INFO",
    "-DKPERF", "-DKPC", "-DPGO", "-DMACH_BSD", "-DIOKIT", "-DCONFIG_THREAD_MAX=1536",
    "-DCONFIG_TASK_MAX=512", "-DCONFIG_ZONE_MAP_MIN=120586240",
    "-DCONFIG_ZLEAK_ALLOCATION_MAP_NUM=8192", "-DCONFIG_ZLEAK_TRACE_MAP_NUM=4096",
    "-DCONFIG_VC_PROGRESS_WHITE", "-DCONFIG_SCHED_TRADITIONAL", "-DCONFIG_SCHED_MULTIQ",
    "-DCONFIG_SCHED_TIMESHARE_CORE", "-DCONFIG_SCHED_DEFERRED_AST", "-DMACH_KDP",
    "-DCONFIG_SERIAL_KDP", "-DCONFIG_KDP_INTERACTIVE_DEBUGGING", "-DCONFIG_XNUPOST",
    "-DPROC_REF_DEBUG", "-DOS_REASON_DEBUG", "-DCONFIG_ATM", "-DCONFIG_COALITIONS",
    "-DCONFIG_SYSDIAGNOSE", "-DCONFIG_CSR", "-DSERIAL_CONSOLE", "-DVIDEO_CONSOLE",
    "-DCONFIG_REQUIRES_U32_MUNGING", "-DCONFIG_MACH_BRIDGE_RECV_TIME", "-DCONFIG_QUIESCE_COUNTER",
    "-DALTERNATE_DEBUGGER", "-DCONFIG_VNODES=1024", "-DCONFIG_FREEZE_SUSPENDED_MIN=4",
    "-DCONFIG_MACH_APPROXIMATE_TIME", "-DCONFIG_KERNEL_INTEGRITY", "-DINTERRUPT_MASKED_DEBUG=1",
    "-DCONFIG_PGTRACE", "-include", "meta_features.h", "-DDRIVER_PRIVATE", "-D_KERNEL_BUILD",
    "-DKERNEL_BUILD", "-DMACH_KERNEL", "-DBSD_BUILD", "-DBSD_KERNEL_PRIVATE", "-DLP64_DEBUG=0",
    "-Wno-cast-align", "-I.", "-I" + str(ROOT / "src/ravynos/Kernel/xnu/osfmk"),
    "-I" + str(ROOT / "src/ravynos/Kernel/xnu/bsd"), "-I" + str(ROOT / "src/ravynos/Kernel/xnu/libkern"),
    "-I" + str(ROOT / "src/ravynos/Kernel/xnu/osfmk/libsa"), "-I" + str(ROOT / "src/ravynos/Kernel/xnu/pexpert"),
    "-I" + str(ROOT / "src/ravynos/Kernel/xnu/iokit"), "-I" + str(ROOT / "src/ravynos/Kernel/xnu/security"),
    "-I" + str(ROOT / "src/ravynos/Kernel/xnu/"), "-I" + str(ARM / "build/xnu/EXPORT_HDRS/"),
    "-I" + str(ARM / "build/xnu/EXPORT_HDRS/osfmk"), "-I" + str(ARM / "build/xnu/EXPORT_HDRS/bsd"),
    "-I" + str(ARM / "build/xnu/EXPORT_HDRS/libkern"), "-I" + str(ARM / "build/xnu/EXPORT_HDRS/iokit"),
    "-I" + str(ARM / "build/xnu/EXPORT_HDRS/pexpert"), "-I" + str(ARM / "build/xnu/EXPORT_HDRS/libsa"),
    "-I" + str(ARM / "build/xnu/EXPORT_HDRS/security"), "-I" + str(ARM / "build/xnu/EXPORT_HDRS/san"),
    "-I" + str(ROOT / "src/ravynos/Kernel/xnu/EXTERNAL_HEADERS"),
    "-I" + str(ROOT / "build/Developer/Platforms/ravynOS.platform/Developer/SDKs/ravynOS.sdk/usr/local/include/kernel"),
    str(patched_src),
    "-o", str(patched_obj),
]
subprocess.run(rootless_cmd, cwd=XNU / "bsd/DEVELOPMENT", check=True)
print(f"Compiled {patched_obj}")

registry_source = ROOT / "src/ravynos/Kernel/xnu/iokit/Kernel/IORegistryEntry.cpp"
registry_text = registry_source.read_text()
registry_text = registry_text.replace(
    '#include "IOKitKernelInternal.h"',
    '#include "IOKitKernelInternal.h"\n#include "apfs-registry-dispatch.h"',
    1,
)
for name, dispatch in (
    ("wrap2", "Get"),
    ("wrap4", "Get"),
    ("wrap5", "Copy"),
):
    start = registry_text.index(f"#define {name}(")
    end = registry_text.index("\n\n", start)
    body = registry_text[start:end]
    body = body.replace("type, constant)", "type, constant, slot)", 1)
    body = body.replace(f"{dispatch.lower()}Property( aKey )", f"registry{dispatch}Property(this, aKey, slot)")
    body = body.replace(f"entry->registry{dispatch}Property(this, aKey, slot)", f"registry{dispatch}Property(entry, aKey, slot)")
    registry_text = registry_text[:start] + body + registry_text[end:]
    for typ, get_slot, copy_slot in (
        ("OSSymbol", "0x2c8", "0x2f8"),
        ("OSString", "0x2d0", "0x300"),
        ("char", "0x2d8", "0x308"),
    ):
        old = f"{name}(const {typ}, const)"
        assert registry_text.count(old) == 1, old
        slot = get_slot if dispatch == "Get" else copy_slot
        registry_text = registry_text.replace(old, f"{name}(const {typ}, const, {slot})")
for typ in ("OSString", "char"):
    start = registry_text.index(f"IORegistryEntry::getProperty( const {typ} * aKey) const")
    end = registry_text.index("\n}", start)
    body = registry_text[start:end]
    assert body.count("getProperty( tmpKey )") == 1
    registry_text = (
        registry_text[:start]
        + body.replace("getProperty( tmpKey )", "registryGetProperty(this, tmpKey, 0x2c8)")
        + registry_text[end:]
    )
if options.adapt_probe:
    media_init = "IORegistryEntry::init( OSDictionary * dict )\n{"
    media_property = "IORegistryEntry::setProperty( const OSSymbol * aKey, OSObject * anObject)\n{"
    assert registry_text.count(media_init) == registry_text.count(media_property) == 1
    registry_text = registry_text.replace(
        media_init,
        media_init + """
    if (apfsMediaRegistryReceiver(this)) {
        const auto options = dict ? dict->OSCollection::setOptions(0, 0) : 0;
        IOLog("RAVYN_APFS: media registry init dict=%p options=%x old=%p\\n",
            dict, options, fPropertyTable);
    }
""",
    )
    registry_text = registry_text.replace(
        media_property,
        media_property + """
    if (apfsMediaRegistryReceiver(this) && fPropertyTable) {
        IOLog("RAVYN_APFS: media property table=%p options=%x key=%p\\n",
            fPropertyTable, fPropertyTable->OSCollection::setOptions(0, 0), aKey);
    }
""",
    )
    old = "OSCollection *snapshotProperties = getPropertyTable()->copyCollection();"
    assert registry_text.count(old) == 1
    registry_text = registry_text.replace(
        old, "OSCollection *snapshotProperties = apfsCopyPropertyDictionary(getPropertyTable());")
    for old, new, count in (
        ("getPropertyTable()->getCapacity());", "getPropertyTable()->OSDictionary::getCapacity());", 1),
        ("ret = setProperty( tmpKey, ", "ret = apfsSetRegistryProperty(this, tmpKey, ", 6),
        ("bool makeImmutable = (coll && inPlane());", "bool makeImmutable = (coll && apfsInPlane(this));", 1),
    ):
        assert registry_text.count(old) == count, old
        registry_text = registry_text.replace(old, new)
patched_registry = OUTPUT / "IORegistryEntry.cpp"
patched_registry.write_text(registry_text)
registry_obj = OUTPUT / "IORegistryEntry.cpo"
registry_flags = json.loads((ARM / "logs/iohid-embedded-commands.json").read_text())[0]
registry_flags = registry_flags[:registry_flags.index("-c")]
subprocess.run(
    registry_flags
    + ["-I", str(registry_source.parent), "-I", str(HERE), "-Wno-everything",
       "-c", str(patched_registry), "-o", str(registry_obj)],
    check=True,
)

service_source = registry_source.with_name("IOService.cpp")
service_text = service_source.read_text()
service_replacements = {
    '#include "IOKitKernelInternal.h"':
        '#include "IOKitKernelInternal.h"\n#include "apfs-registry-dispatch.h"',
    "inst->attach( this )": "apfsAttach(inst, this)",
    "client = copyClientWithCategory(category);":
        "client = apfsCopyClientWithCategory(this, category);",
    "prop1 = copyProperty(gIORematchPersonalityKey);":
        "prop1 = registryCopyProperty(this, gIORematchPersonalityKey, 0x2f8);",
    "prop2 = copyProperty(gIORematchCountKey);":
        "prop2 = registryCopyProperty(this, gIORematchCountKey, 0x2f8);",
    "inst->probe( this, &score )": "apfsProbe(inst, this, &score)",
    "inst->detach( this )": "apfsDetach(inst, this)",
    "service->attach( this )": "apfsAttach(service, this)",
    "service->start(this)": "apfsStart(service, this)",
    "service->copyProperty(gIOUserServerNameKey)":
        "registryCopyProperty(service, gIOUserServerNameKey, 0x2f8)",
    "resourcesProp = copyProperty( gIOResourceMatchKey );":
        "resourcesProp = registryCopyProperty(this, gIOResourceMatchKey, 0x2f8);",
}
for old, new in service_replacements.items():
    expected = 2 if old.startswith("resourcesProp =") else 1
    assert service_text.count(old) == expected, old
    service_text = service_text.replace(old, new)
for old in ("service->detach(this)", "service->detach( this )"):
    service_text = service_text.replace(old, "apfsDetach(service, this)")
attach_start = service_text.index("IOService::attach( IOService * provider )")
attach_end = service_text.index("IOService::getServiceRoot", attach_start)
attach_body = service_text[attach_start:attach_end]
for old, new in (
    ("attachToParent(provider, gIOServicePlane)", "apfsAttachToParent(this, provider, gIOServicePlane)"),
    ("(void) getProvider();", "(void) apfsGetProvider(this);"),
    ("provider->lockForArbitration();", "apfsLockArbitration(provider);"),
    ("provider->unlockForArbitration();", "apfsUnlockArbitration(provider);"),
):
    assert attach_body.count(old) == 1, old
    attach_body = attach_body.replace(old, new)
service_text = service_text[:attach_start] + attach_body + service_text[attach_end:]
detach_start = service_text.index("IOService::detach( IOService * provider )")
detach_end = service_text.index("IOService::registerService(", detach_start)
detach_body = service_text[detach_start:detach_end]
for old, new in (
    ("\n\tlockForArbitration();", "\n\tapfsLockArbitration(this);"),
    ("\n\tunlockForArbitration();", "\n\tapfsUnlockArbitration(this);"),
    ("getProvider()", "apfsGetProvider(this)"),
    ("provider->lockForArbitration( true )", "apfsLockArbitration(provider)"),
    ("provider->unlockForArbitration();", "apfsUnlockArbitration(provider);"),
    ("newProvider->lockForArbitration();", "apfsLockArbitration(newProvider);"),
    ("newProvider->unlockForArbitration();", "apfsUnlockArbitration(newProvider);"),
    ("detachFromParent( provider, gIOServicePlane );", "apfsDetachFromParent(this, provider, gIOServicePlane);"),
):
    assert old in detach_body, old
    detach_body = detach_body.replace(old, new)
service_text = service_text[:detach_start] + detach_body + service_text[detach_end:]
for start_marker, end_marker in (
    ("IOService::startMatching( IOOptionBits options )", "IOService::startDeferredMatches("),
    ("IOService::doServiceMatch( IOOptionBits options )", "IOService::_adjustBusy("),
    ("IOService::adjustBusy( SInt32 delta )", "IOService::waitQuiet( uint64_t timeout )"),
    ("IOService::copyNotifiers(const OSSymbol * type,", "IOService::getState("),
    ("IOService::probeCandidates( OSOrderedSet * matches )", "\n}\n"),
    ("IOService::registerInterestForNotifier(", "static void\ncleanInterestList("),
    ("IOService::setTerminateDefer(IOService * provider, bool defer)", "IOService::waitToBecomeTerminateThread("),
    ("IOService::terminatePhase1( IOOptionBits options )", "IOService::setTerminateDefer(IOService * provider, bool defer)"),
    ("IOService::scheduleTerminatePhase2( IOOptionBits options )", "IOService::terminateThread("),
    ("IOService::didTerminate( IOService * provider, IOOptionBits options, bool * defer )", "IOService::actionWillStop("),
    ("IOService::actionWillStop( IOService * victim, IOOptionBits options,", "IOService::terminateWorker("),
    ("IOService::requestTerminate( IOService * provider, IOOptionBits options )", "IOService::terminatePhase1( IOOptionBits options )"),
    ("IOService::terminateWorker( IOOptionBits options )", "IOService::finalize( IOOptionBits options )"),
    ("IOService::finalize( IOOptionBits options )", "\n#undef tailQ"),
):
    matching_start = service_text.index(start_marker)
    matching_end = service_text.index(end_marker, matching_start)
    matching_body = service_text[matching_start:matching_end]
    if start_marker.startswith("IOService::registerInterestForNotifier"):
        matching_body = matching_body.replace(
            "copyProperty( typeOfInterest )", "registryCopyProperty(this, typeOfInterest, 0x2f8)")
        matching_body = matching_body.replace(
            "setProperty( typeOfInterest, notifyList)", "apfsSetRegistryProperty(this, typeOfInterest, notifyList)")
    if start_marker.startswith("IOService::doServiceMatch"):
        assert matching_body.count("kIOReturnSuccess == getResources()") == 1
        matching_body = matching_body.replace(
            "kIOReturnSuccess == getResources()", "kIOReturnSuccess == apfsGetResources(this)")
    for old, new in (
        ("provider->lockForArbitration();", "apfsLockArbitration(provider);"),
        ("provider->unlockForArbitration();", "apfsUnlockArbitration(provider);"),
        ("victim->lockForArbitration( true )", "apfsLockArbitration(victim, true)"),
        ("victim->lockForArbitration(true)", "apfsLockArbitration(victim, true)"),
        ("client->lockForArbitration(true)", "apfsLockArbitration(client, true)"),
        ("client->unlockForArbitration();", "apfsUnlockArbitration(client);"),
        ("victim->lockForArbitration();", "apfsLockArbitration(victim);"),
        ("victim->unlockForArbitration();", "apfsUnlockArbitration(victim);"),
        ("provider->lockForArbitration( true )", "apfsLockArbitration(provider, true)"),
        ("lockForArbitration( true )", "apfsLockArbitration(this, true)"),
        ("lockForArbitration();", "apfsLockArbitration(this);"),
        ("unlockForArbitration();", "apfsUnlockArbitration(this);"),
        ("client->requestTerminate( victim, options )", "apfsRequestTerminate(client, victim, options)"),
        ("client->willTerminate( victim, options )", "apfsWillTerminate(client, victim, options)"),
        ("victim->willTerminate( provider, options )", "apfsWillTerminate(victim, provider, options)"),
        ("client->didTerminate( victim, options, &defer )", "apfsDidTerminate(client, victim, options, &defer)"),
        ("victim->didTerminate( provider, options, &defer )", "apfsDidTerminate(victim, provider, options, &defer)"),
        ("victim->finalize( options );", "apfsFinalize(victim, options);"),
        ("client->stop( provider );", "apfsStop(client, provider);"),
        ("provider->isChild( client, gIOServicePlane )", "apfsIsChild(provider, client, gIOServicePlane)"),
        ("victim->getClient()", "apfsGetClient(victim)"),
        ("victim->getProviderIterator()", "apfsGetProviderIterator(victim)"),
        ("getProviderIterator()", "apfsGetProviderIterator(this)"),
        ("provider->isOpen( client )", "apfsIsOpen(provider, client)"),
        ("provider->close( client )", "apfsClose(provider, client)"),
        ("provider->isOpen( this )", "apfsIsOpen(provider, this)"),
        ("provider->close( this )", "apfsClose(provider, this)"),
        ("client->detach( provider );", "apfsDetach(client, provider);"),
        ("stop( provider );", "apfsStop(this, provider);"),
        ("detach( provider );", "apfsDetach(this, provider);"),
        ("isParent( provider, gIOServicePlane, true)", "apfsIsParent(this, provider, gIOServicePlane, true)"),
        ("provider->terminateClient(", "apfsTerminateClient(provider, "),
        ("getProvider()", "apfsGetProvider(this)"),
    ):
        matching_body = re.sub(r"(?<![a-zA-Z0-9_])" + re.escape(old), new, matching_body)
    service_text = service_text[:matching_start] + matching_body + service_text[matching_end:]
busy_start = service_text.index("IOService::_adjustBusy( SInt32 delta )")
busy_end = service_text.index("IOService::adjustBusy(", busy_start)
busy_body = service_text[busy_start:busy_end]
for old, new in (
    ("next->lockForArbitration();", "apfsLockArbitration(next);"),
    ("next->unlockForArbitration();", "apfsUnlockArbitration(next);"),
    ("next->getProvider()", "apfsGetProvider(next)"),
):
    assert busy_body.count(old) == 1, old
    busy_body = busy_body.replace(old, new)
service_text = service_text[:busy_start] + busy_body + service_text[busy_end:]
client_start = service_text.index("IOService::copyClientWithCategory( const OSSymbol * category )")
client_end = service_text.index("IOService::getClientWithCategory(", client_start)
client_body = service_text[client_start:client_end]
for old, new in (
    ("iter = getClientIterator();", "iter = apfsGetClientIterator(this);"),
    ("service->getProperty( gIOMatchCategoryKey )",
     "registryGetProperty(service, gIOMatchCategoryKey, 0x2c8)"),
):
    assert client_body.count(old) == 1, old
    client_body = client_body.replace(old, new)
service_text = service_text[:client_start] + client_body + service_text[client_end:]
for old, new in (
    ("return getChildIterator( gIOServicePlane);",
     "return apfsGetChildIterator(this, gIOServicePlane);"),
    ("match = where->matchPropertyTable( table, &score );",
     "match = apfsMatchPropertyTable(where, table, &score);"),
    ("where = where->getProvider();", "where = apfsGetProvider(where);"),
):
    assert old in service_text, old
    service_text = service_text.replace(old, new)

if options.adapt_probe:
    for old, new, count in (
        ("0 != (kIOServiceInactiveState & getState())",
         "0 != (kIOServiceInactiveState & apfsGetState(this))", 1),
        ("dict = dictionaryWithProperties();", "dict = apfsDictionaryWithProperties(this);", 2),
        ("prop = target->copyProperty(typeOfInterest);",
         "prop = registryCopyProperty(target, typeOfInterest, 0x2f8);", 1),
        ("applyToClients((IOServiceApplierFunction) applier, context );",
         "apfsApplyToClients(this, (IOServiceApplierFunction) applier, context);", 1),
        ("applyToChildren((IORegistryEntryApplierFunction) applier,",
         "apfsApplyToChildren(this, (IORegistryEntryApplierFunction) applier,", 1),
        ("context->service->messageClient( context->type, object, (void *)(uintptr_t) context->options );",
         "apfsMessageClient(context->service, context->type, object, (void *)(uintptr_t) context->options);", 1),
        ("ret = service->message( type, this, argument );",
         "ret = apfsMessage(service, type, this, argument);", 1),
        ("ret = context->service->messageClient( context->type,\n\t    object, context->argument, context->argSize );",
         "ret = apfsMessageClient(context->service, context->type, object, context->argument, context->argSize);", 1),
        ("applyToInterested( gIOGeneralInterest,\n\t    &messageClientsApplier, &context );",
         "apfsApplyToInterested(this, gIOGeneralInterest, &messageClientsApplier, &context);", 1),
        ("ok = (kIOReturnSuccess == messageClient( kIOMessageServiceIsRequestingClose,",
         "ok = (kIOReturnSuccess == apfsMessageClient(this, kIOMessageServiceIsRequestingClose,", 1),
        ("applyToParents((IORegistryEntryApplierFunction) applier,",
         "apfsApplyToParents(this, (IORegistryEntryApplierFunction) applier,", 1),
        ("victim->messageClients( kIOMessageServiceIsTerminated, (void *)(uintptr_t) options );",
         "apfsMessageClients(victim, kIOMessageServiceIsTerminated, (void *)(uintptr_t) options);", 1),
        ("iter = victim->getClientIterator();",
         "iter = apfsGetClientIterator(victim);", 3),
        ("(iter = victim->getClientIterator())",
         "(iter = apfsGetClientIterator(victim))", 1),
        ("iter = getClientIterator();",
         "iter = apfsGetClientIterator(this);", 1),
        ("if (NULL == service->getProperty( gIOMatchCategoryKey ))",
         "if (NULL == registryGetProperty(service, gIOMatchCategoryKey, 0x2c8))", 1),
        ("prop = copyProperty(key);",
         "prop = registryCopyProperty(this, key, 0x2f8);", 3),
        ("obj = rematchProvider->copyProperty(gIORematchCountKey);",
         "obj = registryCopyProperty(rematchProvider, gIORematchCountKey, 0x2f8);", 1),
        ("rematchProps = copyProperty(gIOMatchedPersonalityKey);",
         "rematchProps = registryCopyProperty(this, gIOMatchedPersonalityKey, 0x2f8);", 1),
        ("parent = getProvider();",
         "parent = apfsGetProvider(this);", 1),
        ("OSObject * prop = where->copyProperty(gIOServiceLegacyMatchingRegistryIDKey);",
         "OSObject * prop = registryCopyProperty(where, gIOServiceLegacyMatchingRegistryIDKey, 0x2f8);", 1),
        ("prop = copyProperty(gIOUserClientClassKey);",
         "prop = registryCopyProperty(this, gIOUserClientClassKey, 0x2f8);", 1),
        ("if (!client->attach(this)) {\n\t\tclient->release();",
         "if (!apfsAttach(client, this)) {\n\t\tclient->release();", 1),
        ("if (!client->start(this)) {\n\t\tclient->detach(this);",
         "if (!apfsStart(client, this)) {\n\t\tapfsDetach(client, this);", 1),
        ("if ((wl = service->getWorkLoop())) {",
         "if ((wl = apfsGetWorkLoop(service))) {", 1),
        ("IOService *provider = getProvider();",
         "IOService *provider = apfsGetProvider(this);", 1),
        ("return provider->getWorkLoop();",
         "return apfsGetWorkLoop(provider);", 1),
        ("prop = copyProperty(gIOGeneralInterest);",
         "prop = registryCopyProperty(this, gIOGeneralInterest, 0x2f8);", 1),
        ("prop = copyProperty(gIOBusyInterest);",
         "prop = registryCopyProperty(this, gIOBusyInterest, 0x2f8);", 1),
        ("prop = copyProperty(gIOAppPowerStateInterest);",
         "prop = registryCopyProperty(this, gIOAppPowerStateInterest, 0x2f8);", 1),
        ("prop = copyProperty(gIOPriorityPowerStateInterest);",
         "prop = registryCopyProperty(this, gIOPriorityPowerStateInterest, 0x2f8);", 1),
        ("prop = copyProperty(gIOConsoleSecurityInterest);",
         "prop = registryCopyProperty(this, gIOConsoleSecurityInterest, 0x2f8);", 1),
        ("IOService::copyMatchingService( OSDictionary * matching )\n{\n\tIOService * service;\n\n\t// is a lock even needed?\n\tLOCKWRITENOTIFY();",
         "IOService::copyMatchingService( OSDictionary * matching )\n{\n\tIOService * service;\n\tOSString * bsdNameObj = matching ? OSDynamicCast(OSString, matching->getObject(\"IOBSDName\")) : NULL;\n\tIOLog(\"RAVYN_APFS: copyMatchingService enter caller=%p bsd=%s\\n\", __builtin_return_address(0), bsdNameObj ? bsdNameObj->getCStringNoCopy() : \"<none>\");\n\tLOCKWRITENOTIFY();\n\tIOLog(\"RAVYN_APFS: copyMatchingService locked\\n\");", 1),
        ("UNLOCKNOTIFY();\n\n\treturn service;\n}",
         "UNLOCKNOTIFY();\n\tIOLog(\"RAVYN_APFS: copyMatchingService exit service=%p\\n\", service);\n\treturn service;\n}", 1),
    ):
        assert service_text.count(old) == count, old
        service_text = service_text.replace(old, new)

    old = "\n\t\t\t// create a copy now in case its modified during matching"
    assert service_text.count(old) == 1
    service_text = service_text.replace(old, """
            // AppleAPFSMedia is already the synthesized container device.
            // Its Whole property describes the logical disk, which has no
            // partition map. Leave APFS container and BSD client matching intact.
            if (apfsMediaRegistryReceiver(this)) {
                auto driverClass = OSDynamicCast(OSString, match->getObject(gIOClassKey));
                if (driverClass && (driverClass->isEqualTo("IOGUIDPartitionScheme")
                    || driverClass->isEqualTo("IOApplePartitionScheme")
                    || driverClass->isEqualTo("IOFDiskPartitionScheme")
                    || driverClass->isEqualTo("AppleAPFSContainerScheme"))) {
                    break;
                }
            }
""" + old)
    old = "match = dict->isEqualTo( nextDict, nextDict);"
    assert service_text.count(old) == 1
    service_text = service_text.replace(old, old + """
                    if (apfsMediaRegistryReceiver(this)) {
                        auto hint = OSDynamicCast(OSString, dict->getObject("Content Hint"));
                        auto driverClass = OSDynamicCast(OSString, table->getObject(gIOClassKey));
                        if (hint && driverClass) {
                            IOLog("RAVYN_APFS: %s content hint %s match=%d\\n",
                                driverClass->getCStringNoCopy(), hint->getCStringNoCopy(), match);
                        }
                    }
""")
    open_start = service_text.index("IOService::open(   IOService *")
    open_end = service_text.index("IOService::handleOpen(", open_start)
    open_body = service_text[open_start:open_end]
    for old, new in (
        ("applyToInterested( gIOGeneralInterest,", "apfsApplyToInterested(this, gIOGeneralInterest,"),
        ("lockForArbitration(false)", "apfsLockArbitration(this, false)"),
        ("\n\tlockForArbitration();", "\n\tapfsLockArbitration(this);"),
        ("self->lockForArbitration();", "apfsLockArbitration(self);"),
        ("\n\tunlockForArbitration();", "\n\tapfsUnlockArbitration(this);"),
        ("self->unlockForArbitration();", "apfsUnlockArbitration(self);"),
        ("ok = handleOpen( forClient, options, arg );",
         "auto method = apfsIOKitMethod<bool (*)(IOService *, IOService *, IOOptionBits, void *)>(this, 0x618);\n"
         "\t\tok = method ? method(this, forClient, options, arg) : handleOpen(forClient, options, arg);"),
        ("wasClosed = handleIsOpen( forClient );",
         "auto isOpen = apfsIOKitMethod<bool (*)(const IOService *, const IOService *)>(this, 0x628);\n"
         "\twasClosed = isOpen ? isOpen(this, forClient) : handleIsOpen(forClient);"),
        ("handleClose( forClient, options );",
         "auto method = apfsIOKitMethod<void (*)(IOService *, IOService *, IOOptionBits)>(this, 0x620);\n"
         "\t\tif (method) {\n\t\t\tmethod(this, forClient, options);\n\t\t} else {\n"
         "\t\t\thandleClose(forClient, options);\n\t\t}"),
        ("ok = handleIsOpen( forClient );",
         "auto method = apfsIOKitMethod<bool (*)(const IOService *, const IOService *)>(this, 0x628);\n"
         "\tok = method ? method(this, forClient) : handleIsOpen(forClient);"),
    ):
        assert old in open_body, old
        open_body = open_body.replace(old, new)
    service_text = service_text[:open_start] + open_body + service_text[open_end:]

patched_service = OUTPUT / "IOService.cpp"
patched_service.write_text(service_text)
service_obj = OUTPUT / "IOService.cpo"
service_flags = registry_flags.copy()
object_header = next(i for i, arg in enumerate(service_flags) if arg.endswith("/os/object.h"))
assert service_flags[object_header - 1] == "-include"
del service_flags[object_header - 1:object_header + 1]
service_config = XNU / "iokit/DEVELOPMENT"
config_defines = next(
    line.split("=", 1)[1]
    for line in (service_config / "Makefile").read_text().splitlines()
    if line.startswith("export CONFIG_DEFINES =")
)
subprocess.run(
    service_flags + shlex.split(config_defines)
    + ["-DIOKIT_KERNEL_PRIVATE", "-DDRIVERKIT_PRIVATE=1", "-DIOMATCHDEBUG=1",
       "-DIOALLOCDEBUG=1", "-DIOASSERT=1", "-DDRIVER_PRIVATE", "-DDEVELOPMENT",
       "-I", str(service_config), "-include", str(service_config / "meta_features.h"),
       "-I", str(service_source.parent), "-I", str(HERE), "-Wno-everything",
       "-I", str(ROOT / "src/ravynos/Kernel/xnu/EXTERNAL_HEADERS"),
       "-c", str(patched_service), "-o", str(service_obj)],
    check=True,
)

if options.adapt_probe:
    dictionary_source = ROOT / "src/ravynos/Kernel/xnu/libkern/c++/OSDictionary.cpp"
    dictionary_text = dictionary_source.read_text()
    old = """if (count >= capacity && count >= ensureCapacity(count + 1)) {
        return false;
    }"""
    old = old.replace("        ", "\t\t").replace("    }", "\t}")
    assert dictionary_text.count(old) == 1
    dictionary_text = dictionary_text.replace(old, """if (count >= capacity) {
        extern const uintptr_t apfsDictionaryVTable[] __asm("_rvn_apfs_base___ZTV12OSDictionary");
        const auto table = *reinterpret_cast<const uintptr_t *>(this);
        const auto nextCapacity =
            table == reinterpret_cast<uintptr_t>(apfsDictionaryVTable + 2)
            ? OSDictionary::ensureCapacity(count + 1)
            : ensureCapacity(count + 1);
        if (count >= nextCapacity) {
            return false;
        }
    }""")
    patched_dictionary = OUTPUT / "OSDictionary.cpp"
    patched_dictionary.write_text(dictionary_text)
    dictionary_obj = OUTPUT / "OSDictionary.cpo"
    subprocess.run(
        service_flags + shlex.split(config_defines)
        + ["-I", str(XNU / "libkern/DEVELOPMENT"), "-I", str(dictionary_source.parent),
           "-I", str(ROOT / "src/ravynos/Kernel/xnu/EXTERNAL_HEADERS"), "-Wno-everything",
           "-c", str(patched_dictionary), "-o", str(dictionary_obj)],
        check=True,
    )

if options.adapt_probe:
    user_client_source = service_source.with_name("IOUserClient.cpp")
    user_client_text = user_client_source.read_text()
    include = "#include <IOKit/IOService.h>"
    assert include in user_client_text
    user_client_text = user_client_text.replace(
        include, include + '\n#include "apfs-registry-dispatch.h"', 1)
    for old, new, count in (
        ("notify = service->registerInterest( sym,", "notify = apfsRegisterInterest(service, sym,", 1),
        ("service->getState()", "apfsGetState(service)", 1),
        ("service->getBusyState()", "apfsGetBusyState(service)", 2),
        ("entry->serializeProperties(s)", "apfsSerializeProperties(entry, s)", 1),
    ):
        assert user_client_text.count(old) == count, old
        user_client_text = user_client_text.replace(old, new)
    patched_user_client = OUTPUT / "IOUserClient.cpp"
    patched_user_client.write_text(user_client_text)
    user_client_obj = OUTPUT / "IOUserClient.cpo"
    subprocess.run(
        service_flags + shlex.split(config_defines)
        + ["-DIOKIT_KERNEL_PRIVATE", "-DDRIVERKIT_PRIVATE=1", "-DDRIVER_PRIVATE",
           "-I", str(service_config), "-include", str(service_config / "meta_features.h"),
           "-I", str(user_client_source.parent), "-I", str(HERE), "-Wno-everything",
           "-I", str(ROOT / "src/ravynos/Kernel/xnu/EXTERNAL_HEADERS"),
           "-c", str(patched_user_client), "-o", str(user_client_obj)],
        check=True,
    )
    storage_archive = ARM / "build/runtime/storage/libiostorage_kernel.a"
    bsd_source = ROOT / "src/ravynos/Kernel/Extensions/IOStorageFamily/IOMediaBSDClient.cpp"
    bsd_text = bsd_source.read_text()
    bsd_text = bsd_text.replace(
        "#include <IOKit/storage/IOMediaBSDClient.h>",
        '#include <IOKit/storage/IOMediaBSDClient.h>\n#include "apfs-bsd-media-dispatch.h"',
        1,
    )
    for old, new in (
        ("service = service->getProvider()", "service = apfsGetProvider(service)"),
        ("((IOMedia *)service)->isWhole()", "apfsMediaIsWhole(static_cast<IOMedia *>(service))"),
        ("service->getLocation()", "apfsRegistryLocation(service)"),
        ("media->getName()", "apfsRegistryName(media)"),
        ("media->getBusyState()", "apfsGetBusyState(media)"),
        ("media->isInactive()", "(apfsGetState(media) & kIOServiceInactiveState)"),
        ("    access  = kIOStorageAccessReader;",
         "    IOLog(\"RAVYN_APFS: dkopen dev=0x%x flags=0x%x\\n\", dev, flags);\n    access  = kIOStorageAccessReader;"),
        ("    return error;\n}",
         "    IOLog(\"RAVYN_APFS: dkopen dev=0x%x error=%d\\n\", dev, error);\n    return error;\n}"),
        ("""static int _IOMedia_is_APFS(IOMedia *media)
{
	IORegistryIterator * iter;
	IORegistryEntry *    entry;
	bool                 apfs = false;

	if ((iter = IORegistryIterator::iterateOver(media, gIOServicePlane, 0))) {
		while ((entry = iter->getNextObject())) {
			if (entry->metaCast("AppleAPFSContainer") != NULL) {
				apfs = true;
				break;
			}
		}
		iter->release();
	}
	return apfs;
}""", """static int _IOMedia_is_APFS(IOMedia *media)
{
	IORegistryIterator * iter;
	IORegistryEntry *    entry;
	bool                 apfs = false;
	const char *         hint = media ? apfsMediaGetContentHint(media) : NULL;

	if (hint && strcmp(hint, "EF57347C-0000-11AA-AA11-00306543ECAC") == 0) {
		return true;
	}
	if (media && (media->metaCast("AppleAPFSMedia") != NULL ||
	              media->metaCast("AppleAPFSVolume") != NULL)) {
		return true;
	}
	if ((iter = IORegistryIterator::iterateOver(media, gIOServicePlane, kIORegistryIterateRecursively))) {
		while ((entry = iter->getNextObject())) {
			if (entry->metaCast("AppleAPFSContainer") != NULL ||
			    entry->metaCast("AppleAPFSContainerScheme") != NULL ||
			    entry->metaCast("AppleAPFSMedia") != NULL ||
			    entry->metaCast("AppleAPFSVolume") != NULL) {
				apfs = true;
				break;
			}
		}
		iter->release();
	}
	return apfs;
}"""),
        ("anchor = whole->getProvider();", "anchor = apfsGetProvider(whole);"),
        ("notifier = anchor->registerInterest(", "notifier = apfsRegisterInterest(anchor,"),
        ("media->setProperty(kIOBSDNameKey,", "apfsSetBSDProperty(media, kIOBSDNameKey,"),
        ("media->setProperty(kIOBSDUnitKey,", "apfsSetBSDProperty(media, kIOBSDUnitKey,"),
        ("media->setProperty(kIOBSDMajorKey,", "apfsSetBSDProperty(media, kIOBSDMajorKey,"),
        ("media->setProperty(kIOBSDMinorKey,", "apfsSetBSDProperty(media, kIOBSDMinorKey,"),
        ("service->getProperty( kIOBSDUnitKey )", "apfsMediaProperty(service, kIOBSDUnitKey)"),
    ):
        assert old in bsd_text, old
        bsd_text = bsd_text.replace(old, new)
    for method, adapter in (
        ("getPreferredBlockSize", "apfsMediaBlockSize"),
        ("getSize", "apfsMediaSize"),
        ("isFormatted", "apfsMediaIsFormatted"),
        ("isWritable", "apfsMediaIsWritable"),
        ("getProperty", "apfsMediaProperty"),
        ("open", "apfsMediaOpen"),
        ("close", "apfsMediaClose"),
        ("read", "apfsMediaRead"),
        ("write", "apfsMediaWrite"),
        ("synchronize", "apfsMediaSynchronize"),
        ("errnoFromReturn", "apfsMediaErrno"),
    ):
        receiver = r"(?P<media>(?:_table\[minorID\]\.|minor->)?media)"
        bsd_text = re.sub(
            receiver + r"->" + method + r"\(\s*(?P<end>\))?",
            lambda match: adapter + "(" + match["media"] + (")" if match["end"] else ", "),
            bsd_text,
        )
    patched_bsd = OUTPUT / "IOMediaBSDClient.cpp"
    patched_bsd.write_text(bsd_text)
    bsd_obj = OUTPUT / "IOMediaBSDClient.o"
    storage_commands = json.loads((ARM / "logs/iostorage-embedded-commands.json").read_text())
    bsd_flags = next(cmd[:cmd.index("-c")] for cmd in storage_commands
                     if Path(cmd[cmd.index("-c") + 1]).name == bsd_source.name)
    subprocess.run(
        bsd_flags + ["-I", str(HERE), "-c", str(patched_bsd), "-o", str(bsd_obj)],
        check=True,
    )
    storage_dir = bsd_source.parent
    storage_objects = [bsd_obj]
    for filename, substitutions in (
        ("IOMedia.cpp", (
            ("copyClientWithCategory( ( OSSymbol * ) object )",
             "apfsCopyClientWithCategory(this, (OSSymbol *)object)", 3),
            ("copyClientWithCategory((OSSymbol *) object)",
             "apfsCopyClientWithCategory(this, (OSSymbol *)object)", 1),
            ("OSDynamicCast( IOStorage, getProvider( ) )",
             "OSDynamicCast(IOStorage, apfsGetProvider(this))", 2),
            ("provider->open( this,", "apfsMediaOpen(provider, this,", 2),
            ("provider->close( this,", "apfsMediaClose(provider, this,", 1),
            ("setProperty( kIOMediaOpenKey, ", "apfsMediaSetOpen(this, ", 2),
            ("getProvider()->read(this,", "apfsMediaRead(static_cast<IOStorage *>(apfsGetProvider(this)), this,", 1),
            ("getProvider()->write(this,", "apfsMediaWrite(static_cast<IOStorage *>(apfsGetProvider(this)), this,", 1),
            ("return getProvider()->synchronize(this,", "return apfsMediaSynchronize(static_cast<IOStorage *>(apfsGetProvider(this)), this,", 1),
            ("client->getProperty(gIOMatchCategoryKey)", "registryGetProperty(client, gIOMatchCategoryKey, 0x2c8)", 2),
            ("client->getProperty(kIOMediaContentMaskKey)", "registryGetProperty(client, kIOMediaContentMaskKey, 0x2d8)", 1),
            ("driver->getProperty(kIOMediaContentMaskKey)", "registryGetProperty(driver, kIOMediaContentMaskKey, 0x2d8)", 1),
            ("        lockForArbitration();", "        apfsLockArbitration(this);", 1),
            ("        unlockForArbitration();", "        apfsUnlockArbitration(this);", 1),
            ("driver->terminate( )", "apfsTerminate(driver)", 2),
            ("registerService( kIOServiceAsynchronous );", "apfsRegisterService(this, kIOServiceAsynchronous);", 4),
            ("driver->requestProbe( 0 );", "apfsRequestProbe(driver, 0);", 2),
            ("driver->requestProbe(0);", "apfsRequestProbe(driver, 0);", 1),
            ("messageClients(kIOMessageMediaParametersHaveChanged);", "apfsMessageClients(this, kIOMessageMediaParametersHaveChanged);", 1),
            ("getProperty(kIOMediaContentKey)", "apfsMediaProperty(this, kIOMediaContentKey)", 1),
            ("getProperty(kIOMediaContentHintKey)", "apfsMediaProperty(this, kIOMediaContentHintKey)", 1),
            ("setProperty(kIOMediaContentKey, getContentHint());", "setProperty(kIOMediaContentKey, apfsMediaGetContentHint(this));", 1),
        )),
        ("IOStorage.cpp", (
            ("read(client, byteStart, buffer, attributes, &completion);",
             "apfsMediaRead(this, client, byteStart, buffer, attributes, &completion);", 1),
            ("write(client, byteStart, buffer, attributes, &completion);",
             "apfsMediaWrite(this, client, byteStart, buffer, attributes, &completion);", 1),
        )),
        ("IOPartitionScheme.cpp", (
            ("OSDynamicCast( IOStorage, getProvider( ) )",
             "OSDynamicCast(IOStorage, apfsGetProvider(this))", 2),
            ("provider->open( this,", "apfsMediaOpen(provider, this,", 2),
            ("provider->close( this,", "apfsMediaClose(provider, this,", 1),
            ("getProvider( )->read( this,", "apfsMediaRead(static_cast<IOStorage *>(apfsGetProvider(this)), this,", 1),
            ("getProvider( )->write( this,", "apfsMediaWrite(static_cast<IOStorage *>(apfsGetProvider(this)), this,", 1),
            ("return getProvider( )->synchronize( this,", "return apfsMediaSynchronize(static_cast<IOStorage *>(apfsGetProvider(this)), this,", 1),
        )),
    ):
        source = storage_dir / filename
        source_text = source.read_text()
        # Both sources already include the complete IOStorage and IOMedia types here.
        include = "#include <IOKit/storage/IOMedia.h>"
        if include in source_text:
            extra = ""
        elif "#include <IOKit/storage/IOStorage.h>" in source_text:
            include = "#include <IOKit/storage/IOStorage.h>"
            extra = '\n#include <IOKit/storage/IOMedia.h>'
        else:
            include = "#include <IOKit/storage/IOPartitionScheme.h>"
            extra = ""
        assert source_text.count(include) == 1, (filename, include)
        source_text = source_text.replace(
            include, include + extra + '\n#include "apfs-bsd-media-dispatch.h"', 1)
        for old, new, count in substitutions:
            assert source_text.count(old) == count, (filename, old, source_text.count(old))
            source_text = source_text.replace(old, new)
        patched_source = OUTPUT / filename
        patched_source.write_text(source_text)
        obj = patched_source.with_suffix(".o")
        flags = next(cmd[:cmd.index("-c")] for cmd in storage_commands
                     if Path(cmd[cmd.index("-c") + 1]).name == filename)
        subprocess.run(flags + ["-I", str(HERE), "-c", str(patched_source), "-o", str(obj)], check=True)
        storage_objects.append(obj)

    bsd_archive = OUTPUT / storage_archive.name
    shutil.copyfile(storage_archive, bsd_archive)
    subprocess.run(["llvm-ar", "r", str(bsd_archive), *map(str, storage_objects)], check=True)

print("Step 3: Link kernel candidate with APFS...")
command = shlex.split(json.loads((NATIVE / (STEM + ".json")).read_text())["command"])
# Replace libiosurface
command[command.index(f"-Wl,-force_load,{SOURCE}")] = f"-Wl,-force_load,{ARCHIVE}"
if options.adapt_probe:
    command[command.index(f"-Wl,-force_load,{storage_archive}")] = f"-Wl,-force_load,{bsd_archive}"

# Insert libapfs_kernel.a
command.insert(-2, f"-Wl,-force_load,{APFS_LIB}")
# Replace builtin-info.xml
old_info_idx = command.index(f"-Wl,-sectcreate,__DATA_CONST,__builtin_info,{ARM}/build/runtime/storage/builtin-info.xml")
command[old_info_idx] = f"-Wl,-sectcreate,__DATA_CONST,__builtin_info,{out_xml}"
# Set output path
command[-1] = str(CANDIDATE)

filelist_pos = command.index("-filelist") + 1
original_list = Path(command[filelist_pos]).read_text()
mt_src = (ROOT / "src/ravynos/Kernel/xnu/osfmk/arm64/machine_task.c").read_text()
mt_old = """void
ravyn_kernel_pauth_enter(void)
{
    if (__atomic_load_n(&ravyn_kernel_pauth_ready, __ATOMIC_ACQUIRE)) {
        ravyn_pauth_install(ravyn_kernel_pauth_keys, TRUE);
    }
}"""
mt_new = """void
ravyn_kernel_pauth_enter(void)
{
    if (__atomic_load_n(&ravyn_kernel_pauth_ready, __ATOMIC_ACQUIRE)) {
        ravyn_pauth_install(ravyn_kernel_pauth_keys, TRUE);
    } else if (ravyn_arm64e_reference_enabled()) {
        uint64_t control;
        __asm__ volatile("mrs %0, SCTLR_EL1" : "=r"(control));
        if (control & RAVYN_PAUTH_CONTROL_BITS) {
            control &= ~RAVYN_PAUTH_CONTROL_BITS;
            __asm__ volatile("msr SCTLR_EL1, %0; isb" :: "r"(control) : "memory");
        }
    }
}"""
assert mt_src.count(mt_old) == 1
mt_patched = OUTPUT / "machine_task.c"
mt_patched.write_text(mt_src.replace(mt_old, mt_new))
mt_obj = OUTPUT / "machine_task.o"
mt_cmd = shlex.split((UTIL / "machine-task-compile.txt").read_text())
mt_cmd[mt_cmd.index("-MF") + 1] = str(OUTPUT / "machine_task.d")
mt_cmd[mt_cmd.index("-o") + 1] = str(mt_obj)
mt_cmd[mt_cmd.index(str(ROOT / "src/ravynos/Kernel/xnu/osfmk/arm64/machine_task.c"))] = str(mt_patched)
subprocess.run(mt_cmd, cwd=XNU / "osfmk/DEVELOPMENT", check=True)

original_list = original_list.replace(str(XNU / "osfmk/DEVELOPMENT/machine_task.o"), str(mt_obj))
original_list = original_list.replace(str(XNU / "bsd/DEVELOPMENT/kern_exec.o"), str(UTIL / "kern_exec.o"))
# Replace kern_ravyn_rootless.o with patched_obj
old_rootless = XNU / "bsd/DEVELOPMENT/kern_ravyn_rootless.o"
original_list = original_list.replace(str(old_rootless), str(patched_obj))

old_registry = XNU / "iokit/DEVELOPMENT/IORegistryEntry.cpo"
assert original_list.count(str(old_registry)) == 1
original_list = original_list.replace(str(old_registry), str(registry_obj))
old_service = XNU / "iokit/DEVELOPMENT/IOService.cpo"
assert original_list.count(str(old_service)) == 1
original_list = original_list.replace(str(old_service), str(service_obj))
if options.adapt_probe:
    old_user_client = XNU / "iokit/DEVELOPMENT/IOUserClient.cpo"
    assert original_list.count(str(old_user_client)) == 1
    original_list = original_list.replace(str(old_user_client), str(user_client_obj))
    old_dictionary = XNU / "libkern/DEVELOPMENT/OSDictionary.cpo"
    assert original_list.count(str(old_dictionary)) == 1
    original_list = original_list.replace(str(old_dictionary), str(dictionary_obj))


link_filelist = OUTPUT / "link-apfs.filelist"
link_filelist.write_text(original_list)
command[filelist_pos] = str(link_filelist)

env = os.environ.copy()
env["LD_LIBRARY_PATH"] = f"{ROOT}/build/host/lib:{TC}/lib"
logpath = OUTPUT / "kernel-link.log"
with logpath.open("w") as log:
    subprocess.run(command, cwd=XNU, env=env, stdout=log, stderr=subprocess.STDOUT, check=True)

cand_digest = hashlib.sha256(CANDIDATE.read_bytes()).hexdigest()
print(f"Linked {CANDIDATE} ({CANDIDATE.stat().st_size} bytes, SHA-256: {cand_digest})")

print(f"Step 4: Package into profile {OUT_PROFILE_NAME}...")
base_profile = IMAGES / "arm-recovery-persistent-disk-01"
old_manifest = json.loads((base_profile / "inputs.json").read_text())
uuid_val = old_manifest["platform_uuid"]

prep_script = ARM / "tools/prepare-pi3-kernel.py"
extra_args = (
    "ravyn_rootless_compat=1 ravyn_taskgated_bootstrap=1 ravyn_recovery_hfs=1 bs_data_size=512 "
    "ravyn_recovery_windowserver_trust=1 ravyn_recovery_security_lookup=1 "
    "ravyn_recovery_graphics_lookup=1 ravyn_recovery_notify_lookup=1 "
    "ravyn_recovery_console_lookup=1 ravyn_recovery_objc_trust=1 "
    "ravyn_recovery_agent_lookup=1 ravyn_recovery_ui_lookup=1 "
    "ravyn_recovery_preferences_read=1 ravyn_recovery_render_lookup=1 "
    "ravyn_recovery_storage_lookup=1 ravyn_recovery_ram_disk=1 "
    "ravyn_recovery_font_lookup=1 ravyn_apfs=1"
)

prep_cmd = [
    "python3", str(prep_script),
    "--name", OUT_PROFILE_NAME,
    "--board", "pi5-core",
    "--reference-cpu", "neoverse-v1",
    "--arm64e-reference",
    "--framebuffer",
    "--serial-mode", "3",
    "--kernel", str(CANDIDATE),
    "--ramdisk", str(base_profile / "ramdisk.img"),
    "--recovery-data", str(base_profile / "ramdisk-Data.img"),
    "--recovery-volumes", str(base_profile / "ramdisk-Volumes.img"),
    "--recovery-hardware", str(base_profile / "ramdisk-Hardware.img"),
    "--recovery-environment",
    "--recovery-disk",
    "--emulated-pointer",
    "--platform-uuid", uuid_val,
    "--link-ramdisks",
    "--extra-boot-args", extra_args,
]
subprocess.run(prep_cmd, check=True)

print(f"Successfully packaged {out_profile_dir}!")
