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


def fake_ipsw(path: Path, version: str = "27.2.1", build: str = "26B131") -> Path:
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
                    "ssh": {**image.defaults()["ssh"], "enabled": False}}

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
        self.assertFalse(defaults["ssh"]["enabled"])

    def test_accepts_the_pinned_ipsw(self) -> None:
        image.load_config(self.write())

    def test_rejects_a_27_3_ipsw(self) -> None:
        other = fake_ipsw(self.dir / "UniversalMac_27.3.ipsw", "27.3", "26C62")
        with self.assertRaises(image.ConfigError) as raised:
            image.load_config(self.write(ipsw=str(other)))
        self.assertIn("27.2.1", str(raised.exception))
        self.assertIn("27.3", str(raised.exception))

    def test_rejects_an_unsupported_os_choice(self) -> None:
        with self.assertRaises(image.ConfigError) as raised:
            image.load_config(self.write(os="27.4"))
        self.assertIn("nicht portiert", str(raised.exception))

    def test_accepts_the_27_3_build(self) -> None:
        ipsw = fake_ipsw(self.dir / "UniversalMac_27.3.ipsw", "27.3", "26C62")
        cfg = image.load_config(self.write(os="27.3", ipsw=str(ipsw), log=False))
        self.assertEqual(cfg["os"], "27.3")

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

    def test_logging_needs_the_board_dtb(self) -> None:
        with self.assertRaisesRegex(image.ConfigError, "DTB"):
            image.load_config(self.write(log=True))
        dtb = self.dir / "rk3568-rock-3a.dtb"
        dtb.write_bytes(b"dtb")
        image.load_config(self.write(log=True, dtb=str(dtb)))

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

    def test_self_test_is_opt_in(self) -> None:
        cfg = image.defaults()
        cfg["graphics"]["present_test"] = True
        self.assertIn("rock3a_present_test=1", image.boot_args(cfg).split())

    def test_profile_names(self) -> None:
        cfg = image.defaults()
        self.assertEqual(image.kernel_name(cfg), "malum_rock3a.img")
        cfg["log"] = True
        self.assertEqual(image.kernel_name(cfg), "malum_mlog.img")


if __name__ == "__main__":
    unittest.main()
