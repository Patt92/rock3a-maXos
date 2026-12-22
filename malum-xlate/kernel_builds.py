"""Kernelcache layouts and boot-patch sites for the supported vma2 builds.

Everything here was derived from the build's own kernelcache: segment table, the symbol
table (where the code is exported), and instruction neighbourhoods for the unexported
exception vector and CSR bootstrap. Each site carries the instruction expected there, so a
mismatch stops the build instead of patching the wrong address.

A new release needs its own entry with re-derived values. Auto-detection uses __TEXT_EXEC,
which differs between 26B131 and 26C62; builds that share a layout (26C62 and 26C91 ship the same
XNU) are told apart by the kernelcache's LC_UUID.
"""
from __future__ import annotations

import os
import struct
from dataclasses import dataclass, replace
from pathlib import Path

VIRT_BASE = 0xFFFFFE0007004000
VMA2_DEVICE_CLASS = "vma2macosap"


@dataclass(frozen=True)
class Patch:
    label: str
    va: int
    expect: int | None          # instruction that must be there (None: write blind)
    words: tuple[int, ...] = ()  # replacement
    skip: int = 0                # >0: branch va -> va + skip instead of words
    kind: str = "exact"          # "exact" or "bl" (any BL is accepted, target is verified elsewhere)


@dataclass(frozen=True)
class Shim:
    hook: int
    ret_ok: int
    fall: int
    pe: int
    pe_epilogue: int
    pe_orig: int
    iar: int
    iar_orig: int
    eoir: int
    eoir_orig: int
    irq: int
    irq_orig: int
    irq_handle: int
    irq_done: int
    init_dist: int
    init_cpu: int
    # XNU code and data the EL1 shim calls or reads (malum_el1_shim.c, passed as -D at compile time):
    # phystokv() and its first instruction, rtclock_intr(), gInterruptController (the pointer sleh_irq
    # loads at `irq`), and the GIC distributor/CPU-interface VA pointers pe_fiq_init stores.
    phystokv: int = 0
    phystokv_first: int = 0
    rtclock_intr: int = 0
    g_int_ctrl: int = 0
    gicd_ptr: int = 0
    gicc_ptr: int = 0


@dataclass(frozen=True)
class KernelBuild:
    version: str
    build: str
    text_exec_off: int
    text_exec_size: int
    fips: tuple[tuple[int, int], ...]
    fairplay: tuple[int, int]
    shim: Shim
    csr_config: int
    csr_zero: int
    csr_zero_expect: int
    hw_crypt: int
    hw_crypt_calls: tuple[tuple[str, int], ...]
    kext_hook: tuple[int, int]          # call site, expected BL
    boot_patches: tuple[Patch, ...]
    gicv3_group0: tuple[tuple[int, int], ...]
    reset_vector: tuple[int, int, int]  # va, original, replacement
    bootlogo_member: str
    bootlogo_sha256: str
    # Dead FairPlayIOKit cipher slots for the injected driver suite (RO, RX, RW).
    kext_ro: int
    kext_ro_max: int
    kext_rx: int
    kext_rx_max: int
    kext_rw: int
    kext_rw_max: int
    fairplay_text: tuple[int, int]  # FairPlayIOKit __TEXT_EXEC span (dead cipher bodies)
    fairplay_data: tuple[int, int]  # FairPlayIOKit __DATA span
    # EL2 stub (malum_el2.c, passed as -D by malum_pack.py): the kernel entry (LC_UNIXTHREAD pc) and
    # the data a secondary core reads before its MMU is on (ResetHandlerData, BootArgs, the bootstrap
    # page tables, cpu_ttep), which EL2 cleans to PoC before PSCI CPU_ON.
    # IOMobileFramebufferLegacy caches the display width/height at this instance offset (the ROCK 3A
    # framebuffer fills it in); mfb_site is one load of it, checked by verify().
    mfb_cached_size: int = 0
    mfb_site: tuple[int, int] = (0, 0)
    entry: int = 0
    reset_data: int = 0
    boot_args_kva: int = 0
    boot_pt: int = 0
    cpu_ttep: int = 0
    uuid: str = ""  # LC_UUID (hex); detect() needs it when another build has the same layout

    def el2_defines(self) -> list[str]:
        values = {"MALUM_KERNEL_ENTRY_VA": self.entry, "MALUM_RESET_DATA_VA": self.reset_data,
                  "MALUM_BOOT_ARGS_KVA": self.boot_args_kva, "MALUM_BOOT_PT_VA": self.boot_pt,
                  "MALUM_CPU_TTEP_VA": self.cpu_ttep}
        if not all(values.values()):
            raise ValueError(f"kernel_builds: EL2 addresses missing for {self.build}")
        return [f"-D{name}={value:#x}ULL" for name, value in values.items()]


