#!/usr/bin/env python3
"""Host tests for malum-xlate/hw_identity.py and the profile's hardware section."""
from __future__ import annotations

import argparse
import importlib.util
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "malum-xlate"))

import appledt  # noqa: E402
import hw_identity  # noqa: E402
from test_appledt_nvram import node, prop  # noqa: E402

SPEC = importlib.util.spec_from_file_location("rock3a_image_hw", ROOT / "scripts/rock3a-image.py")
image = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(image)


def sample_tree() -> appledt.DeviceTree:
    chosen = node([prop("name", b"chosen\0"), prop("chip-id", bytes(4)), prop("unique-chip-id", bytes(8))])
    product = node([prop("name", b"product\0"), prop("product-name", b"Radxa ROCK 3A\0")])
    props = [prop("name", b"device-tree\0")]
    props += [prop(p, f"syscfg/X/0x20\0".encode(), True) for p, _, _ in hw_identity.TEXT_FIELDS]
    dt = appledt.DeviceTree(node(props, [chosen, product]))
    dt.resolve_placeholders()
    return dt


def args(**values) -> argparse.Namespace:
    ap = argparse.ArgumentParser()
    hw_identity.add_arguments(ap)
    return ap.parse_args([a for key, value in values.items() for a in (f"--{key.replace('_', '-')}", value)])


class TestIdentity(unittest.TestCase):
    def test_uuid_matches_the_board_for_ecid_zero(self) -> None:
        # ioreg IOPlatformUUID of the ROCK 3A with the stock all-zero ECID and chip-id
        self.assertEqual(hw_identity.platform_uuid(0), "D6758264-70B5-5D98-A6A0-27FCC55613F9")

    def test_empty_arguments_change_nothing(self) -> None:
        dt = sample_tree()
        before = dt.serialize()
        self.assertEqual(hw_identity.apply(dt, args()), [])
        self.assertEqual(dt.serialize(), before)

    def test_values_are_written_zero_padded(self) -> None:
        dt = sample_tree()
        hw_identity.apply(dt, args(serial_number="C02ABC123DEF", region_info="D/A", product_name="MacBook Pro",
                                   ecid="1A2B"))
        self.assertEqual(dt.get("/device-tree", "serial-number"), b"C02ABC123DEF".ljust(32, b"\0"))
        self.assertEqual(dt.get("/device-tree", "region-info"), b"D/A".ljust(32, b"\0"))
        self.assertEqual(dt.get("/device-tree", "mlb-serial-number"), bytes(32))
        self.assertEqual(dt.get("/device-tree/product", "product-name"), b"MacBook Pro\0")
        self.assertEqual(dt.get("/device-tree/chosen", "unique-chip-id"), struct.pack("<Q", 0x1A2B))
        self.assertNotEqual(hw_identity.platform_uuid(0x1A2B), hw_identity.platform_uuid(0))

    def test_invalid_values_are_refused(self) -> None:
        for bad in (dict(serial_number="c02abc"), dict(serial_number="A" * 32), dict(region_info="D/A/B"),
                    dict(ecid="xyz"), dict(ecid="1" * 17), dict(product_name="x" * 64)):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                hw_identity.apply(sample_tree(), args(**bad))


class TestProfile(unittest.TestCase):
    def test_template_identity_is_valid_and_keeps_the_uuid(self) -> None:
        # The template carries a sample identity in the format of an Apple VM (VM0001 + LL/A);
        # ECID stays empty, so the Hardware UUID stays the board's current one.
        hw = image.defaults()["hardware"]
        self.assertEqual(hw["product_name"], "Radxa ROCK 3A")
        self.assertEqual((hw["model_number"], hw["region_info"], hw["ecid"]), ("VM0001", "LL/A", ""))
        image.profiles.validate_settings(image.defaults())

    def test_invalid_profile_values(self) -> None:
        for key, value in (("serial_number", "c02"), ("ecid", "0xZZ"), ("product_name", " ")):
            cfg = image.defaults()
            cfg["hardware"][key] = value
            with self.subTest(key=key), self.assertRaises(image.ConfigError):
                image.profiles.validate_settings(cfg)

    def test_values_reach_malum_pack(self) -> None:
        cfg = image.defaults()
        cfg["hardware"].update(serial_number="C02ABC123DEF", mlb_serial_number="", ecid="1A2B")
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / "rootfs").mkdir()
            (tmp / "rootfs/a.trustcache").write_bytes(b"")
            with patch.object(image, "WORK", tmp), patch.object(image, "BOOT", tmp / "boot"), \
                    patch.object(image, "ROOTFS", tmp / "rootfs"), patch.object(image, "run") as run, \
                    patch.object(image, "toolchain_env", return_value={}), \
                    patch.object(image.extract_ipsw, "trustcache_names", return_value=["a.trustcache"]), \
                    patch.object(image, "extraction_is_current", return_value=True), \
                    patch.object(image, "metal_bundle", return_value=None), patch("builtins.print"):
                image.build_boot(cfg)
        pack = next(c.args[0] for c in run.call_args_list if str(c.args[0][1]).endswith("malum_pack.py"))
        self.assertEqual(pack[pack.index("--trustcaches") + 1], str(tmp / "rootfs/a.trustcache"))  # the IPSW's own
        self.assertEqual(pack[pack.index("--serial-number") + 1], "C02ABC123DEF")
        self.assertEqual(pack[pack.index("--product-name") + 1], "Radxa ROCK 3A")
        self.assertEqual(pack[pack.index("--ecid") + 1], "1A2B")
        self.assertNotIn("--mlb-serial-number", pack)


if __name__ == "__main__":
    unittest.main()
