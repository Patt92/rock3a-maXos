#!/usr/bin/env python3
"""Decode the ROCK 3A RAM boot log saved by boot.scr after a watchdog or PSCI reset.

Input folder: PANIC.BIN (XNU's embedded panic region), MSGHDR.BIN + MSGBUF.BIN (XNU's kernel
message buffer), MLOG.BIN (stage 1, EL2 and kext text per CPU), each optional, and MLOGLAYOUT.JSON
from the build. Writes PANIC.TXT, MSGBUF.TXT and MLOG.TXT next to them and prints a summary. Reads only; never touches the SSD itself.

Usage: rock3a-mlog-read.py FOLDER
"""
from __future__ import annotations

import json
import re
import struct
import sys
from pathlib import Path

# Must match malum-xlate/rock3a_mlog.h and board_rock3a.py (tests/test_rock3a_mlog.py checks it).
DEFAULT_LAYOUT = {
    "mlog": {"pa": 0x01800000, "size": 0x41000, "magic": 0x31524448474F4C4D, "cpu_off": 0x40, "cpu_stride": 0x40,
             "ring_off": 0x1000, "ring_size": 0x10000, "uboot_stamp": [0x4D4C4F47, 0xB2B3B0B8], "cpus": 4},
}
TICKS = 24_000_000
MSG_MAGIC = 0x063061


def load_layout(path: Path) -> dict:
    lay = json.loads(path.read_text())
    # The RAM address moved (0x30000000 before the 1 GiB layout shift); the file format did not.
    fmt = {k: v for k, v in DEFAULT_LAYOUT["mlog"].items() if k != "pa"}
    if not isinstance(lay.get("mlog"), dict) or {k: v for k, v in lay["mlog"].items() if k != "pa"} != fmt:
        raise ValueError("MLOGLAYOUT.JSON belongs to a different log format")
    return lay


def decode_mlog(img: bytes, layout: dict) -> dict:
    m = layout["mlog"]
    if len(img) != m["size"]:
        raise ValueError(f"MLOG.BIN has {len(img)} bytes, expected {m['size']}")
    rep = {"stage1": struct.unpack_from("<Q", img, 0)[0] == m["magic"],
           "stamp": list(struct.unpack_from("<II", img, 0x10)) == m["uboot_stamp"], "cpus": []}
    for cpu in range(m["cpus"]):
        hdr = m["cpu_off"] + cpu * m["cpu_stride"]
        total, traps, last, esr, elr = struct.unpack_from("<IIQQQ", img, hdr)
        _midline, kext_calls, far = struct.unpack_from("<IIQ", img, hdr + 0x20)
        ring = img[m["ring_off"] + cpu * m["ring_size"]:m["ring_off"] + (cpu + 1) * m["ring_size"]]
        size = m["ring_size"]
        if total <= size:
            raw = ring[:total]
        else:
            start = total % size
            raw = ring[start:] + ring[:start]
        rep["cpus"].append({"cpu": cpu, "bytes": total, "wrapped": total > size,
                            "text": raw.decode("utf-8", "replace"), "traps": traps,
                            "last_trap_s": last / TICKS if traps else None, "last_esr": esr, "last_elr": elr,
                            "last_far": far, "kext_calls": kext_calls})
    return rep


def decode_msgbuf(hdr_dump: bytes, buf_dump: bytes, layout: dict) -> tuple[str, dict]:
    mb = layout["msgbuf"]
    off = mb["struct_pa"] - mb["hdr_dump_pa"]
    if off < 0 or off + 24 > len(hdr_dump):
        raise ValueError("MSGHDR.BIN does not hold struct msgbuf")
    magic, size, bufx, bufr, bufc = struct.unpack_from("<IIIIQ", hdr_dump, off)
    info = {"magic_ok": magic == MSG_MAGIC, "size": size, "bufx": bufx, "bufr": bufr, "bufc": bufc, "note": ""}
    if magic != MSG_MAGIC:
        info["note"] = "struct msgbuf magic missing: memory not retained or overwritten"
        return "", info
    if bufc != mb["buf_va"] or size != mb["size"]:
        info["note"] = (f"XNU moved the buffer to {bufc:#x} (size {size:#x}); only the static buffer was saved, "
                        "it shows the text up to the move")
        bufx = 0
        size = mb["size"]
    start = mb["buf_pa"] - mb["buf_dump_pa"]
    data = buf_dump[start:start + size]
    if len(data) != size:
        raise ValueError("MSGBUF.BIN is shorter than the message buffer")
    if bufx >= size:
        info["note"] = "write index out of range"
        bufx = 0
    # A buffer that never wrapped ends in NULs. Then its own order is right even when the reset
    # dropped the cache line holding a newer bufx (seen on hardware, 2026-12-20).
    ordered = data if data[-1] == 0 else data[bufx:] + data[:bufx]
    # Runs of NUL between written text are 64-byte cache lines a reset dropped before write-back.
    gaps, run = 0, 0
    body = ordered.strip(b"\0")
    for byte in body:
        run = run + 1 if byte == 0 else 0
        gaps += run == 64
    if gaps:
        lost = f"{gaps} Lücke(n) durch verlorene 64-Byte-Cachezeilen (als [...] markiert)"
        info["note"] = f"{info['note']}; {lost}" if info["note"] else lost
    text = re.sub(rb"\0{64,}", b"[...]", body).replace(b"\0", b"").decode("utf-8", "replace")
    return text, info


