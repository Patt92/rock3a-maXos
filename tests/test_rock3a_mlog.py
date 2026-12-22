"""ROCK 3A RAM boot log: boot script paths, stage-1/EL2 constants and the host reader."""
import json
import runpy
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "malum-xlate"))
import board_rock3a  # noqa: E402
import rock3a_boot_files as bf  # noqa: E402

LOGFIX = runpy.run_path(str(ROOT / "scripts/rock3a-logfix.py"))
READER = runpy.run_path(str(ROOT / "scripts/rock3a-mlog-read.py"))

# The 27.2.1 message buffer after the 1 GiB layout shift: PAs moved down, VAs unchanged.
MSGBUF = {"struct_pa": 0x06B86FF8, "struct_va": 0xFFFFFE000AB86FF8, "buf_pa": 0x06C0942C,
          "buf_va": 0xFFFFFE000AC0942C, "size": 0x20000, "hdr_dump_pa": 0x06B86000, "hdr_dump_len": 0x2000,
          "buf_dump_pa": 0x06C09000, "buf_dump_len": 0x21000}

# Bash stand-ins for the U-Boot commands the script uses. Memory is a sparse word map.
STUBS = r'''
declare -A MEM
for kv in $PRESET; do MEM[${kv%=*}]=${kv#*=}; done
setenv() { printf -v "$1" '%s' "$2"; }
part() { malum_root=ABC; }
load() {
    case $4 in
        /R3ID.TXT) filesize=$length;;
        /malum_mlog.img) filesize=4e693c0;;
        /rk3568-rock-3a.dtb) filesize=1ea60;;
        /R3LOG/U4BOOTI.TXT) [[ " $FILES " == *" ${4##*/} "* ]] || return 1; filesize=20;;
        *) exit 20;;
    esac
}
fatwrite() { local n=${4#/R3LOG/}; [ "$n" = "$4" ] && n=ROOT:${4#/}; echo "write $n $3 $5"; [[ " $READONLY " != *" $n "* ]]; }
fdt() { return 0; }
mw.l() {
    local n=$(( 16#${3:-1} )) a=$(( $1 ))
    echo "mw $1 $2 ${3:-1}"
    for ((i = 0; i < n && i < 8; i++)); do MEM[$(printf '0x%x' $((a + 4 * i)))]=$(( $2 )); done
}
itest.l() {
    local v=${MEM[$(printf '0x%x' $(( ${1#\*} )))]:-0}
    [ "$1" = '*0xfe600008' ] && v=$CCVR
    case $2 in
        -eq) (( v == $3 ));; -ge) (( v >= $3 ));; *) exit 21;;
    esac
}
sleep() { echo "sleep $1"; }
poweroff() { echo poweroff; [ -n "$NOOFF" ] && return 1; exit 0; }
booti() { echo handoff; return 1; }
'''


def run(token: bytes, preset: str = "", ccvr: int = 0x7E91C9FF, nooff: str = "", files: str = "",
        readonly: str = "") -> list[str]:
    cmd = bf.render(bf.TEMPLATE.read_text(), "malum_mlog.img", 0x4E693C0, 0x1EA60, MSGBUF)
    r = subprocess.run(["/bin/bash", "-c", STUBS + cmd], capture_output=True, text=True, timeout=5,
                       env={"length": format(len(token), "x"), "PRESET": preset, "CCVR": str(ccvr),
                            "NOOFF": nooff, "FILES": files, "READONLY": readonly})
    return r.stdout.splitlines()


STAMP = "0x1800010=0x4d4c4f47 0x1800014=0xb2b3b0b8"


AFTER = "U4BOOTI.TXT"  # Malum ran in this run: the next start saves the log


