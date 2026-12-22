"""The per-build kernelcache tables against the local 26B131, 26C62 and 26C91 kernels."""
from __future__ import annotations

import re
import shutil
import struct
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "malum-xlate"))
import kernel_builds as kb  # noqa: E402
import malum_xlate  # noqa: E402
import malum_pack  # noqa: E402

KERNELS = {
    "26B131": ROOT / "build/downloads/macos27-27.2.1-26B131/kernelcache.release.vma2.macho",
    "26C62": ROOT / "build/downloads/macos27-27.3-26C62/kernelcache.release.vma2.macho",
    "26C91": ROOT / "build/downloads/macos27-27.3.1-26C91/kernelcache.release.vma2.macho",
}
SHIM = 0xFFFFFE0008D80000, 0x8000
LIVE = re.compile(r"^_(__start|__stop|___chkstk|OSKext|IOService|PE_|kern_|cpu_|vm_)")


@unittest.skipUnless(all(p.is_file() for p in KERNELS.values()), "extracted 26B131/26C62/26C91 kernelcaches missing")
class TestKernelBuilds(unittest.TestCase):
    def test_detect_and_verify_every_site(self):
        for build_id, path in KERNELS.items():
            with self.subTest(build=build_id):
                data = path.read_bytes()
                build = kb.detect(data)
                self.assertEqual(build.build, build_id)
                self.assertEqual(kb.verify(data, build), [])
                seg = kb.segments(data)["__TEXT_EXEC"]
                self.assertEqual(seg[1:], (build.text_exec_off, build.text_exec_size))

    def test_integrity_patches_apply_and_are_checked(self):
        for build_id, path in KERNELS.items():
            with self.subTest(build=build_id):
                data = bytearray(path.read_bytes())
                build = kb.detect(bytes(data))
                counts = malum_xlate.translate_buffer(data, apply_vma2_patches=True, build=build)
                self.assertEqual((counts["fips"], counts["fairplay"]), (3, 1))
                for va, _ in build.fips:
                    self.assertEqual(kb.word(bytes(data), va), 0xD503201F)
                self.assertEqual(kb.word(bytes(data), build.fairplay[0]), 0x52800000)
                self.assertEqual(kb.word(bytes(data), build.fairplay[0] + 4), 0xD65F03C0)
                # A different build's sites must be refused rather than patched blindly.
                other = kb.B26C62 if build.build == "26B131" else kb.B26B131
                with self.assertRaises(ValueError):
                    malum_xlate.translate_buffer(bytearray(path.read_bytes()), apply_vma2_patches=True,
                                                 build=other)

    def test_kext_slots_are_dead_and_avoid_the_shim(self):
        for build_id, path in KERNELS.items():
            with self.subTest(build=build_id):
                build = kb.BUILDS[build_id]
                text_lo, text_hi = build.fairplay_text
                data_lo, data_hi = build.fairplay_data
                self.assertGreaterEqual(build.kext_ro, text_lo)
                self.assertLessEqual(build.kext_ro + build.kext_ro_max, SHIM[0])
                self.assertGreaterEqual(build.kext_rx, SHIM[0] + SHIM[1])
                self.assertLessEqual(build.kext_rx + build.kext_rx_max, text_hi)
                self.assertGreaterEqual(build.kext_rw, data_lo)
                self.assertLessEqual(build.kext_rw + build.kext_rw_max, data_hi)

    @unittest.skipUnless(shutil.which("llvm-nm"), "llvm-nm missing")
    def test_no_live_symbol_in_the_kext_slots(self):
        for build_id, path in KERNELS.items():
            out = subprocess.run(["llvm-nm", "--defined-only", str(path)], capture_output=True, text=True,
                                 check=True).stdout
            build = kb.BUILDS[build_id]
            slots = ((build.kext_ro, build.kext_ro + build.kext_ro_max),
                     (build.kext_rx, build.kext_rx + build.kext_rx_max),
                     (build.kext_rw, build.kext_rw + build.kext_rw_max))
            for line in out.splitlines():
                m = re.match(r"^([0-9a-f]{16}) \S (.+)$", line)
                if not m:
                    continue
                addr = int(m[1], 16)
                if any(lo <= addr < hi for lo, hi in slots):
                    self.assertIsNone(LIVE.match(m[2]), f"{build_id}: live symbol {m[2]} at {addr:#x}")

    def test_el1_shim_and_el2_targets_are_per_build(self):
        """The shim calls phystokv/rtclock_intr and reads gInterruptController; EL2 enters at the
        LC_UNIXTHREAD pc and cleans the SMP hand-off data. 26C62 once got 26B131's addresses."""
        import inject_el1_shim
        for build_id, path in KERNELS.items():
            with self.subTest(build=build_id):
                data = path.read_bytes()
                build = kb.BUILDS[build_id]
                self.assertEqual(kb.macho_entry(data), build.entry)
                inject_el1_shim.check_shim_targets(data, build)
                for va in (build.reset_data, build.boot_args_kva, build.boot_pt, build.cpu_ttep,
                           build.shim.g_int_ctrl, build.shim.gicd_ptr, build.shim.gicc_ptr):
                    self.assertLess(va - kb.VIRT_BASE, len(data))
        old, new = kb.BUILDS["26B131"], kb.BUILDS["26C62"]
        for field in ("phystokv", "rtclock_intr", "g_int_ctrl", "gicd_ptr", "gicc_ptr"):
            self.assertNotEqual(getattr(old.shim, field), getattr(new.shim, field), field)
        for field in ("entry", "reset_data", "boot_args_kva", "boot_pt", "cpu_ttep"):
            self.assertNotEqual(getattr(old, field), getattr(new, field), field)

    def test_same_layout_builds_are_told_apart_by_uuid(self):
        """26C62 and 26C91 share every site; only LC_UUID tells which release a kernelcache is."""
        c62, c91 = (KERNELS[b].read_bytes() for b in ("26C62", "26C91"))
        self.assertEqual(kb.segments(c62), kb.segments(c91))
        self.assertEqual(kb.verify(c91, kb.B26C62), [f"LC_UUID {kb.B26C91.uuid} != 26C62's {kb.B26C62.uuid}"])
        foreign = bytearray(c91)
        foreign[40:56] = bytes(16)  # LC_UUID payload of the first load command
        self.assertEqual(kb.macho_uuid(bytes(foreign)), "00" * 16)
        with self.assertRaisesRegex(ValueError, "LC_UUID"):
            kb.detect(bytes(foreign))

    def test_wrong_build_addresses_are_refused(self):
        import inject_el1_shim
        data = KERNELS["26C62"].read_bytes()
        with self.assertRaises(RuntimeError):
            inject_el1_shim.check_shim_targets(data, kb.BUILDS["26B131"])


