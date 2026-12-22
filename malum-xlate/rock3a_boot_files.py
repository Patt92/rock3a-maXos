#!/usr/bin/env python3
"""Render the ROCK 3A boot script (config/rock3a-boot.cmd) for one packed kernel image.

Writes boot.scr, boot.cmd, MLOGLAYOUT.JSON and a copy of the board DTB (rk3568-rock-3a.dtb, the name the
script loads) into the output directory.

Besides the file sizes the script needs where XNU keeps its kernel message buffer, so the next boot
after a watchdog reset can save it (MSGHDR.BIN, MSGBUF.BIN). XNU's `struct msgbuf` is statically
initialised in __DATA as {MSG_MAGIC 0x063061, size, bufx 0, bufr 0, bufc}; bufc is a chained fixup
whose low 30 bits are the target's offset from the kernelcache base. The flat kernel image is copied
to KC_PA unchanged (malum_pack.py), so a file offset is also the physical offset from KC_PA.

Usage: rock3a_boot_files.py --kc KC.img --kernel rock-boot.img --dtb downloads/rk3568-rock-3a.dtb --out DIR
"""
from __future__ import annotations

import argparse
import hashlib
import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import board_rock3a  # noqa: E402
import boot_scr  # noqa: E402

KC_PA = board_rock3a.KC_PA    # stage 1 copies the kernelcache flat to this address
KC_VA = 0xFFFFFE0007004000    # vma2 kernelcache base (first segment); VA - KC_VA == file offset
MSG_MAGIC = 0x063061
HDR_DUMP_LEN = 0x2000         # MSGHDR.BIN: two pages, the struct may straddle a page boundary
TEMPLATE = HERE.parent / "config" / "rock3a-boot.cmd"
DTB_NAME = "rk3568-rock-3a.dtb"  # the name config/rock3a-boot.cmd loads


def find_msgbuf(kc: bytes) -> dict:
    hits = []
    pat = struct.pack("<I", MSG_MAGIC)
    pos = kc.find(pat)
    while pos >= 0:
        if pos % 8 == 0 and pos + 24 <= len(kc):
            _, size, bufx, bufr, raw = struct.unpack_from("<IIIIQ", kc, pos)
            target = raw & 0x3FFFFFFF
            if (size and size & (size - 1) == 0 and 0x1000 <= size <= 0x100000 and bufx == bufr == 0
                    and raw >> 63 == 0 and target + size <= len(kc)):
                hits.append((pos, size, target))
        pos = kc.find(pat, pos + 1)
    if len(hits) != 1:
        raise ValueError(f"expected one static struct msgbuf in the kernelcache, found {len(hits)}")
    pos, size, target = hits[0]
    hdr_pa = KC_PA + pos
    buf_pa = KC_PA + target
    dump_pa = buf_pa & ~0xFFF
    dump_len = ((buf_pa + size + 0xFFF) & ~0xFFF) - dump_pa
    return {"struct_pa": hdr_pa, "struct_va": KC_VA + pos, "buf_pa": buf_pa, "buf_va": KC_VA + target,
            "size": size, "hdr_dump_pa": hdr_pa & ~0xFFF, "hdr_dump_len": HDR_DUMP_LEN, "buf_dump_pa": dump_pa, "buf_dump_len": dump_len}


def render(template: str, kernel_name: str, kernel_size: int, dtb_size: int, msgbuf: dict) -> str:
    if not kernel_name or "/" in kernel_name or " " in kernel_name:
        raise ValueError("kernel file name must be a plain FAT name")
    if msgbuf["struct_pa"] + 24 > msgbuf["hdr_dump_pa"] + HDR_DUMP_LEN:
        raise ValueError("struct msgbuf is outside its MSGHDR.BIN dump")
    for lo, hi in ((msgbuf["hdr_dump_pa"], msgbuf["hdr_dump_pa"] + HDR_DUMP_LEN),
                   (msgbuf["buf_dump_pa"], msgbuf["buf_dump_pa"] + msgbuf["buf_dump_len"])):
        if not (board_rock3a.PHYS_BASE <= lo and hi <= board_rock3a.FB_PA):
            raise ValueError(f"msgbuf dump {lo:#x}..{hi:#x} is outside XNU's kernel memory")
        if not board_rock3a.outside_uboot_reset_ram(lo, hi):
            raise ValueError(f"msgbuf dump {lo:#x}..{hi:#x} overlaps RAM that U-Boot writes on restart")
    values = {"@KERNEL_NAME@": kernel_name, "@KERNEL_HEX@": format(kernel_size, "x"),
              "@DTB_HEX@": format(dtb_size, "x"), "@MSGHDR_PA@": f"{msgbuf['hdr_dump_pa']:#x}",
              "@MSGBUF_PA@": f"{msgbuf['buf_dump_pa']:#x}", "@MSGBUF_HEX@": format(msgbuf["buf_dump_len"], "x")}
    for key, val in values.items():
        if key not in template:
            raise ValueError(f"template lacks {key}")
        template = template.replace(key, val)
    if "@" in template:
        raise ValueError("unrendered placeholder left in the boot script")
    return template


def layout(msgbuf: dict) -> dict:
    return {
        "mlog": {"pa": board_rock3a.MLOG_PA, "size": board_rock3a.MLOG_SIZE, "magic": board_rock3a.MLOG_MAGIC,
                 "cpu_off": board_rock3a.MLOG_CPU_OFF, "cpu_stride": board_rock3a.MLOG_CPU_STRIDE,
                 "ring_off": board_rock3a.MLOG_RING_OFF, "ring_size": board_rock3a.MLOG_RING_SIZE,
                 "uboot_stamp": list(board_rock3a.MLOG_UBOOT_STAMP), "cpus": board_rock3a.CPU_COUNT},
        "msgbuf": msgbuf,
        "panic": {"pa": board_rock3a.PANIC_PA, "size": board_rock3a.PANIC_SIZE},
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--kc", type=Path, required=True, help="kernelcache that malum_pack.py packed")
    ap.add_argument("--kernel", type=Path, required=True, help="packed image as it will be named on BOOT")
    ap.add_argument("--dtb", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    kc = a.kc.read_bytes()
    kernel = a.kernel.read_bytes()
    at = kernel.find(kc[:65536])
    if at < 0 or at % 64 or kernel[at:at + len(kc)] != kc:
        raise SystemExit("the kernelcache is not inside the packed kernel image")
    msgbuf = find_msgbuf(kc)
    text = render(TEMPLATE.read_text(), a.kernel.name, len(kernel), a.dtb.stat().st_size, msgbuf)
    a.out.mkdir(parents=True, exist_ok=True)
    (a.out / "boot.cmd").write_text(text)
    (a.out / "boot.scr").write_bytes(boot_scr.build(text.encode()))
    dtb = a.dtb.read_bytes()
    if (a.out / DTB_NAME).resolve() != a.dtb.resolve():
        (a.out / DTB_NAME).write_bytes(dtb)
    (a.out / "MLOGLAYOUT.JSON").write_text(json.dumps(layout(msgbuf), indent=1, sort_keys=True) + "\n")
    print(f"msgbuf: struct {msgbuf['struct_pa']:#x}, buffer {msgbuf['buf_pa']:#x} ({msgbuf['size']:#x} bytes)")
    print("boot.scr", hashlib.sha256((a.out / "boot.scr").read_bytes()).hexdigest())
    return 0


if __name__ == "__main__":
    sys.exit(main())