class TestBootScriptPaths(unittest.TestCase):
    def test_first_start_prepares_log_and_arms_watchdog_last(self):
        out = run(LOGFIX["NEW"])
        self.assertNotIn("poweroff", out)
        self.assertFalse([x for x in out if "MLOG.BIN" in x or "MSG" in x])
        tail = out[out.index("write U4BOOTI.TXT 0x09000000 20"):]
        self.assertEqual(tail, [
            "write U4BOOTI.TXT 0x09000000 20",
            "mw 0x1800000 0 10400", "mw 0x1800010 0x4d4c4f47 1", "mw 0x1800014 0xb2b3b0b8 1",
            "mw 0xfe600004 0xff 1", "mw 0xfe600000 0x3 1", "mw 0xfe60000c 0x76 1", "sleep 1",
            "write U0WDT24.TXT 0x09000000 20", "R3: entering Project Malum", "handoff",
            "write U5RETURN.TXT 0x09000000 20", "R3: booti returned to the script"])

    def test_restart_after_malum_saves_xnu_buffer_first_and_stops(self):
        out = run(LOGFIX["NEW"], STAMP, files=AFTER)
        writes = [x for x in out if x.startswith("write ")]
        self.assertEqual(writes, ["write U1START.TXT 0x09000000 20", "write U6REBOOT.TXT 0x09000000 20",
                                  "write U7RAMOK.TXT 0x09000000 20", "write PANIC.BIN 0x8300000 20000",
                                  "write MSGBUF.BIN 0x6c09000 21000", "write MSGHDR.BIN 0x6b86000 2000",
                                  "write MLOG.BIN 0x1800000 41000"])
        self.assertIn("mw 0x1800010 0 2", out)
        # The NVMe driver sends no Flush: the wait must sit between the last write and poweroff.
        self.assertEqual(out[-2:], ["sleep 20", "poweroff"])
        self.assertNotIn("handoff", out)

    def test_failed_save_leaves_a_marker_and_continues(self):
        out = run(LOGFIX["NEW"], STAMP, files=AFTER, readonly="PANIC.BIN MSGBUF.BIN MLOG.BIN")
        writes = [x for x in out if x.startswith("write ")]
        self.assertEqual(writes[3:], ["write PANIC.BIN 0x8300000 20000", "write E0PANIC.TXT 0x09000000 20",
                                      "write MSGBUF.BIN 0x6c09000 21000", "write E1MSGBUF.TXT 0x09000000 20",
                                      "write MSGHDR.BIN 0x6b86000 2000", "write MLOG.BIN 0x1800000 41000",
                                      "write E3MLOG.TXT 0x09000000 20"])
        self.assertEqual(out[-1], "poweroff")

    def test_restart_after_malum_without_stamp_still_saves(self):
        out = run(LOGFIX["NEW"], files=AFTER)
        self.assertNotIn("write U7RAMOK.TXT 0x09000000 20", out)
        self.assertIn("write MLOG.BIN 0x1800000 41000", out)
        self.assertEqual(out[-1], "poweroff")

    def test_restart_without_poweroff_idles(self):
        out = run(LOGFIX["NEW"], STAMP, nooff="1", files=AFTER)
        # The marker must reach the SSD before the idle: written, then the flush wait.
        self.assertEqual(out[-5:], ["poweroff", "R3: poweroff unavailable, idling", "write E4POWOFF.TXT 0x09000000 20",
                                    "sleep 20", "sleep 86400"])
        self.assertNotIn("handoff", out)

    def test_stamp_alone_does_not_save(self):
        out = run(LOGFIX["NEW"], STAMP)
        self.assertIn("handoff", out)
        self.assertFalse([x for x in out if "MLOG.BIN" in x])

    def test_without_token_no_log_no_watchdog(self):
        out = run(LOGFIX["OLD"], STAMP, files=AFTER)
        self.assertIn("handoff", out)
        self.assertFalse([x for x in out if x.startswith(("mw ", "write ", "sleep"))])

    def test_watchdog_classification(self):
        self.assertIn("write U0WDTOFF.TXT 0x09000000 20", run(LOGFIX["NEW"], ccvr=0x7FFFFFFF))
        self.assertIn("write U0WDTFST.TXT 0x09000000 20", run(LOGFIX["NEW"], ccvr=0x7A0A1EFF))