def _patch(label, va, expect, *words, skip=0, kind="exact"):
    return Patch(label, va, expect, tuple(words), skip, kind)


B26B131 = KernelBuild(
    version="27.2.1",
    build="26B131",
    text_exec_off=0x00F94000,
    text_exec_size=0x028D0000,
    fips=((0xFFFFFE0009D25118, 0x35002040), (0xFFFFFE0009D254C8, 0x35000280),
          (0xFFFFFE0009D254DC, 0x35000200)),
    fairplay=(0xFFFFFE0008C62A60, 0xA9BE4FF4),
    shim=Shim(hook=0xFFFFFE000A0A450C, ret_ok=0xFFFFFE000A0A4C7C, fall=0xFFFFFE000A0A4534,
              pe=0xFFFFFE000A7F7B24, pe_epilogue=0xFFFFFE000A7F7C88, pe_orig=0xD53800A8,
              iar=0xFFFFFE000A0A81B0, iar_orig=0xD538C814, eoir=0xFFFFFE000A0A81D0,
              eoir_orig=0xD518C834, irq=0xFFFFFE000A0A7E38, irq_orig=0xD0005EA8,
              irq_handle=0xFFFFFE000A0A7E40, irq_done=0xFFFFFE000A0A7E64,
              init_dist=0xFFFFFE0007FB06CC, init_cpu=0xFFFFFE0007FB0730,
              phystokv=0xFFFFFE000A09E740, phystokv_first=0xF0FEC028, rtclock_intr=0xFFFFFE000A0B17E4,
              g_int_ctrl=0xFFFFFE000AC7D8D0, gicd_ptr=0xFFFFFE000AC7D8F8, gicc_ptr=0xFFFFFE000AC7D900),
    csr_config=0xFFFFFE000794A3F8,
    csr_zero=0xFFFFFE000A84A814,
    csr_zero_expect=0xB903FA9F,
    hw_crypt=0xFFFFFE00089A88E0,
    hw_crypt_calls=(("bl_enc_key", 0xFFFFFE000A6B6C30), ("bl_enc_cbc", 0xFFFFFE000A6B6850),
                    ("bl_dec_key", 0xFFFFFE000A6B6CC4), ("bl_dec_cbc", 0xFFFFFE000A6B69F0)),
    kext_hook=(0xFFFFFE000A474E8C, 0x940D1847),
    boot_patches=(
        _patch("gicv2_sendipi", 0xFFFFFE0007FB0574, 0x35000242, 0xD503201F),
        _patch("gicv2_cancel", 0xFFFFFE0007FB1408, None, 0xD65F03C0),
        _patch("msi_typer", 0xFFFFFE0008AACA64, 0x36F80468, 0xD503201F),
        _patch("pcicap", 0xFFFFFE000952D1B8, 0xB40002C9, 0x14000016),
        _patch("root_hash", 0xFFFFFE0009BCC3EC, 0xD503237F, 0x52800000, 0xD65F03C0),
        _patch("apfs_mount", 0xFFFFFE0009BD431C, 0x360016C0, 0xD503201F),
        _patch("ignition", 0xFFFFFE000844C74C, 0xD503237F, 0x52800040, 0xD65F03C0),
        _patch("cs_validate", 0xFFFFFE000A52FE20, 0x340003C0, 0x1400001E),
        _patch("entitlement", 0xFFFFFE000A7BD7C0, 0x92800001, 0xD2A80001),
        _patch("shutdown", 0xFFFFFE000A7E811C, 0xD2958001, 0xD2A80001, 0xD503201F, 0xD503201F),
        _patch("bsd_secure_root", 0xFFFFFE000A474EDC, 0x940D1D9F, 0xD503201F, kind="bl"),
        _patch("bsd_rootvp", 0xFFFFFE000A475128, 0x35004168, 0xD503201F),
        _patch("ks_secure_root", 0xFFFFFE00089AE00C, 0xD503237F, 0x52800000, 0xD65F03C0),
        _patch("avp_late", 0xFFFFFE00089A86A8, 0xF0FF52A0, skip=0xE4),
        _patch("xart_seed", 0xFFFFFE00089A8B48, 0x52800022, 0x52800002),
        _patch("xart_seed_storage", 0xFFFFFE00089A8BDC, 0x52800022, 0x52800002),
        _patch("xart_seed_status", 0xFFFFFE00089A8C70, 0x52800022, 0x52800002),
        _patch("xart_locker", 0xFFFFFE00089A8D04, 0x52800022, 0x52800002),
        _patch("xart_gated_key", 0xFFFFFE0008AAE410, 0x97FFFC78, 0xD503201F),
        _patch("xart_gated_load", 0xFFFFFE0008AAE428, 0x97FFFCD0, 0xD503201F),
        _patch("xart_gated_save", 0xFFFFFE0008AAE4C8, 0x97FFFD7D, 0xD503201F),
        _patch("image4", 0xFFFFFE000844379C, 0x94003509, 0xD503201F),
    ),
    gicv3_group0=((0xFFFFFE0007FAFFAC, 0xD518C87F), (0xFFFFFE0007FAFFCC, 0xD518CCC8)),
    reset_vector=(0xFFFFFE0009ED0414, 0x92401DE0, 0x92781DE0),
    bootlogo_member="Firmware/all_flash/applelogo@2x~mac-USBc.im4p",
    bootlogo_sha256="ea667655f90bcfcea308d4f0d5b9169d019b66b7351c4984e611514ccd73e1f6",
    kext_ro=0xFFFFFE0008D00000, kext_ro_max=0x7F000,
    kext_rx=0xFFFFFE0008D88000, kext_rx_max=0x6F000,
    kext_rw=0xFFFFFE000AD1E000, kext_rw_max=0x6000,
    fairplay_text=(0xFFFFFE0008C5B0D0, 0xFFFFFE0008DF73F4),
    fairplay_data=(0xFFFFFE000AD18210, 0xFFFFFE000AD24328),
    mfb_cached_size=0x1BF0, mfb_site=(0xFFFFFE00086AC5F8, 0xB95BF000),
    entry=0xFFFFFE0009ED0480, reset_data=0xFFFFFE0007890000, boot_args_kva=0xFFFFFE00078A4C40,
    boot_pt=0xFFFFFE00078A8000, cpu_ttep=0xFFFFFE0007930000,
    uuid="270f6ac51add918968b9c5f940464907",
)

