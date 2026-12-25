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


def fake_ipsw(path: Path, version: str = "27.3.1", build: str = "26C91") -> Path:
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
        # the fresh-setup template: 27.3.1, account user/User with the documented first-boot password, root SSH
        # with the committed keys, Metal with the Mali driver, 1080p50 and the OTG port as host
        self.assertEqual((defaults["os"], defaults["account"]["name"], defaults["account"]["full_name"],
                          defaults["account"]["password"]), ("27.3.1", "user", "User", "Test"))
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
                    self.assertIn('--login-wallpaper', cmd)
                else:
                    create.assert_not_called()
                    self.assertNotIn('--account', cmd)
                    self.assertNotIn('--kcpassword', cmd)
                    self.assertNotIn('--user-ssh-key', cmd)
                    self.assertNotIn('--login-wallpaper', cmd)  # the account's UUID is not known yet
                self.assertNotIn('--mali-autostart', cmd)

    def test_autostart_reaches_the_image_builder(self) -> None:
        cfg = image.load_config(self.write(out=str(self.dir / 'test.img'), graphics={'autostart': True}))
        bundle = self.dir / 'B.bundle'
        with patch.object(sys, 'platform', 'darwin'), patch.object(image, 'run') as run, \
                patch.object(image, 'metal_bundle', return_value=bundle), \
                patch.object(image, 'account_record', return_value=(self.dir / 'a', None)), patch('builtins.print'):
            image.build_image(cfg)
        cmd = run.call_args.args[0]
        self.assertEqual(cmd[cmd.index('--metal-bundle') + 1:cmd.index('--metal-bundle') + 3], [bundle, '--mali-autostart'])

    def test_language_reaches_the_image_builder(self) -> None:
        for language, expected in (("de-DE", ["--language", "de-DE"]), ("", [])):
            cfg = image.load_config(self.write(out=str(self.dir / 'test.img'), language=language))
            with self.subTest(language=language), patch.object(sys, 'platform', 'darwin'), \
                    patch.object(image, 'run') as run, patch.object(image, 'metal_bundle', return_value=None), \
                    patch.object(image, 'account_record', return_value=(self.dir / 'a', None)), patch('builtins.print'):
                image.build_image(cfg)
                cmd = run.call_args.args[0]
                self.assertEqual(cmd[cmd.index('--language'):cmd.index('--language') + 2] if expected else
                                 [a for a in cmd if a == '--language'], expected)

    def test_sleep_and_disabled_services_reach_the_image_builder(self) -> None:
        cases = (({}, True, 50, True),
                 ({"power": {"sleep": True, "screensaver": True}, "services": {"disabled": []}}, False, 0, False),
                 ({"services": {"disabled": ["com.apple.homed", "com.apple.remindd"]}}, True, 2, True))
        for override, no_sleep, count, no_saver in cases:
            cfg = image.load_config(self.write(out=str(self.dir / 'test.img'), **override))
            with self.subTest(override=override), patch.object(sys, 'platform', 'darwin'), \
                    patch.object(image, 'run') as run, patch.object(image, 'metal_bundle', return_value=None), \
                    patch.object(image, 'account_record', return_value=(self.dir / 'a', None)), patch('builtins.print'):
                image.build_image(cfg)
                cmd = run.call_args.args[0]
                self.assertEqual('--no-sleep' in cmd, no_sleep)
                self.assertEqual('--no-screensaver' in cmd, no_saver)  # power.screensaver, off by default
                labels = cmd[cmd.index('--disable-services') + 1].split(',') if '--disable-services' in cmd else []
                self.assertEqual(labels, cfg["services"]["disabled"])
                self.assertEqual(len(labels), count)
                self.assertEqual(cmd[cmd.index('--feature-flags-off') + 1], 'BluetoothFeatures/SmartRoutingMacOS')
        cfg = image.load_config(self.write(out=str(self.dir / 'test.img'), services={"feature_flags_off": []}))
        with patch.object(sys, 'platform', 'darwin'), patch.object(image, 'run') as run, \
                patch.object(image, 'metal_bundle', return_value=None), \
                patch.object(image, 'account_record', return_value=(self.dir / 'a', None)), patch('builtins.print'):
            image.build_image(cfg)
        self.assertNotIn('--feature-flags-off', run.call_args.args[0])

    def test_default_language_is_german(self) -> None:
        self.assertEqual(image.defaults()["language"], "de-DE")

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

    def test_every_boot_carries_r3id(self) -> None:
        # The boot script stops without R3ID.TXT; only 32 bytes arm the RAM log (config/rock3a-boot.cmd).
        script = (ROOT / "config/rock3a-boot.cmd").read_text()
        self.assertIn('echo R3: BOOT partition not readable', script)
        for os_name in ("27.3.1", "27.3", "27.2.1"):
            cfg = image.defaults()
            cfg["os"] = os_name
            self.assertNotEqual(len(image.boot_token(cfg)), 32)
            cfg["log"] = True
            self.assertEqual(len(image.boot_token(cfg)), 32)
        self.assertNotIn("unlink", Path(image.__file__).read_text().split("def build_boot")[1].split("def account_record")[0])

    def test_extracted_ipsw_data_is_reused_only_for_its_own_release(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        work, downloads, rootfs = (Path(tmp.name) / name for name in ("work", "downloads", "rootfs"))
        for d in (work, downloads, rootfs):
            d.mkdir()
        names = ["141-1.dmg.trustcache", "141-2.dmg.aea.trustcache"]
        current = lambda build: image.extraction_is_current(work, downloads, rootfs, build, names)  # noqa: E731
        self.assertFalse(current("26C91"))  # nothing extracted
        (work / "vma2_raw.img").write_bytes(b"kernel")
        (downloads / "DeviceTree.vma2macosap.bin").write_bytes(b"dt")
        for name in names:
            (rootfs / name).write_bytes(b"tc")
        (rootfs / "141-9.dmg.trustcache").write_bytes(b"another release")
        with patch.object(image.kb, "detect", return_value=image.kb.BUILDS["26C62"]):
            self.assertTrue(current("26C62"))
            self.assertFalse(current("26C91"))  # 27.3's kernel left in the work directory
        with patch.object(image.kb, "detect", return_value=image.kb.BUILDS["26C91"]):
            self.assertTrue(current("26C91"))
            (rootfs / names[1]).unlink()
            self.assertFalse(current("26C91"))  # one of this release's TrustCaches is missing
            (rootfs / names[1]).write_bytes(b"tc")
            self.assertFalse(image.extraction_is_current(work, downloads, rootfs, "26C91", []))
        with patch.object(image.kb, "detect", side_effect=ValueError("unknown kernelcache")):
            self.assertFalse(current("26C91"))
        source = Path(image.__file__).read_text().split("def build_boot")[1].split("def account_record")[0]
        self.assertNotIn('glob("*.trustcache")', source)  # only the TrustCaches the IPSW names are packed

    def test_profile_names(self) -> None:
        cfg = image.defaults()
        self.assertEqual(image.kernel_name(cfg), "rock-boot.img")
        cfg["log"] = True  # the same image; R3ID.TXT on BOOT turns the RAM log on
        self.assertEqual(image.kernel_name(cfg), "rock-boot.img")


class TestMaliAutostartFlag(unittest.TestCase):
    def test_on_by_default_and_needs_mali(self) -> None:
        # on since 2026-12-24: the Mali path is the board's normal renderer, the CPU fallback the exception
        cfg = image.defaults()
        self.assertTrue(cfg["graphics"]["autostart"] and cfg["graphics"]["mali"])
        cfg["graphics"].update(autostart=True, mali=False)
        with self.assertRaises(image.ConfigError):
            image.profiles.validate_settings(cfg)


class TestMacBuild(unittest.TestCase):
    def test_sudo_is_one_argument(self) -> None:
        with patch.object(image.sp, "run") as run:
            image.run(["echo", "x"], sudo=True)
        self.assertEqual(run.call_args.args[0], ["sudo", "echo", "x"])

    def test_prebuilt_bundle_is_committed_and_matches_its_cdhashes(self) -> None:
        bundle = ROOT / "prebuilt/rock3a-metal/MalumRock3aMetal.bundle"
        self.assertIn(str(bundle.relative_to(ROOT)), image.BUNDLES)
        self.assertEqual(image.BUNDLES[-1], str(bundle.relative_to(ROOT)))  # local builds win
        binary = (bundle / "Contents/MacOS/MalumRock3aMetal").read_bytes()
        self.assertEqual(binary[:4], bytes.fromhex("cafebabe"))  # arm64 + arm64e
        hashes = (bundle.parent / "CDHASHES.txt").read_text().split()
        self.assertEqual(hashes[0::2], ["arm64", "arm64e"])
        for cdhash in hashes[1::2]:
            self.assertRegex(cdhash, r"^[0-9a-f]{40}$")
        # besides the executable only the precompiled Mali programs (malum-metal/rock3a/mali/mfmali_cache.h)
        files = sorted(str(p.relative_to(bundle)) for p in bundle.rglob("*") if p.is_file())
        cache = [f for f in files if f.startswith("Contents/Resources/mali-cache/")]
        self.assertEqual(sorted(set(files) - set(cache)), ["Contents/Info.plist", "Contents/MacOS/MalumRock3aMetal"])
        for name in cache:
            self.assertRegex(Path(name).name, r"^[0-9a-f]{64}\.bin$")
            self.assertEqual((bundle / name).read_bytes()[:8], b"MFMC0001")

    def test_split_homebrew_lld_is_found(self) -> None:
        spec = importlib.util.spec_from_file_location("tc", ROOT / "scripts/rock3a-toolchain.py")
        tc = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(tc)
        with tempfile.TemporaryDirectory() as tmp:
            llvm, lld = Path(tmp, "llvm/bin"), Path(tmp, "lld/bin")
            for directory, names in ((llvm, ("clang", "llvm-objcopy", "llvm-nm", "llvm-ar")), (lld, ("ld.lld",))):
                directory.mkdir(parents=True)
                for name in names:
                    (directory / name).write_text("#!/bin/sh\n")
                    (directory / name).chmod(0o755)
            with patch.object(tc, "BREW", (str(llvm),)), patch.object(tc, "BREW_LLD", (str(lld),)), \
                    patch.object(tc.shutil, "which", return_value=None):
                self.assertEqual(tc.llvm_bin(), llvm)
                self.assertEqual(tc.lld_bin(llvm), lld)
                with patch.object(tc, "BIN", Path(tmp, "wrappers")):
                    path = tc.prepare()["PATH"].split(":")
                self.assertEqual(path[:3], [str(Path(tmp, "wrappers")), str(llvm), str(lld)])


if __name__ == "__main__":
    unittest.main()