class TestLayout(unittest.TestCase):
    def test_c_header_matches_python(self):
        text = (ROOT / "malum-xlate/rock3a_mlog.h").read_text()
        defs = {}
        for line in text.splitlines():
            parts = line.split()
            if len(parts) >= 3 and parts[0] == "#define":
                defs[parts[1]] = int(parts[2].rstrip("ULu"), 0)
        b = board_rock3a
        self.assertEqual((defs["MLOG_PA"], defs["MLOG_SIZE"], defs["MLOG_MAGIC"]), (b.MLOG_PA, b.MLOG_SIZE, b.MLOG_MAGIC))
        self.assertEqual((defs["MLOG_CPU_OFF"], defs["MLOG_CPU_STRIDE"], defs["MLOG_RING_OFF"], defs["MLOG_RING_SIZE"]),
                         (b.MLOG_CPU_OFF, b.MLOG_CPU_STRIDE, b.MLOG_RING_OFF, b.MLOG_RING_SIZE))
        self.assertEqual(defs["MLOG_CPUS"], b.CPU_COUNT)
        self.assertEqual([defs["MLOG_UBOOT_STAMP_LO"], defs["MLOG_UBOOT_STAMP_HI"]], list(b.MLOG_UBOOT_STAMP))
        self.assertEqual(struct.pack("<Q", b.MLOG_MAGIC), b"MLOGHDR1")
        self.assertEqual(b.MLOG_RING_OFF + b.CPU_COUNT * b.MLOG_RING_SIZE, b.MLOG_SIZE)
        self.assertEqual(READER["DEFAULT_LAYOUT"]["mlog"], bf.layout(MSGBUF)["mlog"])
        self.assertLessEqual(b.MLOG_CPU_OFF + b.CPU_COUNT * b.MLOG_CPU_STRIDE, b.MLOG_RING_OFF)

    def test_log_is_outside_everything_else(self):
        b = board_rock3a
        self.assertLessEqual(b.MLOG_PA + b.MLOG_SIZE, b.SCRATCH_PA)
        # Above the firmware FDT (boot.scr malum_fdt, at most FDT_MAX), outside XNU RAM and outside
        # everything SPL, U-Boot and the save phase write before MLOG.BIN is saved.
        self.assertGreaterEqual(b.MLOG_PA, b.FDT_PA + b.FDT_MAX)
        self.assertLessEqual(b.MLOG_PA + b.MLOG_SIZE, b.PHYS_BASE)
        self.assertTrue(b.outside_uboot_reset_ram(b.MLOG_PA, b.MLOG_PA + b.MLOG_SIZE))
        self.assertTrue(b.outside_uboot_reset_ram(b.PANIC_PA, b.PANIC_PA + b.PANIC_SIZE))
        text = (ROOT / "config/rock3a-boot.cmd").read_text()
        self.assertIn(f"mw.l {b.MLOG_PA:#x} 0 {b.MLOG_SIZE // 4:x}", text)
        self.assertIn(f"{b.MLOG_PA:#x} /R3LOG/MLOG.BIN {b.MLOG_SIZE:x}", text)
        self.assertIn(f"itest.l *{b.MLOG_PA + 0x10:#x} -eq {b.MLOG_UBOOT_STAMP[0]:#x}", text)
        self.assertIn(f"itest.l *{b.MLOG_PA + 0x14:#x} -eq {b.MLOG_UBOOT_STAMP[1]:#x}", text)
        self.assertNotRegex(text, r"[<>]")
        # Every run file goes to the fresh R3LOG directory, never the root (U-Boot cannot grow it).
        writes = [ln.split()[4] for ln in text.splitlines() if ln.strip().startswith(("fatwrite", "if fatwrite"))
                  for ln in [ln.strip().removeprefix("if ")]]
        self.assertTrue(writes and all(w.startswith("/R3LOG/") for w in writes), writes)  # no shell-style operators U-Boot's hush might misparse

    def test_stage1_puts_logs_every_byte_but_cr(self):
        asm = board_rock3a.stage1_puts_asm()
        self.assertIn(f"={board_rock3a.MLOG_PA + board_rock3a.MLOG_CPU_OFF:#x}", asm)
        self.assertIn(f"#{board_rock3a.MLOG_RING_SIZE - 1:#x}", asm)
        self.assertIn("cmp     w1, #13", asm)
        self.assertNotIn("x4", asm)
        self.assertNotIn("x17", asm)
        self.assertIn(f"={board_rock3a.MLOG_MAGIC:#x}", board_rock3a.stage1_mlog_init_asm())


