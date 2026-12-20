"""ROCK 3A boot logo source: malum-kext/gen_bootlogo.py decodes Apple's iBootIm 'grey' logo.

Synthetic images only; the pinned 26B131 IPSW logo is checked when MALUM_IPSW names the IPSW."""
from __future__ import annotations

import hashlib
import io
import os
import struct
import sys
import tempfile
import unittest
import zipfile
import zlib
from pathlib import Path

KEXT = Path(__file__).resolve().parent.parent / "malum-kext"
sys.path.insert(0, str(KEXT))

import gen_bootlogo  # noqa: E402


def literal_lzss(data: bytes) -> bytes:
    out = bytearray()
    for i in range(0, len(data), 8):
        chunk = data[i:i + 8]
        out.append((1 << len(chunk)) - 1)
        out += chunk
    return bytes(out)


def iboot_image(width: int, height: int, pixels: bytes, adler_delta: int = 0) -> bytes:
    body = literal_lzss(pixels)
    tail = struct.pack("<4s4sHHhhI", b"sszl", b"yerg", width, height, -3, 0, len(body)) + bytes(0x20) + body
    return b"iBootIm\0" + struct.pack("<I", (zlib.adler32(tail) + adler_delta) & 0xFFFFFFFF) + tail


def grey_pixels(alphas: list[int]) -> bytes:
    return b"".join(bytes((a if a else 255, 255 - a)) for a in alphas)


class TestBootLogoDecode(unittest.TestCase):
    def test_lzss_back_reference(self) -> None:
        # Three literals, then a 3-byte copy from the ring start (N - F = 0xFEE).
        self.assertEqual(gen_bootlogo.lzss_decode(b"\x07ABC\xee\xf0", 16), b"ABCABC")
        with self.assertRaises(ValueError):
            gen_bootlogo.lzss_decode(b"\x00\xee", 16)
        with self.assertRaises(ValueError):
            gen_bootlogo.lzss_decode(literal_lzss(bytes(20)), 16)

    def test_white_mark_becomes_coverage(self) -> None:
        alphas = [0, 1, 128, 255, 255, 0]
        w, h, cov = gen_bootlogo.decode_iboot_grey(iboot_image(3, 2, grey_pixels(alphas)))
        self.assertEqual((w, h, list(cov)), (3, 2, alphas))

    def test_rejects_malformed_images(self) -> None:
        good = grey_pixels([255] * 4)
        cases = {
            "adler": iboot_image(2, 2, good, adler_delta=1),
            "short": iboot_image(2, 2, good)[:-1],
            "size": iboot_image(3, 2, good),
            "colour": iboot_image(2, 2, bytes((200, 0)) * 4),
            "header": b"iBootIm\0" + bytes(4) + b"lzss" + bytes(0x30),
        }
        for name, image in cases.items():
            with self.subTest(name=name), self.assertRaises(ValueError):
                gen_bootlogo.decode_iboot_grey(image)

    def test_ipsw_member_must_match_the_pin(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ipsw = Path(td) / "fake.ipsw"
            with zipfile.ZipFile(ipsw, "w") as z:
                z.writestr(gen_bootlogo.MEMBER, b"not the 26B131 logo")
            with self.assertRaises(ValueError):
                gen_bootlogo.logo_from_ipsw(ipsw)

    def test_header_is_complete_and_bounded(self) -> None:
        w, h, cov = gen_bootlogo.synthetic_logo()
        text = gen_bootlogo.render_header(w, h, cov, "test")
        self.assertIn(f"kCoverage[{w * h}]", text)
        body = text.split("= {", 1)[1].split("}", 1)[0]
        self.assertEqual(bytes(int(v) for v in body.split(",")), cov)

    @unittest.skipUnless(os.environ.get("MALUM_IPSW"), "MALUM_IPSW not set")
    def test_pinned_ipsw_logo(self) -> None:
        w, h, cov = gen_bootlogo.logo_from_ipsw(Path(os.environ["MALUM_IPSW"]))
        self.assertEqual((w, h), gen_bootlogo.LOGO_SIZE)
        self.assertTrue(0 < sum(v == 255 for v in cov) < w * h)
        self.assertEqual(cov[0], 0)  # transparent corner


if __name__ == "__main__":
    unittest.main()