B26C62 = KernelBuild(
    version="27.3",
    build="26C62",
    text_exec_off=0x00FB0000,
    text_exec_size=0x028F8000,
    fips=((0xFFFFFE0009D5D9D8, 0x35002040), (0xFFFFFE0009D5DD88, 0x35000280),
          (0xFFFFFE0009D5DD9C, 0x35000200)),
    fairplay=(0xFFFFFE0008C905F0, 0xA9BE4FF4),
    shim=Shim(hook=0xFFFFFE000A0DF878, ret_ok=0xFFFFFE000A0DFFE8, fall=0xFFFFFE000A0DF8A0,
              pe=0xFFFFFE000A83ACF0, pe_epilogue=0xFFFFFE000A83AE54, pe_orig=0xD53800A8,
              iar=0xFFFFFE000A0E351C, iar_orig=0xD538C814, eoir=0xFFFFFE000A0E353C,
              eoir_orig=0xD518C834, irq=0xFFFFFE000A0E31A4, irq_orig=0xD0006028,
              irq_handle=0xFFFFFE000A0E31AC, irq_done=0xFFFFFE000A0E31D0,
              init_dist=0xFFFFFE0007FCA84C, init_cpu=0xFFFFFE0007FCA8B0,
              # Matched against 26B131 by masked instruction sequences (phystokv: 128 words, unique;
              # rtclock_intr: 32 words), both +0x3b36c like the hook; gInterruptController from the
              # ADRP+LDR at `irq`; gicd_ptr from the one LDR of it (pe_fiq_init), gicc_ptr = gicd_ptr + 8
              # as in 26B131 (only read on GICv2/Pi, not on the ROCK's GICv3 path).
              phystokv=0xFFFFFE000A0D9AAC, phystokv_first=0x90FEBEC8, rtclock_intr=0xFFFFFE000A0ECB50,
              g_int_ctrl=0xFFFFFE000ACE9070, gicd_ptr=0xFFFFFE000ACE9098, gicc_ptr=0xFFFFFE000ACE90A0),
    csr_config=0xFFFFFE0007956858,
    csr_zero=0xFFFFFE000A88DA20,
    csr_zero_expect=0xB9085A9F,
    hw_crypt=0xFFFFFE00089C65A0,
    hw_crypt_calls=(("bl_enc_key", 0xFFFFFE000A6F9C24), ("bl_enc_cbc", 0xFFFFFE000A6F9844),
                    ("bl_dec_key", 0xFFFFFE000A6F9CB8), ("bl_dec_cbc", 0xFFFFFE000A6F99E4)),
    kext_hook=(0xFFFFFE000A4B5CC0, 0x940D20F1),
    boot_patches=(
        _patch("gicv2_sendipi", 0xFFFFFE0007FCA6F4, 0x35000242, 0xD503201F),
        _patch("gicv2_cancel", 0xFFFFFE0007FCB588, None, 0xD65F03C0),
        _patch("msi_typer", 0xFFFFFE0008ACA854, 0x36F80468, 0xD503201F),
        _patch("pcicap", 0xFFFFFE000955DE38, 0xB40002C9, 0x14000016),
        _patch("root_hash", 0xFFFFFE0009C04C40, 0xD503237F, 0x52800000, 0xD65F03C0),
        _patch("apfs_mount", 0xFFFFFE0009C0CB70, 0x360016C0, 0xD503201F),
        _patch("ignition", 0xFFFFFE000846727C, 0xD503237F, 0x52800040, 0xD65F03C0),
        _patch("cs_validate", 0xFFFFFE000A571424, 0x340003C0, 0x1400001E),
        _patch("entitlement", 0xFFFFFE000A80089C, 0x92800001, 0xD2A80001),
        _patch("shutdown", 0xFFFFFE000A82B20C, 0xD2958001, 0xD2A80001, 0xD503201F, 0xD503201F),
        _patch("bsd_secure_root", 0xFFFFFE000A4B5D10, 0x940D2649, 0xD503201F, kind="bl"),
        _patch("bsd_rootvp", 0xFFFFFE000A4B5F5C, 0x35004168, 0xD503201F),
        _patch("ks_secure_root", 0xFFFFFE00089CBCCC, 0xD503237F, 0x52800000, 0xD65F03C0),
        _patch("avp_late", 0xFFFFFE00089C6368, 0x90FF5200, skip=0xE4),
        _patch("xart_seed", 0xFFFFFE00089C6808, 0x52800022, 0x52800002),
        _patch("xart_seed_storage", 0xFFFFFE00089C689C, 0x52800022, 0x52800002),
        _patch("xart_seed_status", 0xFFFFFE00089C6930, 0x52800022, 0x52800002),
        _patch("xart_locker", 0xFFFFFE00089C69C4, 0x52800022, 0x52800002),
        _patch("xart_gated_key", 0xFFFFFE0008ACC200, 0x97FFFC78, 0xD503201F),
        _patch("xart_gated_load", 0xFFFFFE0008ACC218, 0x97FFFCD0, 0xD503201F),
        _patch("xart_gated_save", 0xFFFFFE0008ACC2B8, 0x97FFFD7D, 0xD503201F),
        _patch("image4", 0xFFFFFE000845E2CC, 0x94003509, 0xD503201F),
    ),
    gicv3_group0=((0xFFFFFE0007FCA12C, 0xD518C87F), (0xFFFFFE0007FCA14C, 0xD518CCC8)),
    reset_vector=(0xFFFFFE0009F08414, 0x92401DE0, 0x92781DE0),
    bootlogo_member="Firmware/all_flash/applelogo@2x~mac-USBc.im4p",
    bootlogo_sha256="0c927d549073f05c6f707b58bebbf5a5c0ee6f6c35b7a873d8f4a2968d80b52d",
    # FairPlayIOKit __TEXT_EXEC here spans 0x8c88c60..0x8e24f84: RO after the live kext support
    # functions and before the EL1 shim at 0x8d80000, RX after the shim up to the segment end.
    kext_ro=0xFFFFFE0008D29000, kext_ro_max=0x57000,
    kext_rx=0xFFFFFE0008DB5B90, kext_rx_max=0x6F000,
    kext_rw=0xFFFFFE000AD8E270, kext_rw_max=0x6000,
    fairplay_text=(0xFFFFFE0008C88C60, 0xFFFFFE0008E24F84),
    fairplay_data=(0xFFFFFE000AD88480, 0xFFFFFE000AD94598),
    # Entry from LC_UNIXTHREAD. The four data addresses come from the 26B131 ADRP+ADD/LDR sites that
    # load them (start.s +0x38000, arm_init/pmap +0x3b36c/+0x4320c), matched by masked instruction
    # sequences; every site of one object gave the same 26C62 target.
    # The Legacy instance grew from <= 0x2000 to 0x23a0 bytes; every 26B131 access of +0x1bf0 that
    # matches 26C62 code uses +0x21b0.
    mfb_cached_size=0x21B0, mfb_site=(0xFFFFFE00086D18EC, 0xB961B000),
    entry=0xFFFFFE0009F08480, reset_data=0xFFFFFE000789C000, boot_args_kva=0xFFFFFE00078B0C48,
    boot_pt=0xFFFFFE00078B4000, cpu_ttep=0xFFFFFE000793C000,
    uuid="7ac4bf2a6a3bda69d700f5070fc5f9a2",
)

