"""Exercise the local CLI without a build, mounted disk, SSH connection or real credentials."""
from __future__ import annotations

import base64
import contextlib
import io
import json
import os
import plistlib
import runpy
import stat
import subprocess as sp
import sys
import tempfile
import unittest
import zipfile
from argparse import Namespace
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'scripts'), str(ROOT / 'malum-xlate')]
import rock3a_config as config  # noqa: E402
import rock3a_logs as logs  # noqa: E402


class LocalTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.path = self.folder / 'example.json'
        self.env = patch.dict(os.environ, {'MALUM_PASSWORD': ''})
        self.env.start()
        self.addCleanup(self.env.stop)

    def cli(self, *args, answers=''):
        return sp.run([ROOT / 'rock3a-image', '--config', self.path, *args], input=answers,
                      cwd=self.folder, capture_output=True, text=True, timeout=15)


class ProfileTests(LocalTest):
    def test_dialog_save_cancel_and_decline_overwrite(self):
        self.assertNotEqual(self.cli('configure', answers='\n').returncode, 0)
        self.assertFalse(self.path.exists())
        result = self.cli('configure', answers='\n' * 30)
        self.assertEqual(result.returncode, 0, result.stderr)
        original = self.path.read_bytes()
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o600)
        self.assertEqual(json.loads(original)['account']['password'], config.default_password())
        result = self.cli('configure', answers='new.ipsw\n' + '\n' * 30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.path.read_bytes(), original)

    def test_dialog_switches_independent(self):
        # ipsw, out, size, host, zone, language, skip, name, full name, auto-login, ssh, verbose, log, fetch,
        # bootfb, metal, 50 Hz, OTG host, sleep, screen saver, save
        answers = ['', '', '', '', '', 'en-US', 'j', 'lab', 'Lab', 'n', 'n', 'j', 'n', 'j', 'n', 'n', 'n', 'n', 'j',
                   'j', 'j']
        result = self.cli('configure', answers='\n'.join(answers) + '\n')
        self.assertEqual(result.returncode, 0, result.stderr)
        cfg = config.read_profile(self.path)
        self.assertTrue(cfg['verbose'] and cfg['fetch_logs'])
        self.assertFalse(cfg['log'] or cfg['ssh']['enabled'] or cfg['usb']['otg_host'])
        self.assertFalse(any(v for k, v in cfg['graphics'].items() if k != 'hdmi_hz'))
        self.assertEqual(cfg['graphics']['hdmi_hz'], 60)
        self.assertEqual((cfg['account']['name'], cfg['account']['full_name']), ('lab', 'Lab'))
        self.assertEqual(cfg['language'], 'en-US')
        self.assertTrue(cfg['power']['sleep'] and cfg['power']['screensaver'])
        self.assertEqual(len(cfg['services']['disabled']), 50)  # edited in the file, not asked

    def test_setup_dialog_drops_auto_login_without_promoting_user_ssh(self):
        self.path.write_text('{"account":{"auto_login":true},"ssh":{"enabled":true}}')
        self.assertTrue(config.read_profile(self.path)['skip_setup'])  # legacy profile
        # skip_setup no, then no root SSH; the rest keeps the defaults; save
        result = self.cli('configure', answers='\n' * 6 + 'n\n' + 'n\n' + '\n' * 14 + 'j\n')
        self.assertEqual(result.returncode, 0, result.stderr)
        cfg = config.read_profile(self.path)
        self.assertFalse(cfg['skip_setup'])
        self.assertFalse(cfg['account']['auto_login'] or cfg['ssh']['enabled'] or cfg['ssh']['root'])
        self.assertNotIn('Lokales Administratorkonto', result.stdout)
        self.assertIn('kein vorab angelegtes Konto', result.stdout)

    def test_disabled_service_labels(self):
        self.assertFalse(config.defaults()['power']['sleep'] or config.defaults()['power']['screensaver'])
        for labels in ([], ['com.apple.homed'], ['com.apple.contacts.donation-agent', 'com.apple.parsec-fbf']):
            with self.subTest(labels=labels):
                config.validate_settings(config.merge(config.defaults(), {'services': {'disabled': labels}}))
        for labels in (['com.apple.homed'] * 2, ['a b'], ['x;reboot'], [''], [7], ['-x'],
                       [f'com.example.s{i}' for i in range(257)]):
            with self.subTest(labels=labels), self.assertRaises(config.ConfigError):
                config.validate_settings(config.merge(config.defaults(), {'services': {'disabled': labels}}))
        with self.assertRaises(config.ConfigError):
            config.merge(config.defaults(), {'services': {'disabled': 'com.apple.homed'}})
        self.assertEqual(config.defaults()['services']['feature_flags_off'], ['BluetoothFeatures/SmartRoutingMacOS'])
        for flags in ([], ['A/B'], ['MediaExperience/Some_Flag', 'BluetoothFeatures/SmartRoutingMacOS']):
            with self.subTest(flags=flags):
                config.validate_settings(config.merge(config.defaults(), {'services': {'feature_flags_off': flags}}))
        for flags in (['A/B', 'A/B'], ['NoSlash'], ['A/B/C'], ['A/..'], ['A b/C'], [3], [''],
                      [f'D/F{i}' for i in range(65)]):
            with self.subTest(flags=flags), self.assertRaises(config.ConfigError):
                config.validate_settings(config.merge(config.defaults(), {'services': {'feature_flags_off': flags}}))
        with self.assertRaises(config.ConfigError):
            config.merge(config.defaults(), {'power': {'sleep': 0}})

    def test_language_tags(self):
        for tag in ('de-DE', 'en-US', 'en', 'zh-Hans-CN', 'es-419', ''):
            with self.subTest(tag=tag):
                config.validate_settings(config.merge(config.defaults(), {'language': tag}))
        for tag in ('de_DE', 'German', 'de-de', 'DE', 'de-DE; rm'):
            with self.subTest(tag=tag), self.assertRaises(config.ConfigError):
                config.validate_settings(config.merge(config.defaults(), {'language': tag}))

    def test_setup_rejects_conflicting_account_options(self):
        for options in ({'account': {'auto_login': True}}, {'account': {'password': 'fixture'}},
                        {'ssh': {'enabled': True, 'root': False}}):
            with self.subTest(options=options), self.assertRaises(config.ConfigError):
                config.validate_settings(config.merge(config.defaults(), {'skip_setup': False, **options}))
        with self.assertRaises(config.ConfigError):
            config.merge(config.defaults(), {'skip_setup': 'false'})

    def test_no_password_echo_or_silent_loss(self):
        cfg = config.defaults()
        cfg['account']['password'] = 'fixture-not-a-credential'
        self.path.write_text(json.dumps(cfg))
        self.path.chmod(0o600)
        result = self.cli('configure', answers='\n' * 30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn(cfg['account']['password'], result.stdout + result.stderr)
        self.assertEqual(config.read_profile(self.path), cfg)

    def test_bad_config_types_and_duplicate_keys(self):
        for raw in ('[]', '{"log":1}', '{"graphics":{"present_test":"false"}}',
                    '{"ssh":{"root":"false"}}', '{"log":true,"log":false}', '{"account":null}'):
            with self.subTest(raw=raw), self.assertRaises(config.ConfigError):
                self.path.write_text(raw)
                config.read_profile(self.path)
        for changes in ({'size': '0g'}, {'size': '23g'}, {'out': '/dev/disk1'}, {'out': 'images/boot/a.img'},
                        {'graphics': {'bootfb': False}}, {'ssh': {'enabled': False, 'root': True}},
                        {'graphics': {'hdmi_hz': 55}}, {'graphics': {'metal': False}},
                        {'account': {'full_name': ''}}):
            with self.subTest(changes=changes), self.assertRaises(config.ConfigError):
                config.validate_settings(config.merge(config.defaults(), changes))

    def test_preflight_has_no_build_side_effect(self):
        ipsw = self.folder / 'test.ipsw'
        with zipfile.ZipFile(ipsw, 'w') as archive:
            archive.writestr('BuildManifest.plist', plistlib.dumps({'ProductVersion': '27.3.1',
                                                                    'ProductBuildVersion': '26C91'}))
        cfg = config.defaults()
        cfg.update(ipsw=str(ipsw), out=str(self.folder / 'out/test.img'))
        config.save_profile(self.path, cfg)
        profile = config.load_config(self.path)
        tc = {'GNU': ['cc'], 'prepare': lambda: self.fail('generated wrappers')}
        with patch.object(config.runpy, 'run_path', return_value=tc), patch.object(config.shutil, 'which', return_value='ok'), \
                patch.object(config.shutil, 'disk_usage', return_value=Namespace(free=200 << 30)), \
                patch.object(config.sys, 'platform', 'linux'), patch('ctypes.util.find_library', return_value='liblzfse'), \
                patch.dict(os.environ, {'MALUM_LZFSE_SO': ''}), contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(config.check(profile, None, self.folder), 0)
            self.assertFalse((self.folder / 'out').exists())
            (self.folder / 'boot.scr').touch()
            (self.folder / 'R3ID.TXT').write_bytes(b'x' * 32)  # a logging profile's BOOT files, this one logs nothing
            self.assertNotEqual(config.check(profile, None, self.folder), 0)
            (self.folder / 'R3ID.TXT').unlink()  # the boot script stops without the token
            self.assertNotEqual(config.check(profile, None, self.folder), 0)

    @unittest.skipUnless(Path('/usr/bin/ssh-keygen').is_file(), 'needs OpenSSH')
    def test_public_keys_only(self):
        pub = b'ssh-ed25519 ' + base64.b64encode(b'\0\0\0\x0bssh-ed25519\0\0\0\x20' + bytes(range(32))) + b' test\n'
        restricted = b'from="192.168.0.0/16,10.0.0.0/8",restrict,pty ' + pub
        for good in (pub, pub * 2, restricted + b'# comment\n' + pub):
            self.path.write_bytes(good)
            config.public_key(self.path)
        for bad in (b'ssh-ed25519 invalid', b'not a public key', b'', b'-----BEGIN OPENSSH ' + b'PRIVATE' + b' KEY-----\n',
                    pub.replace(b' test', b'\0'), b'restrict\n'):
            self.path.write_bytes(bad)
            with self.assertRaises(config.ConfigError):
                config.public_key(self.path)


class LogTests(LocalTest):
    def setUp(self):
        super().setUp()
        self.out = self.folder / 'logs'
        self.boot = self.folder / 'BOOT'
        self.data = self.boot / 'R3LOG'
        self.data.mkdir(parents=True)
        self.args = Namespace(config=self.path, boot=self.boot, ssh=None, identity=None, known_hosts=None,
                              user=None, host_alias=None)
        self.display = contextlib.redirect_stdout(io.StringIO())
        self.display.__enter__()
        self.addCleanup(self.display.__exit__, None, None, None)

    def test_ram_copy_and_decode_are_local_and_repeatable(self):
        decoder = runpy.run_path(str(ROOT / 'scripts/rock3a-mlog-read.py'))
        layout = decoder['DEFAULT_LAYOUT']
        (self.boot / 'MLOGLAYOUT.JSON').write_text(json.dumps(layout))
        (self.data / 'MLOG.BIN').write_bytes(bytes(layout['mlog']['size']))
        (self.data / 'U4BOOTI.TXT').write_bytes(b'keep')
        before = {p: p.read_bytes() for p in self.boot.rglob('*') if p.is_file()}
        for _ in range(2):
            self.assertEqual(logs.collect(self.args, self.out), 0)
        self.assertEqual(len(list(self.out.iterdir())), 2)
        for folder in self.out.iterdir():
            self.assertEqual(stat.S_IMODE(folder.stat().st_mode), 0o700)
            self.assertTrue((folder / 'MLOG.TXT').is_file())
            self.assertTrue((folder / 'MLOGLAYOUT.JSON').is_file())
            self.assertNotIn('U4BOOTI.TXT', [x.name for x in folder.iterdir()])
        self.assertEqual(before, {p: p.read_bytes() for p in self.boot.rglob('*') if p.is_file()})

    def test_missing_truncated_and_linked_dumps(self):
        dump = self.data / 'MLOG.BIN'
        for kind in ('missing', 'short', 'link'):
            if kind == 'short':
                dump.write_bytes(b'x')
            if kind == 'link':
                dump.unlink()
                dump.symlink_to(self.path)
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                logs.collect(self.args, self.out)
            self.assertFalse(list(self.out.iterdir()))

    def test_setup_requires_explicit_log_user(self):
        self.path.write_text('{"skip_setup":false,"fetch_logs":true,"ssh":{"enabled":false,"root":false}}')
        self.args.ssh = '192.168.1.50'
        with self.assertRaisesRegex(ValueError, '--user'):
            logs.ssh_client(self.args)
        self.args.user = 'lab'
        self.assertEqual(logs.ssh_client(self.args)[-1], 'lab@192.168.1.50')

    def test_root_keys_mean_the_root_user(self):
        self.path.write_text('{"fetch_logs":true}')  # the template installs the keys for root
        self.args.ssh = '192.168.1.50'
        self.assertEqual(logs.ssh_client(self.args)[-1], 'root@192.168.1.50')

    def test_no_ssh_without_opt_in_or_valid_target(self):
        self.args.boot = None
        self.args.ssh = '192.168.1.50'
        with patch.object(logs.subprocess, 'run') as command:
            for opts in ({}, {'fetch_logs': 'false'}):
                self.path.write_text(json.dumps(opts))
                with self.assertRaises(ValueError):
                    logs.collect(self.args, self.out)
            self.path.write_text('{"fetch_logs":true}')
            for address in ('8.8.8.8', '127.0.0.1', '192.168.1.50;ls'):
                self.args.ssh = address
                with self.assertRaises(ValueError):
                    logs.collect(self.args, self.out)
            command.assert_not_called()

    def test_ssh_only_copies_nonempty_logs_and_fails_closed(self):
        self.path.write_text('{"fetch_logs":true,"account":{"name":"lab"},"ssh":{"root":false}}')
        self.args.boot = None
        self.args.ssh = '192.168.1.50'
        ok = sp.CompletedProcess([], 0, b'diagnostic')
        missing = sp.CompletedProcess([], 44)
        with patch.object(logs.subprocess, 'run', side_effect=[ok] + [missing] * (len(logs.GRAPHICS) - 1)) as ssh:
            logs.collect(self.args, self.out)
            args = ssh.call_args.args[0]
            self.assertIn('lab@192.168.1.50', args)
            self.assertIn('StrictHostKeyChecking=yes', args)
            self.assertIn('ForwardAgent=no', args)
            self.assertNotIn('MALUM_PASSWORD', ssh.call_args.kwargs['env'])
            self.assertEqual(ssh.call_count, len(logs.GRAPHICS))
        first, = self.out.iterdir()
        self.assertEqual((first / logs.GRAPHICS[0]).read_bytes(), ok.stdout)
        with patch.object(logs.subprocess, 'run', side_effect=[ok, sp.CompletedProcess([], 255)]), \
                self.assertRaisesRegex(ValueError, 'SSH-Fehler'):
            logs.collect(self.args, self.out)
        self.assertEqual(list(self.out.iterdir()), [first])
