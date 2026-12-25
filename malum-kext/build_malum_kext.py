#!/usr/bin/env python3
"""Build and inject the clean-room C++20 Raspberry Pi 5 (BCM2712) hardware driver
suite (`pi5_kext`) into macOS 27.2.1 `vma2_arm64_e.img`.

Memory placement inside dead FairPlayIOKit cipher regions (zero live symbol overlap,
zero writes outside FairPlayIOKit; com.apple.filesystems.udf is untouched):
  - RO (.rodata)        : 0xfffffe0008d00000 .. 0xfffffe0008d7f000 (508 KiB max)
  - RX (.text)          : 0xfffffe0008d88000 .. 0xfffffe0008df7000 (444 KiB max)
  - RW (.data + .bss)   : 0xfffffe000ad1e000 .. 0xfffffe000ad24000 ( 24 KiB max)

RO/RX split and per-file optimisation layout adopted from Pectin by Cosmo
(github.com/Cosmo/pectin), used with permission.

Single-instruction hook in bsd_init:
  - 0xfffffe000a474e8c: `bl _IOFindBSDRoot` -> `bl ravyn_pi5_before_find_bsd_root`
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import struct
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "malum-xlate"))
import kernel_builds as kb  # noqa: E402

VIRT_BASE = kb.VIRT_BASE
KEXT_RO_VA = 0xfffffe0008d00000
KEXT_RO_MAX = 0x7f000
KEXT_RX_VA = 0xfffffe0008d88000
KEXT_RX_MAX = 0x6f000
KEXT_RW_VA = 0xfffffe000ad1e000
KEXT_RW_MAX = 0x6000
HOOK_BL_VA, HOOK_EXPECTED_INSN = kb.DEFAULT.kext_hook  # bsd_init -> _IOFindBSDRoot
BRK_DEAD_INSN = 0xd429a980  # brk #0x4d4c

SOURCES = [
    "boot_device.cpp",
    "vc_mailbox.cpp",
    "cpu_report.cpp",
    "sysinfo_pi5.cpp",
    "status_bcm2712.cpp",
    "led_bcm2712.cpp",
    "rtc_bcm2712.cpp",
    "sdhci_bcm2712.cpp",
    "pcie_bcm2712.cpp",
    "nvme_host_bcm2712.cpp",
    "nvme_bcm2712.cpp",
    "nvme_smart_uc.cpp",
    "v3d71_hw.cpp",
    "malum_v3d_service.cpp",
    "display_bcm2712.cpp",
    "hdmi_kms_bcm2712.cpp",
    "display_edid.cpp",
    "eth_registry.cpp",
    "eth_rp1_macb.cpp",
    "usb_storage_rp1.cpp",
    "xhci_host_rp1.cpp",
    "xhci_rp1.cpp",
    "sdio_bcm2712.cpp",
    "wifi_bcm43455.cpp",
    "bluetooth_cyw43455.cpp",
    "wifi_sdio_bcm2712.cpp",
    "wifi_sdio_dat1.cpp",
    "cyw43455_firmware.cpp",
    "cyw43455_link.cpp",
    "wifi_native_wcl_scan.cpp",
    "wifi_native_scan_worker.cpp",
    "wifi_native_scan_events.cpp",
    "wifi_native_wcl_kernel.cpp",
    "wifi_native_wcl_join.cpp",
    "wifi_native_join_worker.cpp",
    "wifi_native_skywalk.cpp",
    "wifi_native_skywalk_radio.cpp",
    "wifi_native_wpa2.cpp",
    "wifi_native_registry.cpp",
    "wifi_native_boot.cpp",
    "wifi_native.cpp",
    "pwrbtn_bcm2712.cpp",
    "smc_pi5.cpp",
    "hdmi_audio_bcm2712.cpp",
    "hdmi_audio_iokit.cpp",
    "apple_usb.cpp",
    "rp1_bus.cpp",
    "rp1_msi.cpp",
    "serial_pl011.cpp",
    "header_rp1.cpp",
    "osmetaclass_lock.cpp",
    "shutdown_pi5.cpp",
    "pcie2_diag_log.cpp",
    "kext_runtime.cpp",
    "malum_pi5_entry.cpp",
]

# Radxa ROCK 3A (RK3568, docs/ROCK3A.md): only the RK3568 adapters, never BCM2712/RP1 MMIO.
ROCK3A_SOURCES = [
    "boot_device.cpp",
    "nvme_host_rk3568.cpp",
    "nvme_bcm2712.cpp",
    "nvme_smart_uc.cpp",
    "rtc_hym8563.cpp",
    "tsadc_rk3568.cpp",
    "pmic_rk809.cpp",
    "cpufreq_rk3568.cpp",
    "wdt_rk3568.cpp",
    "display_rk3568.cpp",
    "bootlogo_rk3568.cpp",
    "bootfb_rk3568.cpp",
    "present_rk3568.cpp",
    "accel_rk3568.cpp",
    "gpu_mali_rk3568.cpp",
    "gpu_mali_client_rk3568.cpp",
    "gpu_mali_bo_rk3568.cpp",
    "present_client_rk3568.cpp",
    "mfb_rk3568.cpp",
    "eth_registry.cpp",
    "eth_dwmac_rk3568.cpp",
    "xhci_host_rk3568.cpp",
    "xhci_rp1.cpp",
    "usb_storage_rp1.cpp",
    "shutdown_pi5.cpp",
    "osmetaclass_lock.cpp",
    "kext_runtime.cpp",
    "malum_rock3a_entry.cpp",
]

BOARD_SOURCES = {"pi5": SOURCES, "rock3a": ROCK3A_SOURCES}
BOARD_CPU = {"pi5": "cortex-a76", "rock3a": "cortex-a55"}

# Per-file optimisation policy (all units also pass -fno-unroll-loops):
# - -O2 for hot-path block I/O, Ethernet, xHCI, SDHCI, the mailbox and the ROCK 3A frame copy.
# - -Oz for cold, init-only, and opt-in modules.
# - -Os for the remaining active drivers (GPU, display, default SDIO/Wi-Fi).
SPEED_OPT_SOURCES: frozenset[str] = frozenset({
    "vc_mailbox.cpp",
    "sdhci_bcm2712.cpp",
    "nvme_bcm2712.cpp",
    "eth_rp1_macb.cpp",
    "usb_storage_rp1.cpp",
    "xhci_rp1.cpp",
    "apple_usb.cpp",
})

COMPACT_OPT_SOURCES: frozenset[str] = frozenset({
    "boot_device.cpp",
    "shutdown_pi5.cpp",
    "cpu_report.cpp",
    "sysinfo_pi5.cpp",
    "status_bcm2712.cpp",
    "led_bcm2712.cpp",
    "rtc_bcm2712.cpp",
    "pcie_bcm2712.cpp",
    "nvme_host_bcm2712.cpp",
    "nvme_smart_uc.cpp",
    "bluetooth_cyw43455.cpp",
    "wifi_sdio_bcm2712.cpp",
    "wifi_sdio_dat1.cpp",
    "cyw43455_firmware.cpp",
    "cyw43455_link.cpp",
    "wifi_native_wcl_scan.cpp",
    "wifi_native_scan_worker.cpp",
    "wifi_native_scan_events.cpp",
    "wifi_native_wcl_kernel.cpp",
    "wifi_native_wcl_join.cpp",
    "wifi_native_join_worker.cpp",
    "wifi_native_skywalk.cpp",
    "wifi_native_skywalk_radio.cpp",
    "wifi_native_wpa2.cpp",
    "wifi_native_registry.cpp",
    "wifi_native_boot.cpp",
    "wifi_native.cpp",
    "pwrbtn_bcm2712.cpp",
    "smc_pi5.cpp",
    "hdmi_audio_bcm2712.cpp",
    "hdmi_audio_iokit.cpp",
    "rp1_bus.cpp",
    "rp1_msi.cpp",
    "serial_pl011.cpp",
    "header_rp1.cpp",
    "pcie2_diag_log.cpp",
    "malum_pi5_entry.cpp",
    "eth_registry.cpp",
    "display_edid.cpp",
    "hdmi_kms_bcm2712.cpp",
})


def opt_flag_for_source(src_name: str) -> str:
    """Return the compiler optimisation flag (-O2, -Oz, or -Os) for a source file."""
    if src_name in SPEED_OPT_SOURCES or src_name in ("eth_dwmac_rk3568.cpp", "present_rk3568.cpp"):
        return "-O2"
    if src_name in COMPACT_OPT_SOURCES:
        return "-Oz"
    return "-Os"


def enc_bl(pc: int, target: int) -> int:
    delta = (target - pc) >> 2
    if not (-(1 << 25) <= delta < (1 << 25)):
        raise ValueError(f"BL target out of range: {pc:#x} -> {target:#x}")
    return 0x94000000 | (delta & 0x3ffffff)


def enc_b(pc: int, target: int) -> int:
    delta = (target - pc) >> 2
    if not (-(1 << 25) <= delta < (1 << 25)):
        raise ValueError(f"B target out of range: {pc:#x} -> {target:#x}")
    return 0x14000000 | (delta & 0x3ffffff)


def validate_region_sizes(
    ro_len: int,
    ro_span: int,
    rx_len: int,
    rx_span: int,
    rw_span: int,
    ro_max: int = KEXT_RO_MAX,
    rx_max: int = KEXT_RX_MAX,
    rw_max: int = KEXT_RW_MAX,
) -> None:
    """Fail if RO, RX, or RW overflows its fixed FairPlayIOKit kernelcache slot."""
    if not (0 <= ro_len <= ro_max and 0 <= ro_span <= ro_max):
        raise ValueError(f"RO overflow: len={ro_len:#x}, span={ro_span:#x} > {ro_max:#x}")
    if not (0 < rx_len <= rx_max and 0 < rx_span <= rx_max):
        raise ValueError(f"RX overflow: len={rx_len:#x}, span={rx_span:#x} > {rx_max:#x}")
    if not (0 <= rw_span <= rw_max):
        raise ValueError(f"RW overflow: span={rw_span:#x} > {rw_max:#x}")


def generate_linker_script(
    kpi_ld_path: Path,
    brk_test_ro: bool = False,
    ro_va: int = KEXT_RO_VA,
    rx_va: int = KEXT_RX_VA,
    rw_va: int = KEXT_RW_VA,
) -> str:
    """Generate the ld.lld linker script placing .rodata in RO (or in RX for --brk-test-ro)."""
    if brk_test_ro:
        return f"""