# 27.3.1 ships 26C62's XNU (xnu-13432.61.2, same build stamp): the Mach-O differs only in LC_UUID and
# in the kext code-signature hashes inside __PRELINK_INFO, so every code and data site is 26C62's.
# The boot logo member is byte-identical too.
B26C91 = replace(B26C62, version="27.3.1", build="26C91", uuid="71b325ec7e98afa38720757ff29e5514")

BUILDS = {b.build: b for b in (B26B131, B26C62, B26C91)}
BY_VERSION = {b.version: b for b in BUILDS.values()}
DEFAULT = B26C62  # new images are built as macOS 27.3; 27.2.1 is the one verified on the board


def macho_entry(data: bytes) -> int | None:
    """The pc of LC_UNIXTHREAD (arm64 thread state), or None."""
    ncmds = struct.unpack_from("<I", data, 16)[0]
    offset = 32
    for _ in range(ncmds):
        cmd, size = struct.unpack_from("<II", data, offset)
        if cmd == 0x5:
            return struct.unpack_from("<Q", data, offset + 16 + 32 * 8)[0]
        offset += size
    return None


def macho_uuid(data: bytes) -> str | None:
    """LC_UUID as lowercase hex, or None."""
    ncmds = struct.unpack_from("<I", data, 16)[0]
    offset = 32
    for _ in range(min(ncmds, 4096)):
        cmd, size = struct.unpack_from("<II", data, offset)
        if cmd == 0x1B and size >= 24:
            return data[offset + 8:offset + 24].hex()
        if size < 8:
            return None
        offset += size
    return None