def fake_kc() -> bytes:
    kc = bytearray(0x50000)
    struct.pack_into("<IIIIQ", kc, 0x10FF8, 0x063061, 0x20000, 0, 0, (2 << 51) | 0x2042C)
    struct.pack_into("<IIIIQ", kc, 0x30000, 0x063061, 0x123, 0, 0, 0)  # wrong size: ignored
    return bytes(kc)


class TestMsgbufLocate(unittest.TestCase):
    def test_finds_static_msgbuf(self):
        m = bf.find_msgbuf(fake_kc())
        self.assertEqual((m["struct_pa"], m["buf_pa"], m["size"]), (bf.KC_PA + 0x10FF8, bf.KC_PA + 0x2042C, 0x20000))
        self.assertEqual((m["buf_dump_pa"], m["buf_dump_len"]), (bf.KC_PA + 0x20000, 0x21000))

    def test_rejects_missing_or_ambiguous(self):
        with self.assertRaises(ValueError):
            bf.find_msgbuf(bytes(0x1000))
        kc = bytearray(fake_kc())
        kc[0x40000:0x40018] = kc[0x10FF8:0x11010]
        with self.assertRaises(ValueError):
            bf.find_msgbuf(bytes(kc))

    def test_render_refuses_leftovers_and_bad_names(self):
        with self.assertRaises(ValueError):
            bf.render(bf.TEMPLATE.read_text() + "@X@", "k.img", 1, 1, MSGBUF)
        with self.assertRaises(ValueError):
            bf.render(bf.TEMPLATE.read_text(), "dir/k.img", 1, 1, MSGBUF)
        for bad in (0x01800000, 0x03C00000):  # below XNU RAM; SPL/U-Boot stack on restart
            with self.subTest(buf_dump_pa=bad), self.assertRaises(ValueError):
                bf.render(bf.TEMPLATE.read_text(), "k.img", 1, 1, dict(MSGBUF, buf_dump_pa=bad))


def make_mlog(cpu_text: dict[int, bytes], traps: dict[int, tuple] | None = None, wrap: int = 0) -> bytes:
    b = board_rock3a
    img = bytearray(b.MLOG_SIZE)
    struct.pack_into("<Q", img, 0, b.MLOG_MAGIC)
    struct.pack_into("<II", img, 0x10, *b.MLOG_UBOOT_STAMP)
    for cpu, text in cpu_text.items():
        hdr = b.MLOG_CPU_OFF + cpu * b.MLOG_CPU_STRIDE
        total = len(text) + wrap
        struct.pack_into("<I", img, hdr, total)
        ring = b.MLOG_RING_OFF + cpu * b.MLOG_RING_SIZE
        for i, ch in enumerate(text):
            img[ring + ((i + wrap) % b.MLOG_RING_SIZE)] = ch
        if traps and cpu in traps:
            struct.pack_into("<IQQQ", img, hdr + 4, *traps[cpu][:4])
            struct.pack_into("<IIQ", img, hdr + 0x20, 0, traps[cpu][4], traps[cpu][5])
    return bytes(img)


