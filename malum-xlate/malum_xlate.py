#!/usr/bin/env python3
"""Static 1-to-1 same-PC ARMv8.3-A arm64e -> ARMv8.2-A Cortex-A76 translator
for the Apple macOS 27.2.1 (26B131), 27.3 (26C62) and 27.3.1 (26C91) kernelcache.release.vma2 (little-endian ARM64, 16 KiB pages).

Security note (AGENTS.md §4):
  Cortex-A76 lacks ARMv8.3-A FEAT_PAuth. Rewriting PAC*/AUT*/XPAC* to NOP/RET/BR/BLR
  and bypassing the corecrypto FIPS __TEXT_EXEC HMAC check provides architectural execution
  compatibility on ARMv8.2-A silicon, NOT cryptographic pointer integrity.
"""
from __future__ import annotations

import argparse
import os
import struct
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kernel_builds as kb

VMA2_VIRT_BASE = kb.VIRT_BASE
_DEFAULT = kb.DEFAULT
# Default-build aliases (tests and callers that do not pass a build).
VMA2_TEXT_EXEC_OFF = _DEFAULT.text_exec_off
VMA2_TEXT_EXEC_SIZE = _DEFAULT.text_exec_size
CORECRYPTO_FIPS_PATCHES = _DEFAULT.fips
FAIRPLAY_START_VA, FAIRPLAY_START_ORIG = _DEFAULT.fairplay


def translate_insn(w: int) -> tuple[int, str | None]:
    """Translate a single 32-bit little-endian ARMv8.3-A/8.4-A/8.5-A opcode to ARMv8.2-A.

    Returns (new_word, category) where category is None if the instruction is unchanged.
    """
    top = (w >> 24) & 0xFF
    if top not in (0x9A, 0xD5, 0xD6, 0xD7, 0xDA):
        return w, None
    if w in (0xD65F0BFF, 0xD65F0FFF):  # RETAA / RETAB -> RET
        return 0xD65F03C0, "ret"
    if w in (0xD69F0BFF, 0xD69F0FFF):  # ERETAA / ERETAB -> ERET
        return 0xD69F03E0, "eret"
    if (w & 0xFFFFFC1F) in (0xD61F081F, 0xD61F0C1F) or (w & 0xFFFFFC00) in (0xD71F0800, 0xD71F0C00):
        rn = (w >> 5) & 31
        return 0xD61F0000 | (rn << 5), "br"  # BRAA/BRAB/BRAAZ/BRABZ -> BR Xn
    if (w & 0xFFFFFC1F) in (0xD63F081F, 0xD63F0C1F) or (w & 0xFFFFFC00) in (0xD73F0800, 0xD73F0C00):
        rn = (w >> 5) & 31
        return 0xD63F0000 | (rn << 5), "blr"  # BLRAA/BLRAB/BLRAAZ/BLRABZ -> BLR Xn
    if (w & 0xFFFFC000) == 0xDAC10000 or (w & 0xFFFFF800) == 0xDAC14000:
        return 0xD503201F, "nop"  # PAC*/AUT*/PACIZ*/AUTIZ*/XPACI/XPACD -> NOP
    if (w & 0xFFE0FC00) == 0x9AC03000:  # PACGA Xd, Xn, Xm -> MOV Xd, XZR
        return 0xAA1F03E0 | (w & 31), "pacga"
    if w == 0xD50330FF:  # SB -> ISB
        return 0xD5033FDF, "sb"
    if (w & 0xFFFFF000) == 0xD5088000 and ((w >> 8) & 0xF) not in (3, 7):
        return 0xD508831F, "sb"  # ARMv8.4 TLBIOS/TLBIRANGE -> ARMv8.2 TLBI VMALLE1IS
    # MSR DIT/SSBS/TCO, Xt and MSR DIT/TCO, #imm (imm in CRm). Must not match MSR SSBS, #imm
    # (native on Cortex-A76), XAFLAG (0xD500403F, rewrites NZCV) or MSR DAIFSet (0xD50340DF).
    if (w & 0xFFFFFFE0) in (0xD51B42A0, 0xD51B42C0, 0xD51B42E0) or (w & 0xFFFFF0FF) in (0xD503405F, 0xD503409F):
        return 0xD503201F, "sb"  # ARMv8.4/8.5 MSR DIT/SSBS/TCO -> NOP
    if (w & 0xFFFFFFE0) in (0xD53B42A0, 0xD53B42C0, 0xD53B42E0):
        return 0xAA1F03E0 | (w & 31), "sb"  # ARMv8.4/8.5 MRS Xt, DIT/SSBS/TCO -> MOV Xt, XZR
    return w, None


