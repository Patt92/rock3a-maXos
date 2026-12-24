#!/usr/bin/env python3
"""Tests for build_nvme_image.provision_data (the headless Data-volume setup)."""
from __future__ import annotations

import ipaddress
import os
import plistlib
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "malum-xlate"))

import build_nvme_image as bni  # noqa: E402

KEY = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAITestKey jeff@macmini"


class TestValidateNtpServer(unittest.TestCase):
    def test_valid_servers(self) -> None:
        for host in ("time.apple.com", "pool.ntp.org", "0.us.pool.ntp.org", "192.168.1.1"):
            self.assertTrue(bni.validate_ntp_server(host), host)

    def test_invalid_servers(self) -> None:
        for host in ("", "-bad.host", "bad.host-", ".leading", "trailing.", "a..b", "time.apple.com;id", "a b"):
            self.assertFalse(bni.validate_ntp_server(host), host)


class TestProvisionDataHost(unittest.TestCase):
    """Non-root unit tests for provision_data (mocking os.chown so they run in Linux CI)."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.data = Path(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def disabled(self) -> dict:
        return plistlib.loads((self.data / "private/var/db/com.apple.xpc.launchd/disabled.plist").read_bytes())

    def test_ntp_server_configures_timed_and_netsetup(self) -> None:
        with mock.patch("os.chown"):
            bni.provision_data(self.data, None, None, "malum", "America/Chicago", "time.apple.com")
        self.assertEqual(
            self.disabled(),
            {**bni.DISABLED_SERVICES, **dict.fromkeys(bni.IDLE_DAEMONS, True), "com.apple.timed": False},
        )
        netsetup = plistlib.loads((self.data / "Library/LaunchDaemons/local.malum.netsetup.plist").read_bytes())
        self.assertEqual(
            netsetup["ProgramArguments"],
            [
                "/bin/sh",
                "-c",
                "/usr/sbin/networksetup -detectnewhardware; /usr/sbin/scutil --set ComputerName malum; "
                "/usr/sbin/scutil --set LocalHostName malum; /usr/sbin/scutil --set HostName malum; "
                "/usr/sbin/systemsetup -settimezone America/Chicago; "
                "/usr/sbin/systemsetup -setnetworktimeserver time.apple.com; "
                "/usr/sbin/systemsetup -setusingnetworktime on",
            ],
        )

    def test_language_sets_global_preferences(self) -> None:
        prefs_path = self.data / "Library/Preferences/.GlobalPreferences.plist"
        for language, locale in (("de-DE", "de_DE"), ("zh-Hans-CN", "zh-Hans_CN"), ("en", "en")):
            with self.subTest(language=language), mock.patch("os.chown"):
                bni.set_language(self.data, language)
                prefs = plistlib.loads(prefs_path.read_bytes())
                self.assertEqual((prefs["AppleLanguages"], prefs["AppleLocale"]), ([language], locale))
                self.assertEqual(prefs_path.stat().st_mode & 0o777, 0o644)
        prefs_path.write_bytes(plistlib.dumps({"AppleMeasurementUnits": "Centimeters"}))
        with mock.patch("os.chown"):
            bni.set_language(self.data, "de-DE")
        self.assertEqual(plistlib.loads(prefs_path.read_bytes())["AppleMeasurementUnits"], "Centimeters")
        for bad in ("de_DE", "german", "de-DE; true"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                bni.set_language(self.data, bad)

    def test_no_ntp_omits_timed_override_and_ntp_commands(self) -> None:
        with mock.patch("os.chown"):
            bni.provision_data(self.data, None, None, ntp_server=None)
        self.assertNotIn("com.apple.timed", self.disabled())
        netsetup = plistlib.loads((self.data / "Library/LaunchDaemons/local.malum.netsetup.plist").read_bytes())
        self.assertEqual(netsetup["ProgramArguments"], ["/bin/sh", "-c", "/usr/sbin/networksetup -detectnewhardware"])

    def test_graphics_keeps_window_server_and_sshd_without_root_key(self) -> None:
        with mock.patch("os.chown"):
            bni.provision_data(self.data, None, None, ntp_server=None, enable_sshd=True, graphics=True)
        disabled = self.disabled()
        self.assertNotIn("com.apple.WindowServer", disabled)
        self.assertNotIn("com.apple.DumpPanic", disabled)
        self.assertFalse(disabled["com.openssh.sshd"])
        self.assertTrue(disabled["com.apple.mobileactivationd"])
        self.assertFalse((self.data / "private/var/root/.ssh").exists())
        self.assertEqual((self.data / "private/etc/ssh/sshd_config.d/000-malum.conf").read_text(), "UsePAM no\n")


class TestBootCommand(unittest.TestCase):
    GUID = "1b4e28ba-2fa1-11d2-883f-0016d3cca427"

    def test_renders_the_repository_template(self) -> None:
        line = bni.boot_command(bni.CMDLINE_TEMPLATE.read_text(), self.GUID)
        self.assertEqual(line, f"root=PARTUUID={self.GUID.upper()}\n")

    def test_rejects_bad_templates_and_guids(self) -> None:
        for template in ("root=/dev/disk0s2", "a root=PARTUUID={root_uuid}\nb", "root=PARTUUID={root_uuid} root=x",
                         "root=PARTUUID={root_uuid} {root_uuid}"):
            with self.assertRaises(ValueError, msg=template):
                bni.boot_command(template, self.GUID)
        with self.assertRaises(ValueError):
            bni.boot_command("root=PARTUUID={root_uuid}", "not-a-guid")

    def test_parser_defaults_keep_the_old_cli(self) -> None:
        args = bni.build_parser().parse_args([])
        self.assertEqual((args.size, args.out, args.boot_dir, args.account), ("48g", Path("build/work/malum-nvme.img"),
                                                                              None, None))
        self.assertFalse(args.no_xart_role)
        self.assertFalse(args.require_group)


@unittest.skipUnless(os.geteuid() == 0, "chowns to root")
class TestProvisionData(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.data = Path(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def disabled(self, name: str = "disabled.plist") -> dict:
        return plistlib.loads((self.data / "private/var/db/com.apple.xpc.launchd" / name).read_bytes())

    def test_ssh_and_static_ip(self) -> None:
        bni.provision_data(self.data, KEY, ipaddress.IPv4Interface("10.0.2.250/24"), "malum", "America/Chicago")
        self.assertEqual(self.disabled(), {"com.apple.WindowServer": True, "com.apple.DumpPanic": True,
                                           **dict.fromkeys(bni.IDLE_DAEMONS, True), "com.openssh.sshd": False})
        self.assertEqual(self.disabled("disabled.501.plist"), dict.fromkeys(bni.IDLE_AGENTS, True))
        # No SEP, so these can't work on the Pi: mobileactivationd aborts on launch, intelligenceplatformd is jetsammed
        self.assertTrue(self.disabled()["com.apple.mobileactivationd"])
        self.assertTrue(self.disabled("disabled.501.plist")["com.apple.intelligenceplatformd"])
        keys = self.data / "private/var/root/.ssh/authorized_keys"
        self.assertEqual(keys.read_text(), KEY + "\n")
        self.assertEqual(keys.stat().st_mode & 0o777, 0o600)
        self.assertEqual(keys.parent.stat().st_mode & 0o777, 0o700)
        self.assertEqual((self.data / "private/etc/ssh/sshd_config.d/000-malum.conf").read_text(), "UsePAM no\n")
        daemon = plistlib.loads((self.data / "Library/LaunchDaemons/local.malum.en0.plist").read_bytes())
        self.assertEqual(daemon["ProgramArguments"],
                         ["/sbin/ifconfig", "en0", "inet", "10.0.2.250", "netmask", "255.255.255.0", "alias"])
        self.assertTrue(daemon["RunAtLoad"])
        netsetup = plistlib.loads((self.data / "Library/LaunchDaemons/local.malum.netsetup.plist").read_bytes())
        self.assertEqual(netsetup["ProgramArguments"], ["/bin/sh", "-c",
                         "/usr/sbin/networksetup -detectnewhardware; /usr/sbin/scutil --set ComputerName malum; "
                         "/usr/sbin/scutil --set LocalHostName malum; /usr/sbin/scutil --set HostName malum; "
                         "/usr/sbin/systemsetup -settimezone America/Chicago"])

    def test_keeps_existing_overrides_and_skips_optional_parts(self) -> None:
        path = self.data / "private/var/db/com.apple.xpc.launchd/disabled.plist"
        path.parent.mkdir(parents=True)
        path.write_bytes(plistlib.dumps({"com.apple.ftpd": True}))
        bni.provision_data(self.data, None, None)
        self.assertEqual(self.disabled(), {"com.apple.ftpd": True, "com.apple.WindowServer": True,
                                           "com.apple.DumpPanic": True, **dict.fromkeys(bni.IDLE_DAEMONS, True)})
        self.assertFalse((self.data / "private/var/root/.ssh").exists())
        self.assertEqual([f.name for f in (self.data / "Library/LaunchDaemons").iterdir()],
                         ["local.malum.netsetup.plist"])




class TestFipsStub(unittest.TestCase):
    """The image builder keeps the documented cc_fips_test replacement (malum-xlate/README.md)."""

    ROOT = Path(__file__).resolve().parent.parent

    def test_stub_is_installed_and_original_kept(self) -> None:
        source = (self.ROOT / "malum-xlate" / "build_nvme_image.py").read_text()
        self.assertIn('fips = sys_mnt / "usr/libexec/cc_fips_test"', source)
        self.assertIn('run("mv", str(fips), f"{fips}.orig")', source)
        self.assertIn('run("cp", str(sys_mnt / "usr/bin/true"), str(fips))', source)
        # 27.3 force-enables mobileactivationd, which crashes without a SEP.
        self.assertIn('activation = sys_mnt / "usr/libexec/mobileactivationd"', source)
        self.assertIn('run("cp", str(sys_mnt / "usr/bin/true"), str(activation))', source)
        self.assertIn("com.apple.mobileactivationd", source)  # still disabled for 26B131
        readme = (self.ROOT / "malum-xlate" / "README.md").read_text()
        self.assertIn("replaces `/usr/libexec/cc_fips_test` with `/usr/bin/true`", readme)


class TestServicesAndSleep(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.data, self.system = Path(self.tmp.name, "data"), Path(self.tmp.name, "system")
        for kind, name, label in (("LaunchAgents", "com.apple.homed", "com.apple.homed"),
                                  ("LaunchAgents", "com.apple.icloud.findmy", "com.apple.findmy.findmylocateagent"),
                                  ("LaunchDaemons", "com.apple.modelmanagerd", "com.apple.modelmanagerd"),
                                  ("LaunchAgents", "com.apple.rapportd", "com.apple.rapportd"),
                                  ("LaunchDaemons", "com.apple.rapportd", "com.apple.rapportd")):
            path = self.system / "System/Library" / kind / f"{name}.plist"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(plistlib.dumps({"Label": label}, fmt=plistlib.FMT_BINARY))
        (self.system / "System/Library/LaunchAgents/broken.plist").write_bytes(b"not a plist")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def overrides(self, name: str) -> dict:
        return plistlib.loads((self.data / "private/var/db/com.apple.xpc.launchd" / name).read_bytes())

    def test_labels_go_to_the_domain_that_ships_them(self) -> None:
        with mock.patch("os.chown"), mock.patch("builtins.print"):
            bni.provision_data(self.data, None, None, ntp_server=None, graphics=True)
            before = self.overrides("disabled.plist"), self.overrides("disabled.501.plist")
            missing = bni.disable_services(self.data, self.system, [
                "com.apple.homed", "com.apple.findmy.findmylocateagent", "com.apple.modelmanagerd",
                "com.apple.rapportd", "com.apple.not.in.this.release"])
        self.assertEqual(missing, ["com.apple.not.in.this.release"])
        # the label counts, not the file name; what provision_data disabled stays
        self.assertEqual(self.overrides("disabled.501.plist"), {
            **before[1], "com.apple.homed": True, "com.apple.findmy.findmylocateagent": True,
            "com.apple.rapportd": True})
        self.assertEqual(self.overrides("disabled.plist"),
                         {**before[0], "com.apple.modelmanagerd": True, "com.apple.rapportd": True})

    def test_plist_expat_rejects_is_read_through_plutil_or_reported(self) -> None:
        # 26C91 ships a LaunchAgents plist whose XML declaration expat rejects ("not well-formed: line 1,
        # column 14"); launchd and plutil read it. The build must not stop there.
        odd = self.system / "System/Library/LaunchAgents/com.apple.odd.plist"
        odd.write_bytes(b'<?xml version=1.0?><plist><dict><key>Label</key><string>com.apple.odd</string></dict></plist>')
        good = plistlib.dumps({"Label": "com.apple.odd"})
        agents = self.system / "System/Library/LaunchAgents"
        with mock.patch.object(bni, "PLUTIL", self.system / "no-plutil"), mock.patch("builtins.print") as out:
            self.assertNotIn("com.apple.odd", bni.launchd_labels(agents))
        self.assertTrue(any("skipping unreadable com.apple.odd.plist" in str(c) for c in out.call_args_list))
        plutil = self.system / "plutil"
        plutil.write_bytes(b"")
        done = subprocess.CompletedProcess([], 0, stdout=good, stderr=b"")
        with mock.patch.object(bni, "PLUTIL", plutil), mock.patch.object(bni.subprocess, "run", return_value=done), \
                mock.patch("builtins.print"):
            self.assertIn("com.apple.odd", bni.launchd_labels(agents))

    def test_feature_flags_are_switched_off_per_domain(self) -> None:
        domain = self.data / "Library/Preferences/FeatureFlags/Domain"
        domain.mkdir(parents=True)
        (domain / "BluetoothFeatures.plist").write_bytes(plistlib.dumps(
            {"Other": {"Enabled": True}, "SmartRoutingMacOS": {"Enabled": True, "Note": 1}}))
        with mock.patch("os.chown"), mock.patch("builtins.print"):
            bni.disable_feature_flags(self.data, ["BluetoothFeatures/SmartRoutingMacOS", "MediaExperience/Some_Flag",
                                                  "BluetoothFeatures/Second"])
        self.assertEqual(plistlib.loads((domain / "BluetoothFeatures.plist").read_bytes()), {
            "Other": {"Enabled": True}, "SmartRoutingMacOS": {"Enabled": False, "Note": 1},
            "Second": {"Enabled": False}})
        self.assertEqual(plistlib.loads((domain / "MediaExperience.plist").read_bytes()),
                         {"Some_Flag": {"Enabled": False}})
        self.assertEqual(domain.stat().st_mode & 0o777, 0o755)
        for bad in ("NoSlash", "A/../B", "A/B/C", "/Flag", "Domain/"):
            with self.subTest(bad=bad), mock.patch("os.chown"), self.assertRaises(SystemExit):
                bni.disable_feature_flags(self.data, [bad])

    def test_no_sleep_keeps_other_power_settings(self) -> None:
        path = self.data / "Library/Preferences/com.apple.PowerManagement.plist"
        path.parent.mkdir(parents=True)
        path.write_bytes(plistlib.dumps({"AC Power": {"Display Sleep Timer": 10, "System Sleep Timer": 1,
                                                      "TCPKeepAlivePref": 1}}))
        with mock.patch("os.chown"), mock.patch("builtins.print"):
            bni.disable_sleep(self.data)
        self.assertEqual(plistlib.loads(path.read_bytes()), {"AC Power": {
            "TCPKeepAlivePref": 1, "Display Sleep Timer": 0, "System Sleep Timer": 0, "Disk Sleep Timer": 0,
            "DarkWakeBackgroundTasks": 0}})

    def test_no_sleep_without_an_existing_file(self) -> None:
        with mock.patch("os.chown"), mock.patch("builtins.print"):
            bni.disable_sleep(self.data)
        prefs = plistlib.loads((self.data / "Library/Preferences/com.apple.PowerManagement.plist").read_bytes())
        self.assertEqual(prefs, {"AC Power": bni.NO_SLEEP})

    def test_login_wallpaper_goes_under_the_account_uuid(self) -> None:
        guid = "2B493C47-23D2-46EC-9165-B0D78851BFA5"
        account = Path(self.tmp.name, "account.plist")
        account.write_bytes(plistlib.dumps({"name": ["user"], "uid": ["501"], "generateduid": [guid]}))
        heic = self.system / "System/Library/Wallpapers/.default/DefaultAerial.heic"
        heic.parent.mkdir(parents=True)
        heic.write_bytes(b"heic")
        link = self.system / "System/Library/CoreServices/DefaultDesktop.heic"
        link.parent.mkdir(parents=True)
        link.symlink_to("/System/Library/Wallpapers/.default/DefaultAerial.heic")  # absolute, as macOS ships it

        def sips(*cmd: str) -> str:
            self.assertEqual(cmd[:5], ("sips", "-s", "format", "png", str(heic)))
            Path(cmd[cmd.index("--out") + 1]).write_bytes(b"png")
            return ""

        with mock.patch("os.chown"), mock.patch("builtins.print"), mock.patch.object(bni, "run", side_effect=sips):
            bni.install_login_wallpaper(self.data, self.system, account)
        picture = self.data / "private/var/db/Wallpapers" / guid / "Wallpaper.png"
        self.assertEqual(picture.read_bytes(), b"png")
        self.assertEqual(picture.stat().st_mode & 0o777, 0o644)
        self.assertEqual(picture.parent.stat().st_mode & 0o777, 0o755)

    def test_login_wallpaper_without_a_default_picture_stops(self) -> None:
        account = Path(self.tmp.name, "account.plist")
        account.write_bytes(plistlib.dumps({"name": ["user"], "uid": ["501"],
                                            "generateduid": ["2B493C47-23D2-46EC-9165-B0D78851BFA5"]}))
        with self.assertRaises(SystemExit):
            bni.install_login_wallpaper(self.data, self.system, account)

    def test_arguments(self) -> None:
        self.assertTrue(bni.build_parser().parse_args(["--login-wallpaper"]).login_wallpaper)
        args = bni.build_parser().parse_args([])
        self.assertEqual((args.disable_services, args.no_sleep), ("", False))
        args = bni.build_parser().parse_args(["--disable-services", "a.b,c.d", "--no-sleep"])
        self.assertEqual((args.disable_services, args.no_sleep), ("a.b,c.d", True))
        self.assertEqual(bni.build_parser().parse_args([]).feature_flags_off, "")
        self.assertEqual(bni.build_parser().parse_args(["--feature-flags-off", "A/B"]).feature_flags_off, "A/B")


class TestApfsGrow(unittest.TestCase):
    def test_daemon_grows_once_after_boot(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(bni.os, "chown"), mock.patch("builtins.print"):
            bni.install_apfs_grow(Path(tmp))
            path = Path(tmp, "Library/LaunchDaemons", bni.APFS_GROW + ".plist")
            daemon = plistlib.loads(path.read_bytes())
        self.assertTrue(daemon["RunAtLoad"])
        script = daemon["ProgramArguments"][2]
        self.assertIn("resizeContainer", script)
        self.assertIn(bni.APFS_GROW_MARKER, script)  # marker: runs once
        self.assertIn("not the last partition", script)  # never touches a drive where iSC still follows
        import subprocess
        self.assertEqual(subprocess.run(["sh", "-n", "-c", script]).returncode, 0)


class TestMaliAutostart(unittest.TestCase):
    def test_daemon_creates_the_opt_in_file_and_spares_logged_in_sessions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(bni.os, "chown"), mock.patch("builtins.print"):
            bni.install_mali_autostart(Path(tmp))
            path = Path(tmp, "Library/LaunchDaemons", bni.MALI_AUTOSTART + ".plist")
            daemon = plistlib.loads(path.read_bytes())
        self.assertTrue(daemon["RunAtLoad"])
        script = daemon["ProgramArguments"][2]
        self.assertTrue(script.startswith("touch /private/tmp/malum_mali_on;"))
        self.assertIn("stat -f %Su /dev/console)\" = root ]", script)  # kickstart only at the login window
        import subprocess
        self.assertEqual(subprocess.run(["sh", "-n", "-c", script]).returncode, 0)

    def test_needs_a_metal_bundle(self) -> None:
        args = bni.build_parser().parse_args(["--mali-autostart"])
        self.assertTrue(args.mali_autostart)
        self.assertIsNone(args.metal_bundle)


class TestInstallBundle(unittest.TestCase):
    def test_rock3a_bundle_turns_on_windowserver_metal(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bundle = Path(tmp, "MalumRock3aMetal.bundle")
            (bundle / "Contents/MacOS").mkdir(parents=True)
            (bundle / "Contents/MacOS/MalumRock3aMetal").write_bytes(b"\xca\xfe\xba\xbe")
            data = Path(tmp, "data")

            def fake_run(*cmd):
                if cmd[0] == "ditto":
                    import shutil
                    shutil.copytree(cmd[1], cmd[2])

            with mock.patch.object(bni, "run", side_effect=fake_run), mock.patch.object(bni.os, "chown"), \
                    mock.patch("builtins.print"):
                bni.install_bundle(bundle, data)
            self.assertTrue((data / bni.WS_METAL_OPT_IN).is_file())
        src = (Path(__file__).resolve().parents[1] / "malum-metal/rock3a/cpu/CpuDevice.m").read_text()
        self.assertIn('"/' + bni.WS_METAL_OPT_IN + '"', src)


if __name__ == "__main__":
    unittest.main()