def resolve(name: str | None = None) -> KernelBuild:
    """Explicit name, else MALUM_BUILD, else the default build."""
    key = name or os.environ.get("MALUM_BUILD") or DEFAULT.build
    if key not in BUILDS:
        raise SystemExit(f"unknown kernel build {key!r}; supported: {', '.join(BUILDS)}")
    return BUILDS[key]


def segments(data: bytes) -> dict[str, tuple[int, int, int]]:
    if len(data) < 32 or struct.unpack_from("<I", data, 0)[0] != 0xFEEDFACF:
        raise ValueError("not a 64-bit little-endian Mach-O kernelcache")
    count = struct.unpack_from("<I", data, 16)[0]
    if count > 4096:
        raise ValueError("implausible Mach-O load command count")
    out, pos = {}, 32
    for _ in range(count):
        cmd, size = struct.unpack_from("<II", data, pos)
        if size < 8 or pos + size > len(data):
            raise ValueError("invalid Mach-O load command")
        if cmd == 0x19:
            name, vm, _fsize, fileoff, filesize = struct.unpack_from("<16s4Q", data, pos + 8)
            out[name.rstrip(b"\0").decode("latin1")] = (vm, fileoff, filesize)
        pos += size
    return out


def detect(data: bytes) -> KernelBuild:
    """Pick the build whose __TEXT_EXEC matches this kernelcache."""
    segs = segments(data)
    if "__TEXT_EXEC" not in segs:
        raise ValueError("kernelcache has no __TEXT_EXEC segment")
    text = segs["__TEXT_EXEC"]
    layout = [b for b in BUILDS.values() if text[1:] == (b.text_exec_off, b.text_exec_size)
              and segs.get("__TEXT", (None,))[0] == VIRT_BASE]
    if len(layout) == 1:
        return layout[0]
    if layout:
        uuid = macho_uuid(data)
        for build in layout:
            if build.uuid == uuid:
                return build
        raise ValueError(f"kernelcache LC_UUID {uuid} matches none of the builds with this layout: "
                         + ", ".join(f"{b.build} {b.uuid}" for b in layout))
    found = ", ".join(f"{b.build}: {text[1]:#x}/{text[2]:#x}" for b in BUILDS.values())
    raise ValueError(f"unsupported kernelcache layout (__TEXT_EXEC {text[1]:#x}/{text[2]:#x}); "
                     f"known builds: {found}")