PANIC_MAGIC = 0x46554E4B  # "FUNK", osfmk/kern/debug.h EMBEDDED_PANIC_MAGIC


def decode_panic(img: bytes) -> tuple[str, str]:
    """XNU's embedded panic region (struct embedded_panic_header, packed)."""
    if len(img) < 44:
        raise ValueError("PANIC.BIN is shorter than the panic header")
    magic, = struct.unpack_from("<I", img, 0)
    if magic != PANIC_MAGIC:
        return "", "kein Panic in diesem Lauf aufgezeichnet" if not any(img) else f"unbekannte Kennung {magic:#x}"
    log_off, log_len = struct.unpack_from("<II", img, 20)
    other_off, other_len = struct.unpack_from("<II", img, 36)
    if log_len == 0 and 0 < log_off < len(img) and any(img[log_off:]):
        # XNU fills in the lengths only when it finishes the log; a reset during the panic (the
        # ApplePSCI fallback) leaves text behind a zero length. Show its printable runs.
        start = log_off + next(i for i, b in enumerate(img[log_off:]) if b)
        end = img.find(bytes(64), start)
        runs = re.findall(rb"[\x20-\x7e\t\n]{8,}", img[start:end if end >= 0 else len(img)])
        return b"\n".join(runs).decode("ascii"), "Panic-Log ohne Längenangabe (Neustart vor Abschluss), Rohtext gezeigt"
    parts = []
    for off, n in ((log_off, log_len), (other_off, other_len)):
        if n and 0 < off <= len(img) and off + n <= len(img):
            parts.append(img[off:off + n])
        elif n:
            return img.replace(b"\0", b"").decode("utf-8", "replace"), "Header-Längen ungültig, Rohtext gezeigt"
    return b"\n".join(parts).replace(b"\0", b"").decode("utf-8", "replace"), ""


def summary(rep: dict) -> list[str]:
    out = [f"U-Boot-Stempel erhalten: {'ja' if rep['stamp'] else 'NEIN (RAM nicht erhalten?)'}",
           f"Stage 1 gestartet: {'ja' if rep['stage1'] else 'nein'}"]
    for c in rep["cpus"]:
        last = f", letzter EL2-Eintritt bei {c['last_trap_s']:.3f} s ESR={c['last_esr']:#x} ELR={c['last_elr']:#x}" \
            if c["traps"] else ""
        out.append(f"CPU {c['cpu']}: {c['bytes']} Byte Text{' (Ring übergelaufen)' if c['wrapped'] else ''}, "
                   f"{c['traps']} EL2-Traps, {c['kext_calls']} Kext-Zeilenstücke{last}")
    return out


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__)
        return 2
    folder = Path(argv[1])
    lay = load_layout(folder / "MLOGLAYOUT.JSON") if (folder / "MLOGLAYOUT.JSON").is_file() else DEFAULT_LAYOUT
    found = False
    if (folder / "PANIC.BIN").is_file():
        found = True
        text, note = decode_panic((folder / "PANIC.BIN").read_bytes())
        (folder / "PANIC.TXT").write_text(text)
        print(f"XNU-Panic: {len(text)} Zeichen{', ' + note if note else ''}")
        for ln in text.strip().splitlines()[:6]:
            print("  " + ln)
    if "msgbuf" in lay and (folder / "MSGHDR.BIN").is_file() and (folder / "MSGBUF.BIN").is_file():
        found = True
        text, info = decode_msgbuf((folder / "MSGHDR.BIN").read_bytes(), (folder / "MSGBUF.BIN").read_bytes(), lay)
        (folder / "MSGBUF.TXT").write_text(text)
        print(f"XNU-Kernelpuffer: {len(text)} Zeichen{', ' + info['note'] if info['note'] else ''}")
        for ln in text.rstrip().splitlines()[-4:]:
            print("  " + ln)
    mlog = folder / "MLOG.BIN"
    if mlog.is_file():
        found = True
        rep = decode_mlog(mlog.read_bytes(), lay)
        lines = summary(rep)
        body = []
        for c in rep["cpus"]:
            if c["text"]:
                body += [f"===== CPU {c['cpu']} =====", c["text"].rstrip("\n"), ""]
        (folder / "MLOG.TXT").write_text("\n".join(lines + [""] + body) + "\n")
        print("\n".join(lines))
        display = [ln for c in rep['cpus'] for ln in c['text'].splitlines()
                   if '[ROCK3A-DISPLAY]' in ln or '[ROCK3A-GUI]' in ln]
        if display:
            print('HDMI / IOKit:')
            print('\n'.join('  ' + ln[:240] for ln in sorted(display)[:8]))
        tail = [ln for c in rep["cpus"] for ln in c["text"].splitlines()[-3:]]
        if tail:
            print("Letzte Zeilen je CPU:")
            print("\n".join("  " + ln for ln in tail))
    if not found:
        print("Keine RAM-Abzüge im Ordner: es gab keinen Neustart nach Malum, oder U-Boot konnte nicht schreiben.")
        return 1
    print(f"Klartexte in {folder}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
