#!/usr/bin/env python3
import hashlib
import json
import os
from pathlib import Path
import shlex
import subprocess

HERE = Path(__file__).resolve().parent
ARM = HERE.parent
ROOT = ARM.parent
NATIVE = ARM/"build/recovery-native-sandbox-85"
UTIL = ARM/"build/recovery-utilities-88"
XNU = ARM/"build/xnu/DEVELOPMENT_ARM64_BCM2837"
TC = ROOT/"build/Toolchains/Default.xctoolchain/usr"
STEM = "kernel-recovery-85-native-quarantine-objects-hardware"
SOURCE = NATIVE/"libiosurface-native-surface.a"
ARCHIVE = UTIL/"libiosurface-with-pl050.a"
OUT = UTIL/"kernel-recovery-disk.candidate"

flags = json.loads((ARM/"logs/iohid-embedded-commands.json").read_text())[0]
flags = flags[:flags.index("-c")]
flags.extend(["-DRAVYN_RECOVERY_POINTER=1", "-DRAVYN_RECOVERY_SWAP_TRACE=1"])

logpath = ARM/"logs/build-recovery-disk-kernel.log"
with logpath.open("w") as log:
    objects = []
    for source in ("iomobile-framebuffer-arm64", "recovery-pl050-mouse"):
        obj = UTIL / f"{source}.o"
        subprocess.run([*flags, "-c", str(ARM/"tools"/f"{source}.cpp"),
                        "-o", str(obj)], stdout=log, stderr=subprocess.STDOUT, check=True)
        objects.append(obj)
    retained = UTIL/"iosurface-arm64.o"
    retained.write_bytes(subprocess.check_output(["llvm-ar", "p", str(SOURCE), retained.name]))
    subprocess.run(["llvm-ar", "rcs", str(ARCHIVE), str(retained), *(str(o) for o in objects)], check=True)

    rootless_cmd = [
        "/usr/bin/clang", "-DARM64_BOARD_CONFIG_BCM2837", "-target", "aarch64-apple-darwin19.6",
        "-mcpu=cortex-a53", "-include", str(ARM/"build/include/TargetConditionals.h"),
        "-DRAVYN_ARM64_STATIC_IOGRAPHICS=1", "-DRAVYN_ARM64_STATIC_IOSTORAGE=1",
        "-c", "-g", "-nostdinc", "-w", "-ferror-limit=10000", "-fno-builtin", "-fblocks",
        "-fno-common", "-fsigned-bitfields", "-fmerge-all-constants", "-fno-stack-clash-protection",
        "-fno-stack-check", "-mno-stack-arg-probe", "-mmacosx-version-min=10.15",
        "-DXNU_TARGET_OS_OSX", "-DPLATFORM_MacOSX", "-DAPPLE", "-DKERNEL", "-DKERNEL_PRIVATE",
        "-DXNU_KERNEL_PRIVATE", "-DPRIVATE", "-D__MACHO__=1", "-Dvolatile=__volatile", "-DMACH",
        "-DNO_DIRECT_RPC", "-DAH_ALL_CRYPTO", "-DTRAFFIC_MGT", "-DMULTICAST", "-DTCP_DROP_SYNFIN",
        "-DICMP_BANDLIM", "-DPSYNCH", "-DFLOW_DIVERT", "-DNECP", "-DCONTENT_FILTER",
        "-DPACKET_MANGLER", "-DOLD_SEMWAIT_SIGNAL", "-DCONFIG_WORKQUEUE", "-DNAMEDSTREAMS",
        "-DCONFIG_MNT_ROOTSNAP", "-DCONFIG_NFS_GSS", "-DCONFIG_NETBOOT", "-DIPSEC", "-DIPSEC_ESP",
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
        "-Wno-cast-align", "-I.", "-I" + str(ROOT/"src/ravynos/Kernel/xnu/osfmk"),
        "-I" + str(ROOT/"src/ravynos/Kernel/xnu/bsd"), "-I" + str(ROOT/"src/ravynos/Kernel/xnu/libkern"),
        "-I" + str(ROOT/"src/ravynos/Kernel/xnu/osfmk/libsa"), "-I" + str(ROOT/"src/ravynos/Kernel/xnu/pexpert"),
        "-I" + str(ROOT/"src/ravynos/Kernel/xnu/iokit"), "-I" + str(ROOT/"src/ravynos/Kernel/xnu/security"),
        "-I" + str(ROOT/"src/ravynos/Kernel/xnu/"), "-I" + str(ARM/"build/xnu/EXPORT_HDRS/"),
        "-I" + str(ARM/"build/xnu/EXPORT_HDRS/osfmk"), "-I" + str(ARM/"build/xnu/EXPORT_HDRS/bsd"),
        "-I" + str(ARM/"build/xnu/EXPORT_HDRS/libkern"), "-I" + str(ARM/"build/xnu/EXPORT_HDRS/iokit"),
        "-I" + str(ARM/"build/xnu/EXPORT_HDRS/pexpert"), "-I" + str(ARM/"build/xnu/EXPORT_HDRS/libsa"),
        "-I" + str(ARM/"build/xnu/EXPORT_HDRS/security"), "-I" + str(ARM/"build/xnu/EXPORT_HDRS/san"),
        "-I" + str(ROOT/"src/ravynos/Kernel/xnu/EXTERNAL_HEADERS"),
        "-I" + str(ROOT/"build/Developer/Platforms/ravynOS.platform/Developer/SDKs/ravynOS.sdk/usr/local/include/kernel"),
        str(ROOT/"src/ravynos/Kernel/xnu/bsd/kern/kern_ravyn_rootless.c"),
        "-o", str(UTIL/"kern_ravyn_rootless.o"),
    ]
    subprocess.run(rootless_cmd, cwd=XNU/"bsd/DEVELOPMENT", stdout=log, stderr=subprocess.STDOUT, check=True)

    command = shlex.split(json.loads((NATIVE/(STEM+".json")).read_text())["command"])
    command[command.index(f"-Wl,-force_load,{SOURCE}")] = f"-Wl,-force_load,{ARCHIVE}"
    assert Path(command[-1]) == NATIVE/(STEM+".candidate")
    command[-1] = str(OUT)
    filelist_position = command.index("-filelist") + 1
    original_list = Path(command[filelist_position]).read_text()
    for subsystem, name in (("osfmk", "machine_task.o"), ("bsd", "kern_exec.o"), ("bsd", "kern_ravyn_rootless.o")):
        old_object = XNU/subsystem/"DEVELOPMENT"/name
        assert original_list.count(str(old_object)) == 1
        original_list = original_list.replace(str(old_object), str(UTIL/name))
    private_list = UTIL/"link-pointer-abi.filelist"
    private_list.write_text(original_list)
    command[filelist_position] = str(private_list)
    env = os.environ.copy()
    env["LD_LIBRARY_PATH"] = f"{ROOT}/build/host/lib:{TC}/lib"
    subprocess.run(command, cwd=XNU, env=env, stdout=log, stderr=subprocess.STDOUT, check=True)

digest = hashlib.sha256(OUT.read_bytes()).hexdigest()
print(f"Built kernel-recovery-disk.candidate: {digest}")
