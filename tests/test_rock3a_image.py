#!/usr/bin/env python3
"""Host tests for scripts/rock3a-image.py: config validation, boot arguments and profiles."""
from __future__ import annotations

import importlib.util
import json
import os
import plistlib
import stat
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("rock3a_image", ROOT / "scripts/rock3a-image.py")
image = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(image)


def fake_ipsw(path: Path, version: str = "27.3", build: str = "26C62") -> Path:
    manifest = plistlib.dumps({"ProductVersion": version, "ProductBuildVersion": build})
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("BuildManifest.plist", manifest)
    return path


class TestConfig(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.ipsw = fake_ipsw(self.dir / "UniversalMac.ipsw")
        self.cfg = {**image.defaults(), "ipsw": str(self.ipsw), "log": False,
                    "account": {**image.defaults()["account"], "name": "malum"},
                    "ssh": {**image.defaults()["ssh"], "enabled": False, "root": False}}

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def write(self, mode: int = 0o600, **changes) -> Path:
        cfg = json.loads(json.dumps(self.cfg))
        for key, value in changes.items():
            cfg[key] = value
        path = self.dir / "rock3a-image.json"
        path.write_text(json.dumps(cfg))
        path.chmod(mode)
        return path

    def test_unknown_key_is_rejected(self) -> None:
        path = self.write()
        data = json.loads(path.read_text())
        data["grafics"] = {}
        path.write_text(json.dumps(data))
        with self.assertRaisesRegex(image.ConfigError, "grafics"):
            image.load_config(path)

    def test_example_defaults_are_valid_apart_from_inputs(self) -> None:
        defaults = image.defaults()
        self.assertFalse(defaults["graphics"]["present_test"])
        self.assertFalse(defaults["log"])
        self.assertFalse(defaults["fetch_logs"])
        self.assertFalse(defaults["account"]["auto_login"])
        # the fresh-setup template: 27.3, account user/User with the documented first-boot password, root SSH
        # with the committed keys, Metal with the Mali driver, 1080p50 and the OTG port as host
        self.assertEqual((defaults["os"], defaults["account"]["name"], defaults["account"]["full_name"],
                          defaults["account"]["password"]), ("27.3", "user", "User", "Test"))
        self.assertTrue(defaults["ssh"]["enabled"] and defaults["ssh"]["root"])
        self.assertEqual(defaults["ssh"]["authorized_keys"], "downloads/authorized_keys")
        self.assertTrue(defaults["graphics"]["metal"] and defaults["graphics"]["mali"])
        self.assertEqual(defaults["graphics"]["hdmi_hz"], 50)
        self.assertTrue(defaults["usb"]["otg_host"])
        image.profiles.validate_settings(defaults)

    @unittest.skipUnless(Path("/usr/bin/ssh-keygen").is_file(), "needs OpenSSH")
    def test_committed_keys_are_public_keys(self) -> None:
        image.profiles.public_key(ROOT / image.defaults()["ssh"]["authorized_keys"])

    def test_default_password_needs_no_private_file(self) -> None:
        image.load_config(self.write(0o644))

    def test_accepts_the_pinned_ipsw(self) -> None:
        image.load_config(self.write())

    def test_rejects_an_ipsw_of_the_other_build(self) -> None:
        other = fake_ipsw(self.dir / "UniversalMac_27.2.1.ipsw", "27.2.1", "26B131")
        with self.assertRaises(image.ConfigError) as raised:
            image.load_config(self.write(ipsw=str(other)))
        self.assertIn("27.2.1", str(raised.exception))
        self.assertIn("27.3", str(raised.exception))

    def test_rejects_an_unsupported_os_choice(self) -> None:
        with self.assertRaises(image.ConfigError) as raised:
            image.load_config(self.write(os="27.4"))
        self.assertIn("nicht portiert", str(raised.exception))

    def test_accepts_the_27_2_1_build(self) -> None:
        ipsw = fake_ipsw(self.dir / "UniversalMac_27.2.1.ipsw", "27.2.1", "26B131")
        cfg = image.load_config(self.write(os="27.2.1", ipsw=str(ipsw), log=False))
        self.assertEqual(cfg["os"], "27.2.1")

    def test_password_in_a_world_readable_file_is_refused(self) -> None:
        account = {**self.cfg["account"], "password": "secret"}
        with self.assertRaisesRegex(image.ConfigError, "chmod 600"):
            image.load_config(self.write(0o644, account=account))

    def test_password_in_a_private_file_is_accepted(self) -> None:
        account = {**self.cfg["account"], "password": "secret"}
        image.load_config(self.write(0o600, account=account))

    def test_setup_controls_account_arguments(self) -> None:
        for skip in (False, True):
            cfg = image.load_config(self.write(skip_setup=skip, out=str(self.dir / 'test.img'),
                                               account={'auto_login': skip}))
            record, kc = self.dir / 'account.plist', self.dir / 'kcpassword'
            with self.subTest(skip=skip), patch.object(sys, 'platform', 'darwin'), \
                    patch.object(image, 'run') as run, patch.object(image, 'metal_bundle', return_value=None), \
                    patch.object(image, 'account_record', return_value=(record, kc)) as create, \
                    patch('builtins.print'):
                image.build_image(cfg)
                cmd = run.call_args.args[0]
                self.assertIn(image.XLATE / 'build_nvme_image.py', cmd)
                if skip:
                    create.assert_called_once()
                    self.assertEqual(cmd[cmd.index('--account') + 1], record)
                    self.assertEqual(cmd[cmd.index('--kcpassword') + 1], kc)
                else:
                    create.assert_not_called()
                    self.assertNotIn('--account', cmd)
                    self.assertNotIn('--kcpassword', cmd)
                    self.assertNotIn('--user-ssh-key', cmd)

    def test_invalid_account_name(self) -> None:
        with self.assertRaises(image.ConfigError):
            image.load_config(self.write(account={**self.cfg["account"], "name": "root"}))

    def test_the_board_dtb_is_required(self) -> None:
        for log in (False, True):
            with self.subTest(log=log), self.assertRaisesRegex(image.ConfigError, "DTB"):
                image.load_config(self.write(log=log, dtb=str(self.dir / "missing.dtb")))
        image.load_config(self.write(log=True))  # the committed downloads/rk3568-rock-3a.dtb

    def test_committed_dtb_is_the_board_tree(self) -> None:
        dtb = (ROOT / image.defaults()["dtb"]).read_bytes()
        self.assertEqual(dtb[:4], bytes.fromhex("d00dfeed"))
        self.assertIn(b"radxa,rock3a", dtb)

    def test_ssh_needs_a_public_key(self) -> None:
        with self.assertRaisesRegex(image.ConfigError, "SSH ist an, aber"):
            image.load_config(self.write(ssh={"enabled": True, "authorized_keys": str(self.dir / "nokey"),
                                             "root": False}))


class TestBootArgs(unittest.TestCase):
    def test_defaults_keep_the_self_test_off(self) -> None:
        args = image.boot_args(image.defaults()).split()
        self.assertIn("malum_rock3a=1", args)
        self.assertIn("rock3a_present=1", args)
        self.assertIn("rock3a_mfb=1", args)
        self.assertIn("rock3a_metal=1", args)
        self.assertNotIn("rock3a_present_test=1", args)

    def test_defaults_match_the_running_board(self) -> None:
        self.assertEqual(image.boot_args(image.defaults()),
                         "malum_rock3a=1 rock3a_bootfb=1 rock3a_present=1 rock3a_mfb=1 rock3a_metal=1 "
                         "rock3a_mali=1 rock3a_hdmi_hz=50 rock3a_usb_otg=1")

    def test_60_hz_mali_and_otg_are_optional(self) -> None:
        cfg = image.defaults()
        cfg["graphics"].update(mali=False, hdmi_hz=60)
        cfg["usb"]["otg_host"] = False
        args = image.boot_args(cfg).split()
        for arg in ("rock3a_mali=1", "rock3a_hdmi_hz=50", "rock3a_usb_otg=1"):
            self.assertNotIn(arg, args)

    def test_self_test_is_opt_in(self) -> None:
        cfg = image.defaults()
        cfg["graphics"]["present_test"] = True
        self.assertIn("rock3a_present_test=1", image.boot_args(cfg).split())

    def test_profile_names(self) -> None:
        cfg = image.defaults()
        self.assertEqual(image.kernel_name(cfg), "rock-boot.img")
        cfg["log"] = True  # the same image; R3ID.TXT on BOOT turns the RAM log on
        self.assertEqual(image.kernel_name(cfg), "rock-boot.img")


if __name__ == "__main__":
    unittest.main()