def word(data: bytes, va: int) -> int:
    off = va - VIRT_BASE
    if off < 0 or off + 4 > len(data):
        raise ValueError(f"address {va:#x} is outside the kernelcache")
    return struct.unpack_from("<I", data, off)[0]


def verify(data: bytes, build: KernelBuild) -> list[str]:
    """Problems with a kernelcache against this build's pinned sites ([] = all good)."""
    problems = []
    try:
        segs = segments(data)
    except ValueError as exc:
        return [str(exc)]
    text = segs.get("__TEXT_EXEC")
    if not text or text[1:] != (build.text_exec_off, build.text_exec_size):
        problems.append(f"__TEXT_EXEC {text and (hex(text[1]), hex(text[2]))} != build's layout")
    if build.uuid and macho_uuid(data) != build.uuid:
        problems.append(f"LC_UUID {macho_uuid(data)} != {build.build}'s {build.uuid}")
    checks = [("fips", va, exp) for va, exp in build.fips]
    checks.append(("fairplay", *build.fairplay))
    s = build.shim
    checks += [("pe", s.pe, s.pe_orig), ("iar", s.iar, s.iar_orig), ("eoir", s.eoir, s.eoir_orig),
               ("irq", s.irq, s.irq_orig), ("csr_zero", build.csr_zero, build.csr_zero_expect),
               ("mfb_cached_size", *build.mfb_site)]
    for label, va, exp in checks:
        try:
            got = word(data, va)
        except ValueError as exc:
            problems.append(f"{label}: {exc}")
            continue
        if got != exp:
            problems.append(f"{label} at {va:#x}: {got:#010x} != {exp:#010x}")
        elif label == "fairplay" and struct.unpack_from("<I", data, va + 4 - VIRT_BASE)[0] != 0xA9017BFD:
            problems.append(f"FairPlay prologue at {va + 4:#x} changed")
    for patch in build.boot_patches:
        if patch.expect is None:
            continue
        try:
            got = word(data, patch.va)
        except ValueError as exc:
            problems.append(f"{patch.label}: {exc}")
            continue
        if patch.kind == "bl":
            if got >> 26 != 0b100101:
                problems.append(f"{patch.label} at {patch.va:#x}: {got:#010x} is not a BL")
        elif got != patch.expect:
            problems.append(f"{patch.label} at {patch.va:#x}: {got:#010x} != {patch.expect:#010x}")
    for va, orig in build.gicv3_group0:
        if word(data, va) != orig:
            problems.append(f"GICv3 Group 0 write at {va:#x} changed")
    va, orig, _new = build.reset_vector
    if word(data, va) != orig:
        problems.append(f"reset vector mask at {va:#x} changed")
    hook, insn = build.kext_hook
    got = word(data, hook)
    if got != insn:
        problems.append(f"bsd_init hook at {hook:#x}: {got:#010x} != {insn:#010x}")
    return problems


def read_build(path: Path) -> KernelBuild:
    return detect(Path(path).read_bytes())