def translate_buffer(
    buf: bytearray,
    text_exec_off: int | None = None,
    text_exec_sz: int | None = None,
    apply_vma2_patches: bool = True,
    build: "kb.KernelBuild | None" = None,
) -> dict[str, int]:
    """Translate ARM64e instructions in-place across [text_exec_off, text_exec_off + text_exec_sz).

    Validates offset/size alignment and buffer bounds before mutating anything.
    """
    if build is None and (text_exec_off is None or text_exec_sz is None or apply_vma2_patches):
        try:
            build = kb.detect(bytes(buf))
        except ValueError:
            if text_exec_off is None or text_exec_sz is None:
                raise
    if text_exec_off is None:
        text_exec_off = (build or _DEFAULT).text_exec_off
    if text_exec_sz is None:
        text_exec_sz = (build or _DEFAULT).text_exec_size
    if text_exec_off < 0 or text_exec_sz < 0:
        raise ValueError("text_exec offset and size must be non-negative")
    if (text_exec_off & 3) != 0 or (text_exec_sz & 3) != 0:
        raise ValueError("text_exec offset and size must be 4-byte aligned")
    if text_exec_off + text_exec_sz > len(buf):
        raise ValueError(
            f"text_exec range [0x{text_exec_off:x}, 0x{text_exec_off + text_exec_sz:x}) "
            f"exceeds buffer length 0x{len(buf):x}"
        )

    counts = {"ret": 0, "eret": 0, "br": 0, "blr": 0, "nop": 0, "pacga": 0, "sb": 0, "fips": 0, "fairplay": 0}
    view = memoryview(buf)[text_exec_off : text_exec_off + text_exec_sz].cast("I")
    try:
        for i in range(len(view)):
            new_w, kind = translate_insn(view[i])
            if kind is not None:
                view[i] = new_w
                counts[kind] += 1
    finally:
        view.release()

    if apply_vma2_patches:
        if build is None:
            raise ValueError("cannot identify the kernelcache build; pass build= or --build")
        for va, exp in build.fips:
            off_p = va - VMA2_VIRT_BASE
            if not 0 <= off_p <= len(buf) - 4:
                raise ValueError(f"FIPS site {va:#x} is outside the kernelcache")
            got = struct.unpack_from("<I", buf, off_p)[0]
            if got != exp:
                raise ValueError(f"FIPS site {va:#x}: {got:#010x} != {exp:#010x} (wrong build?)")
            struct.pack_into("<I", buf, off_p, 0xD503201F)
            counts["fips"] += 1

        va, exp = build.fairplay
        fp_off = va - VMA2_VIRT_BASE
        if not 0 <= fp_off <= len(buf) - 8:
            raise ValueError(f"FairPlay site {va:#x} is outside the kernelcache")
        got = struct.unpack_from("<I", buf, fp_off)[0]
        if got != exp or struct.unpack_from("<I", buf, fp_off + 4)[0] != 0xA9017BFD:
            raise ValueError(f"FairPlay site {va:#x}: unexpected prologue (wrong build?)")
        struct.pack_into("<II", buf, fp_off, 0x52800000, 0xD65F03C0)  # mov w0, #0; ret
        counts["fairplay"] += 1

    return counts


def main() -> None:
    work = Path(os.environ.get("MALUM_WORK_DIR", "build/work"))
    ap = argparse.ArgumentParser(description="Static ARM64e -> ARMv8.2-A translator for macOS 27.2.1 vma2")
    ap.add_argument("--in", dest="in_img", type=Path, default=work / "vma2_raw.img")
    ap.add_argument("--out", dest="out_img", type=Path, default=work / "vma2_arm64.img")
    ap.add_argument("--build", choices=sorted(kb.BUILDS), default=os.environ.get("MALUM_BUILD"),
                    help="vma2 kernelcache build (default: detect from --in)")
    ap.add_argument("--text-exec-off", type=lambda s: int(s, 0), default=None,
                    help="override the build's __TEXT_EXEC file offset")
    ap.add_argument("--text-exec-size", type=lambda s: int(s, 0), default=None,
                    help="override the build's __TEXT_EXEC size")
    ap.add_argument("--no-vma2-patches", action="store_true", help="Skip corecrypto FIPS and FairPlayIOKit patches")
    args = ap.parse_args()

    if not args.in_img.is_file():
        raise SystemExit(f"Input image not found: {args.in_img}")

    t0 = time.time()
    buf = bytearray(args.in_img.read_bytes())
    build = kb.BUILDS[args.build] if args.build else None
    if build is None and (not args.no_vma2_patches or args.text_exec_off is None or args.text_exec_size is None):
        build = kb.detect(bytes(buf))
    counts = translate_buffer(buf, args.text_exec_off, args.text_exec_size, not args.no_vma2_patches, build)

    args.out_img.parent.mkdir(parents=True, exist_ok=True)
    tmp_out = args.out_img.with_suffix(args.out_img.suffix + ".tmp")
    tmp_out.write_bytes(buf)
    os.replace(tmp_out, args.out_img)

    tot = sum(counts[k] for k in ("ret", "eret", "br", "blr", "nop", "pacga", "sb"))
    print(f"Translated {args.out_img} ({len(buf):,} B) in {time.time() - t0:.2f}s — {tot:,} instructions rewritten 1:1:")
    print(
        f"  RET={counts['ret']:,} ERET={counts['eret']:,} BR={counts['br']:,} BLR={counts['blr']:,} "
        f"NOP(PAC/AUT/XPAC)={counts['nop']:,} PACGA={counts['pacga']:,} SB/TLBI/SYS={counts['sb']:,} "
        f"FIPS={counts['fips']} FairPlay={counts['fairplay']} build={build.build if build else 'custom range'}"
    )


if __name__ == "__main__":
    main()