def _tlv(tag: int, value: bytes) -> bytes:
    n = len(value)
    if n < 0x80:
        return bytes([tag, n]) + value
    raw = n.to_bytes((n.bit_length() + 7) // 8, "big")
    return bytes([tag, 0x80 | len(raw)]) + raw + value


class TestBuildDefines(unittest.TestCase):
    def test_every_build_has_shim_and_el2_addresses(self):
        import inject_el1_shim
        for build in kb.BUILDS.values():
            with self.subTest(build=build.build):
                self.assertEqual(len(inject_el1_shim.shim_defines(build)), 5)
                self.assertEqual(len(build.el2_defines()), 5)


class TestDefaultBuild(unittest.TestCase):
    def test_default_builds(self):
        """New profiles start from 27.3.1; tools called without a build keep 27.3, whose kernel 27.3.1 shares."""
        import json
        import os
        from unittest import mock
        import build_nvme_image
        import install_media
        cfg = json.loads((ROOT / "config/rock3a-image.example.json").read_text())
        self.assertEqual((cfg["os"], cfg["ipsw"]), ("27.3.1", "downloads/UniversalMac_27.3.1_26C91_Restore.ipsw"))
        self.assertEqual((kb.DEFAULT.build, kb.DEFAULT.version), ("26C62", "27.3"))
        # the download helper keeps the release it has a pinned URL for; the ROCK image passes --build itself
        self.assertEqual((install_media.BUILD, install_media.VERSION), ("26B131", "27.2.1"))
        env = {k: v for k, v in os.environ.items() if k != "MALUM_BUILD"}
        with mock.patch.dict(os.environ, env, clear=True):
            self.assertEqual(build_nvme_image.build_parser().parse_args([]).build, "26C62")


class TestTrustCacheContainers(unittest.TestCase):
    PAYLOAD = b"\x02\x00\x00\x00" + bytes(range(32))

    def im4p(self) -> bytes:
        return _tlv(0x30, _tlv(0x16, b"IM4P") + _tlv(0x16, b"trst") + _tlv(0x16, b"1") +
                     _tlv(0x04, self.PAYLOAD))

    def test_raw_and_im4p(self):
        raw = b"\x02\x00\x00\x00" + bytes(8)
        self.assertEqual(malum_pack.unwrap_trustcache(raw), raw)
        self.assertEqual(malum_pack.unwrap_trustcache(self.im4p()), self.PAYLOAD)

    def test_img4_wrapped_im4p(self):
        nested = _tlv(0x16, b"IM4P") + _tlv(0x16, b"trst") + _tlv(0x04, self.PAYLOAD)
        img4 = _tlv(0x30, _tlv(0x16, b"IMG4") + _tlv(0x30, nested) + _tlv(0xA0, b"sig"))
        self.assertEqual(malum_pack.unwrap_trustcache(img4), self.PAYLOAD)

    def test_rejects_truncated_or_foreign_containers(self):
        good = self.im4p()
        for bad in (good[:-5], _tlv(0x30, _tlv(0x16, b"IM4P")), _tlv(0x30, _tlv(0x16, b"NOPE"))):
            with self.subTest(bad=bad[:8]), self.assertRaises(ValueError):
                malum_pack.unwrap_trustcache(bad)


if __name__ == "__main__":
    unittest.main()