INCLUDE "{kpi_ld_path}"
ENTRY(ravyn_pi5_before_find_bsd_root)
SECTIONS {{
  . = {ro_va:#x};
  _ro_end = .;

  . = {rx_va:#x};
  .text : ALIGN(16) {{
    *(.text.startup*)
    KEEP(*(.text.malum_hooks))
    *(.text*)
  }}
  .rodata : ALIGN(16) {{
    KEEP(*(.rodata.malum_msi_frame))
    *(.rodata*)
  }}
  _rx_end = .;

  . = {rw_va:#x};
  .data : ALIGN(16) {{
    *(.data*)
  }}
  .bss : ALIGN(16) {{
    *(.bss*)
    *(COMMON)
  }}
  _rw_end = .;

  /DISCARD/ : {{ *(.comment) *(.note*) *(.eh_frame*) *(.ARM*) }}
}}
"""

    return f"""
INCLUDE "{kpi_ld_path}"
ENTRY(ravyn_pi5_before_find_bsd_root)
SECTIONS {{
  . = {ro_va:#x};
  .rodata : ALIGN(16) {{
    KEEP(*(.rodata.malum_msi_frame))
    *(.rodata*)
  }}
  _ro_end = .;

  . = {rx_va:#x};
  .text : ALIGN(16) {{
    *(.text.startup*)
    KEEP(*(.text.malum_hooks))
    *(.text*)
  }}
  _rx_end = .;

  . = {rw_va:#x};
  .data : ALIGN(16) {{
    *(.data*)
  }}
  .bss : ALIGN(16) {{
    *(.bss*)
    *(COMMON)
  }}
  _rw_end = .;

  /DISCARD/ : {{ *(.comment) *(.note*) *(.eh_frame*) *(.ARM*) }}
}}
"""


def inject_kext_regions(
    kc: bytearray,
    ro_bytes: bytes,
    rx_bytes: bytes,
    rw_bytes: bytes,
    rw_span: int,
    brk_test_ro: bool = False,
    virt_base: int = VIRT_BASE,
    ro_va: int = KEXT_RO_VA,
    ro_max: int = KEXT_RO_MAX,
    rx_va: int = KEXT_RX_VA,
    rx_max: int = KEXT_RX_MAX,
    rw_va: int = KEXT_RW_VA,
    rw_max: int = KEXT_RW_MAX,
) -> None:
    """Write RO, RX, and RW payloads into kc in place without touching any other region."""
    validate_region_sizes(
        ro_len=len(ro_bytes),
        ro_span=len(ro_bytes),
        rx_len=len(rx_bytes),
        rx_span=len(rx_bytes),
        rw_span=rw_span,
        ro_max=ro_max,
        rx_max=rx_max,
        rw_max=rw_max,
    )
    if len(rw_bytes) > rw_span:
        raise ValueError(f"RW init payload ({len(rw_bytes):#x}) exceeds rw_span ({rw_span:#x})")

    ro_off = ro_va - virt_base
    if brk_test_ro:
        brk_fill = struct.pack("<I", BRK_DEAD_INSN) * (ro_max // 4)
        kc[ro_off : ro_off + ro_max] = brk_fill
    elif ro_bytes:
        kc[ro_off : ro_off + len(ro_bytes)] = ro_bytes

    rx_off = rx_va - virt_base
    kc[rx_off : rx_off + len(rx_bytes)] = rx_bytes

    rw_off = rw_va - virt_base
    kc[rw_off : rw_off + rw_span] = b"\x00" * rw_span
    if rw_bytes:
        kc[rw_off : rw_off + len(rw_bytes)] = rw_bytes


def main() -> None:
    here = Path(__file__).resolve().parent
    ap = argparse.ArgumentParser()
    ap.add_argument("--kc-ref", type=Path,
                    default=Path(os.environ.get("MALUM_KC_REF", "build/work/vma2_arm64.img")))
    ap.add_argument("--kc-in", type=Path,
                    default=Path(os.environ.get("MALUM_KC_IN", "build/work/vma2_arm64_e.img")))
    ap.add_argument("--kc-out", type=Path,
                    default=Path(os.environ.get("MALUM_KC_IN", "build/work/vma2_arm64_e.img")))
    ap.add_argument("--build-dir", type=Path,
                    default=Path(os.environ.get("MALUM_BUILD_DIR", "build/malum-kext")))
    ap.add_argument("--build", choices=sorted(kb.BUILDS), default=os.environ.get("MALUM_BUILD"),
                    help="vma2 kernelcache build (default: detect from --kc-in)")
    ap.add_argument("--board", choices=sorted(BOARD_SOURCES), default="pi5",
                    help="driver suite: pi5 (Raspberry Pi 5) or rock3a (Radxa ROCK 3A, RK3568)")
    ap.add_argument("--compile-only", action="store_true",
                    help="Compile and link ELF without modifying kernelcache")
    ap.add_argument("--synthetic-kpi", action="store_true",
                    help="Use synthetic KPI stubs for CI/host -Werror compile checks without Apple kernelcache")
    ap.add_argument("--apple-usb", action="store_true",
                    help="Hand the RP1 xHCI controllers to Apple's USB stack (docs/APPLE-USB-STACK.md); "
                         "the boot image also needs apple_usb_dt.py")
    ap.add_argument("--ipsw", type=Path, default=os.environ.get("MALUM_IPSW") or None,
                    help="rock3a: the UniversalMac 26B131/26C62/26C91 IPSW, source of the boot logo "
                         "(gen_bootlogo.py; env MALUM_IPSW)")
    ap.add_argument("--brk-test-ro", action="store_true",
                    help="Keep .rodata in RX and fill the FairPlayIOKit RO slot with BRK #0x4d4c "
                         "to prove the RO slot is dead on hardware")
    args = ap.parse_args()

    sources = BOARD_SOURCES[args.board]
    pi5 = args.board == "pi5"
    if not pi5 and not args.synthetic_kpi and args.ipsw is None:
        raise SystemExit("ERROR: --board rock3a needs --ipsw (or MALUM_IPSW) for the boot logo")
    if args.apple_usb and not pi5:
        raise SystemExit("ERROR: --apple-usb is Raspberry Pi 5 only")
    if args.synthetic_kpi and not args.compile_only:
        raise SystemExit(
            "ERROR: --synthetic-kpi is restricted to --compile-only verification "
            "and cannot patch or emit deployable hardware images."
        )

    unknown_opt = sorted((SPEED_OPT_SOURCES | COMPACT_OPT_SOURCES) - set(SOURCES))
    if unknown_opt:
        raise SystemExit(f"ERROR: optimisation sets contain unknown files: {unknown_opt}")
    overlap_opt = sorted(SPEED_OPT_SOURCES & COMPACT_OPT_SOURCES)
    if overlap_opt:
        raise SystemExit(f"ERROR: sources listed in both -O2 and -Oz sets: {overlap_opt}")

    missing_tools = [t for t in ("clang++", "ld.lld", "llvm-objcopy", "llvm-nm") if shutil.which(t) is None]
    if missing_tools:
        raise SystemExit(
            f"ERROR: missing required toolchain binaries in PATH: {', '.join(missing_tools)}"
        )

    build = args.build_dir
    build.mkdir(parents=True, exist_ok=True)
    kbuild = kb.BUILDS[args.build] if args.build else None
    if kbuild is None and not args.synthetic_kpi:
        for source in (args.kc_ref, args.kc_in):
            if source.is_file():
                kbuild = kb.detect(source.read_bytes())
                break
    slots = kbuild or kb.DEFAULT

    # 1. Auto-generate KPI linker script and vtable slot header
    kpi_cmd = ["python3", str(here / "gen_vma2_kpi.py"), "--out-dir", str(build)]
    kpi_cmd += ["--synthetic"] if args.synthetic_kpi else ["--kc", str(args.kc_ref)]
    subprocess.run(kpi_cmd, check=True)
    if not pi5:
        logo_cmd = ["python3", str(here / "gen_bootlogo.py"), "--out-dir", str(build)]
        logo_cmd += ["--synthetic"] if args.synthetic_kpi else ["--ipsw", str(args.ipsw)]
        if kbuild is not None:
            logo_cmd += ["--build", kbuild.build]
        subprocess.run(logo_cmd, check=True)

    # 2. Compile every C++20 translation unit with strict zero-warning flags and per-file opt policy
    objs: list[Path] = []
    cflags = [
        "clang++",
        "--target=aarch64-none-elf",
        "-std=c++20",
        "-ffreestanding",
        "-nostdinc++",
        # XNU reserves x18 and may clobber it across an interrupt.
        "-ffixed-x18",
        "-fno-unroll-loops",
        "-nostdlib",
        "-ffunction-sections",
        "-fdata-sections",
        f"-mcpu={BOARD_CPU[args.board]}",
        "-mgeneral-regs-only",
        # Keep x29 as a valid frame pointer for XNU stack unwinding.
        "-fno-omit-frame-pointer",
        # DMA rings and buffers are ml_io_map()ped as Device memory, where misaligned accesses fault;
        # without this, clang merges byte loads (e.g. read_le16 at an odd offset) into ldurh.
        "-mstrict-align",
        "-fno-pic",
        "-fno-pie",
        "-fno-exceptions",
        "-fno-rtti",
        "-fno-stack-protector",
        "-fno-threadsafe-statics",
        "-fno-use-cxa-atexit",
        "-fno-builtin",
        "-Wall",
        "-Wextra",
        "-Werror",
        f"-I{here}",
        f"-I{build}",
        # Per-build instance offsets in Apple classes the suite fills in (kernel_builds.py).
        f"-DMALUM_MFB_CACHED_SIZE={slots.mfb_cached_size:#x}u",
    ]
    shared = set(SOURCES) & set(ROCK3A_SOURCES)
    board_dir = here.parent / "old/malum-kext" if pi5 else here / "rock3a"
    for src_name in sources:
        src = (here if src_name in shared else board_dir) / src_name
        obj = build / (Path(src_name).stem + ".o")
        opt = opt_flag_for_source(src_name)
        subprocess.run([*cflags, opt, "-c", str(src), "-o", str(obj)], check=True)
        objs.append(obj)

    # 3. Link into exact FairPlayIOKit RO (.rodata), RX (.text), and RW (.data + .bss) addresses
    ld_path = build / "pi5_kext.ld"
    ld_path.write_text(generate_linker_script(build / "vma2_kpi_addrs.ld", brk_test_ro=args.brk_test_ro,
                                             ro_va=slots.kext_ro, rx_va=slots.kext_rx, rw_va=slots.kext_rw))

    elf_name = "pi5_kext_SYNTHETIC_DO_NOT_DEPLOY.elf" if args.synthetic_kpi else "pi5_kext.elf"
    elf_path = build / elf_name
    subprocess.run(
        ["ld.lld", "-T", str(ld_path), "--gc-sections", "-z", "max-page-size=16384",
         *(["-u", "ravyn_hv_vmm_present_hook"] if pi5 else []),
         *[str(o) for o in objs], "-o", str(elf_path)],
        check=True,
    )

    # 4. Extract RO, RX, and RW payloads and verify symbol & size invariants
    ro_bin = build / ("pi5_kext_ro.synthetic.tmp" if args.synthetic_kpi else "pi5_kext_ro.bin")
    rx_bin = build / ("pi5_kext_rx.synthetic.tmp" if args.synthetic_kpi else "pi5_kext_rx.bin")
    rw_bin = build / ("pi5_kext_rw.synthetic.tmp" if args.synthetic_kpi else "pi5_kext_rw.bin")
    if args.brk_test_ro:
        ro_bin.unlink(missing_ok=True)
        subprocess.run(
            ["llvm-objcopy", "-O", "binary", "-j", ".text", "-j", ".rodata", str(elf_path), str(rx_bin)],
            check=True,
        )
    else:
        subprocess.run(
            ["llvm-objcopy", "-O", "binary", "-j", ".rodata", str(elf_path), str(ro_bin)],
            check=True,
        )
        subprocess.run(
            ["llvm-objcopy", "-O", "binary", "-j", ".text", str(elf_path), str(rx_bin)],
            check=True,
        )
    subprocess.run(
        ["llvm-objcopy", "-O", "binary", "-j", ".data", str(elf_path), str(rw_bin)],
        check=True,
    )

    nm_out = subprocess.check_output(["llvm-nm", str(elf_path)], text=True)
    syms: dict[str, int] = {}
    for line in nm_out.splitlines():
        parts = line.split()
        if len(parts) >= 3:
            try:
                syms[parts[2]] = int(parts[0], 16)
            except ValueError:
                pass

    ro_bytes = b"" if args.brk_test_ro else ro_bin.read_bytes()
    rx_bytes = rx_bin.read_bytes()
    rw_bytes = rw_bin.read_bytes()
    if args.synthetic_kpi:
        ro_bin.unlink(missing_ok=True)
        rx_bin.unlink(missing_ok=True)
        rw_bin.unlink(missing_ok=True)

    ro_span = syms["_ro_end"] - slots.kext_ro
    rx_span = syms["_rx_end"] - slots.kext_rx
    rw_span = syms["_rw_end"] - slots.kext_rw
    entry_va = syms["ravyn_pi5_before_find_bsd_root"]
    vmm_hook_va = syms["ravyn_hv_vmm_present_hook"] if pi5 else None

    validate_region_sizes(len(ro_bytes), ro_span, len(rx_bytes), rx_span, rw_span,
                          ro_max=slots.kext_ro_max, rx_max=slots.kext_rx_max, rw_max=slots.kext_rw_max)

    ro_free = slots.kext_ro_max - ro_span
    rx_free = slots.kext_rx_max - rx_span
    rw_free = slots.kext_rw_max - rw_span
    mode_tag = " [BRK-TEST-RO]" if args.brk_test_ro else ""
    print(
        f"[{args.board.upper()}-KEXT] Built clean C++20 suite{mode_tag}: "
        f"RX={rx_span}B/{slots.kext_rx_max}B (+{rx_free}B free) @ {slots.kext_rx:#x} | "
        f"RO={ro_span}B/{slots.kext_ro_max}B (+{ro_free}B free) @ {slots.kext_ro:#x} | "
        f"RW(data+bss)={rw_span}B/{slots.kext_rw_max}B ({len(rw_bytes)}B init, +{rw_free}B free) @ {slots.kext_rw:#x} | "
        f"entry={entry_va:#x}"
    )
    if args.compile_only:
        return

    # 5. Inject RO+RX payloads, zero+write RW payload, and patch bsd_init BL -> entry
    kc = bytearray(args.kc_in.read_bytes())
    kbuild = kbuild or kb.detect(bytes(kc))
    hook_va, hook_expect = kbuild.kext_hook
    inject_kext_regions(kc, ro_bytes, rx_bytes, rw_bytes, rw_span, brk_test_ro=args.brk_test_ro,
                        ro_va=slots.kext_ro, ro_max=slots.kext_ro_max, rx_va=slots.kext_rx,
                        rx_max=slots.kext_rx_max, rw_va=slots.kext_rw, rw_max=slots.kext_rw_max)

    hook_off = hook_va - VIRT_BASE
    cur_insn = struct.unpack_from("<I", kc, hook_off)[0]
    new_insn = enc_bl(hook_va, entry_va)
    cur_is_kext_bl = False
    if (cur_insn & 0xfc000000) == 0x94000000:
        imm26 = cur_insn & 0x3ffffff
        if imm26 & (1 << 25):
            imm26 -= (1 << 26)
        cur_target = hook_va + (imm26 << 2)
        cur_is_kext_bl = (slots.kext_rx <= cur_target < slots.kext_rx + slots.kext_rx_max)
    if cur_insn not in (hook_expect, new_insn) and not cur_is_kext_bl:
        raise RuntimeError(f"Unexpected instruction at {hook_va:#x}: {cur_insn:#010x} != {hook_expect:#010x}")
    struct.pack_into("<I", kc, hook_off, new_insn)

    import gen_vma2_kpi

    ref = args.kc_ref.read_bytes()
    kc_syms, _ = gen_vma2_kpi.load_symbols(args.kc_ref)

    vmm_target_va = None
    if pi5:
        # Patch sysctl_hv_vmm_present -> ravyn_hv_vmm_present_hook (no-op unless malum_bt=1)
        vmm_target_va = gen_vma2_kpi.find_sysctl_hv_vmm_present(ref, kc_syms)
        vmm_off = vmm_target_va - VIRT_BASE
        cur_vmm = struct.unpack_from("<I", kc, vmm_off)[0]
        new_vmm = enc_b(vmm_target_va, vmm_hook_va)
        cur_is_kext_b = False
        if (cur_vmm & 0xfc000000) == 0x14000000:
            imm26 = cur_vmm & 0x3ffffff
            if imm26 & (1 << 25):
                imm26 -= (1 << 26)
            cur_target = vmm_target_va + (imm26 << 2)
            cur_is_kext_b = slots.kext_rx <= cur_target < slots.kext_rx + slots.kext_rx_max
        if cur_vmm not in (0xD503237F, 0xD503245F, new_vmm) and not cur_is_kext_b:
            raise RuntimeError(f"Unexpected instruction at sysctl_hv_vmm_present {vmm_target_va:#x}: {cur_vmm:#010x}")
        struct.pack_into("<I", kc, vmm_off, new_vmm)
    else:
        # A Pi 5 suite injected earlier leaves this branch pointing into the replaced RX region.
        vmm_target_va = gen_vma2_kpi.find_sysctl_hv_vmm_present(ref, kc_syms)
        if struct.unpack_from("<I", kc, vmm_target_va - VIRT_BASE)[0] not in (0xD503237F, 0xD503245F):
            raise RuntimeError("kernelcache already carries the Pi 5 suite; inject into a fresh vma2_arm64_e.img")

    if args.apple_usb:
        import apple_usb_patches
        set_spec = gen_vma2_kpi.find_iodmacommand_set_specification(ref, kc_syms)
        for line in apple_usb_patches.apply(kc, ref, kc_syms, set_spec, syms,
                                            slots.kext_rx, slots.kext_rx + slots.kext_rx_max):
            print(f"[PI5-KEXT] apple-usb {line}")
        layout = {"msi_frame_va": hex(syms["ravyn_apple_usb_msi_frame"])}
        (build / "apple_usb.json").write_text(json.dumps(layout, indent=2) + "\n")
        print(f"[PI5-KEXT] apple-usb MSI frame @ {layout['msi_frame_va']} -> {build / 'apple_usb.json'}")

    args.kc_out.write_bytes(kc)
    print(
        f"[KEXT] Injected {args.board} suite ({kbuild.build}) into {args.kc_out} | hook {hook_va:#x} -> {entry_va:#x}"
        + (f" | vmm_hook {vmm_target_va:#x} -> {vmm_hook_va:#x}" if pi5 else "")
    )


if __name__ == "__main__":
    main()