class TestReader(unittest.TestCase):
    def test_decodes_rings_and_headers(self):
        traps = {0: (7, 24_000_000 * 12, 0x5A000000, 0xFFFFFE0009ED0480, 3, 0)}
        img = make_mlog({0: b"stage1\n[00001.000000 c0] EL2 online\n", 1: b"[00002.5 c1] smp\n"}, traps)
        rep = READER["decode_mlog"](img, READER["DEFAULT_LAYOUT"])
        self.assertTrue(rep["stamp"] and rep["stage1"])
        self.assertEqual(rep["cpus"][0]["text"], "stage1\n[00001.000000 c0] EL2 online\n")
        self.assertEqual(rep["cpus"][0]["traps"], 7)
        self.assertAlmostEqual(rep["cpus"][0]["last_trap_s"], 12.0)
        self.assertEqual(rep["cpus"][0]["kext_calls"], 3)
        self.assertEqual(rep["cpus"][1]["text"], "[00002.5 c1] smp\n")
        self.assertFalse(rep["cpus"][0]["wrapped"])

    def test_wrapped_ring_is_unrolled(self):
        size = board_rock3a.MLOG_RING_SIZE
        text = bytes((0x41 + i % 26) for i in range(size + 100))
        img = make_mlog({0: text[-size:]}, wrap=100)
        rep = READER["decode_mlog"](img, READER["DEFAULT_LAYOUT"])
        self.assertTrue(rep["cpus"][0]["wrapped"])
        self.assertEqual(rep["cpus"][0]["text"], text[-size:].decode())

    def test_absent_stage1_and_stamp_are_reported(self):
        rep = READER["decode_mlog"](bytes(board_rock3a.MLOG_SIZE), READER["DEFAULT_LAYOUT"])
        self.assertFalse(rep["stamp"] or rep["stage1"])

    def test_msgbuf_unrolls_from_write_index(self):
        lay = {"msgbuf": MSGBUF}
        hdr = bytearray(0x2000)
        struct.pack_into("<IIIIQ", hdr, 0xFF8, 0x063061, 0x20000, 5, 0, MSGBUF["buf_va"])
        buf = bytearray(0x21000)
        off = MSGBUF["buf_pa"] - MSGBUF["buf_dump_pa"]
        buf[off:off + 5] = b"world"
        buf[off + 5:off + 0x20000] = b"\0" * (0x20000 - 11) + b"hello "
        text, info = READER["decode_msgbuf"](bytes(hdr), bytes(buf), lay)
        self.assertTrue(text.endswith("hello world"))
        self.assertEqual(info["bufx"], 5)
        struct.pack_into("<Q", hdr, 0xFF8 + 16, 0xFFFFFE0011111111)
        text, info = READER["decode_msgbuf"](bytes(hdr), bytes(buf), lay)
        self.assertIn("moved", info["note"])

    def test_unwrapped_buffer_with_stale_index_and_lost_lines(self):
        # Shape of the 2026-12-20 capture: bufx in DRAM lags the text, one cache line is missing.
        lay = {"msgbuf": MSGBUF}
        hdr = bytearray(0x2000)
        struct.pack_into("<IIIIQ", hdr, 0xFF8, 0x063061, 0x20000, 8, 0, MSGBUF["buf_va"])
        buf = bytearray(0x21000)
        off = MSGBUF["buf_pa"] - MSGBUF["buf_dump_pa"]
        buf[off:off + 8] = b"line one"
        buf[off + 8 + 64:off + 8 + 64 + 9] = b"panic two"
        text, info = READER["decode_msgbuf"](bytes(hdr), bytes(buf), lay)
        self.assertEqual(text, "line one[...]panic two")
        self.assertIn("1 Lücke", info["note"])

    def test_panic_region_header_offsets(self):
        img = bytearray(0x20000)
        struct.pack_into("<I", img, 0, 0x46554E4B)  # "FUNK", struct embedded_panic_header
        img[0x100:0x10b] = b"panic(cpu 2"
        img[0x400:0x405] = b"other"
        struct.pack_into("<II", img, 20, 0x100, 11)
        struct.pack_into("<II", img, 36, 0x400, 5)
        self.assertEqual(READER["decode_panic"](bytes(img)), ("panic(cpu 2\nother", ""))

    def test_panic_region_cut_short_by_reset(self):
        # Shape of run 6: magic and panic_log_offset set, length still 0, text after a binary prefix.
        img = bytearray(0x20000)
        struct.pack_into("<III", img, 0, 0x46554E4B, 0, 9)
        struct.pack_into("<II", img, 20, 0x331, 0)
        img[0x351:0x359] = b"INAP\xe8\xff\x01\x00"
        img[0x35c:0x379] = b"panic(cpu 0 caller 0xfffffe0)"
        text, note = READER["decode_panic"](bytes(img))
        self.assertEqual(text, "panic(cpu 0 caller 0xfffffe0)")
        self.assertIn("ohne Längenangabe", note)

    def test_panic_region_empty_or_corrupt(self):
        self.assertEqual(READER["decode_panic"](bytes(0x20000))[0], "")
        self.assertIn("kein Panic", READER["decode_panic"](bytes(0x20000))[1])
        img = bytearray(0x20000)
        struct.pack_into("<I", img, 0, 0x46554E4B)
        img[0x100:0x105] = b"panic"
        struct.pack_into("<II", img, 20, 0x100, 0x30000)  # runs past the region
        text, note = READER["decode_panic"](bytes(img))
        self.assertIn("panic", text)
        self.assertIn("ungültig", note)
        self.assertIn("unbekannte Kennung", READER["decode_panic"](b"\x01" + bytes(63))[1])
        with self.assertRaises(ValueError):
            READER["decode_panic"](bytes(8))

    def test_panic_region_matches_boot_script(self):
        b = board_rock3a
        text = (ROOT / "config/rock3a-boot.cmd").read_text()
        self.assertIn(f"{b.PANIC_PA:#x} /R3LOG/PANIC.BIN {b.PANIC_SIZE:x}", text)

    def test_layout_json_roundtrip(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "MLOGLAYOUT.JSON"
            p.write_text(json.dumps(bf.layout(MSGBUF)))
            self.assertEqual(READER["load_layout"](p)["msgbuf"]["buf_pa"], MSGBUF["buf_pa"])


class TestKextFormatter(unittest.TestCase):
    def test_matches_c_library(self):
        import shutil
        cxx = shutil.which("clang++") or shutil.which("g++")
        if cxx is None:
            self.skipTest("no C++ compiler")
        with tempfile.TemporaryDirectory() as td:
            exe = Path(td) / "fmt"
            subprocess.run([cxx, "-std=c++20", "-O1", "-Wall", "-Wextra", "-Werror", "-Wno-format",
                            "-Wno-format-security", "-I", str(ROOT / "malum-kext"),
                            str(ROOT / "tests/rock3a_mlog_format_driver.cpp"), "-o", str(exe)], check=True)
            r = subprocess.run([str(exe)], capture_output=True, text=True)
            self.assertEqual((r.returncode, r.stdout.strip()), (0, "ok"), r.stdout)

    def test_klog_reaches_the_ram_log_only_when_enabled(self):
        kpi = (ROOT / "malum-kext/vma2_kpi.hpp").read_text()
        self.assertEqual(kpi.count("ravyn_mlog_klog(fmt,"), 2)
        rt = (ROOT / "malum-kext/kext_runtime.cpp").read_text()
        self.assertIn("if (!ravyn_mlog_enabled) return;", rt)
        self.assertIn("0x77770009ULL", rt)
        self.assertIn("#define MLOG_HVC_TEXT 0x77770009ULL", (ROOT / "malum-xlate/rock3a_mlog.h").read_text())
        entry = (ROOT / "malum-kext/rock3a/malum_rock3a_entry.cpp").read_text()
        self.assertIn("ravyn_mlog_enabled = 1u;", entry)
        self.assertNotIn("ravyn_mlog_enabled", (ROOT / "old/malum-kext/malum_pi5_entry.cpp").read_text())


if __name__ == "__main__":
    unittest.main()
