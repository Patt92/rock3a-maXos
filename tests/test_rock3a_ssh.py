"""Offline SSH provisioning against a disposable Data tree. No sudo, daemon or real disks."""
import contextlib
import os
from pathlib import Path
import plistlib
import runpy
import shutil
import stat
import subprocess as sp
import tempfile
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1]/'scripts'
H = runpy.run_path(str(SCRIPTS/'rock3a-ssh-helper.py'))
M = runpy.run_path(str(SCRIPTS/'rock3a-ssh.py'))


@unittest.skipUnless(Path('/usr/bin/ssh-keygen').is_file(), 'ssh-keygen missing')
class TestOfflineSSH(unittest.TestCase):
    def setUp(self):
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.ssh = self.root/'private/etc/ssh'
        self.conf = self.ssh/'sshd_config.d'
        self.db = self.root/'private/var/db/com.apple.xpc.launchd'
        self.conf.mkdir(parents=True)
        self.db.mkdir(parents=True)
        self.plist = self.db/H['PLIST']
        self.before = plistlib.dumps({'com.apple.WindowServer': True, 'keep': False})
        self.plist.write_bytes(self.before)
        self.plist.chmod(0o644)
        (self.ssh/'sshd_config').write_text('# Default\nInclude /etc/ssh/sshd_config.d/*\n')
        (self.conf/'100-macos.conf').write_text('UsePAM yes\n')
        self.user, self.pub = H['host_pair']()
        self.fds = [os.open(p, H['DIR']) for p in (self.ssh, self.conf, self.db)]
        for fd in self.fds:
            stack.callback(os.close, fd)

    def change(self, action, callback=lambda: None):
        return H['change'](*self.fds, action, self.pub, callback)

    def apple_defaults(self):
        (self.conf/'100-macos.conf').write_text(
            'UsePAM yes\nAcceptEnv LANG LC_*\nInclude /etc/ssh/crypto.conf\n')
        crypto = self.ssh/'crypto'
        crypto.mkdir()
        (crypto/'apple.conf').write_text('Ciphers ^aes128-gcm@openssh.com\nKexAlgorithms ^ecdh-sha2-nistp256\n'
                                         'MACs ^hmac-sha2-256-etm@openssh.com\n')
        (self.ssh/'crypto.conf').symlink_to('crypto/apple.conf')

    def test_apple_include_and_rollback(self):
        self.apple_defaults()
        self.assertEqual(self.change('check')['state'], 'ready')
        self.assertEqual(self.change('install')['state'], 'installed')
        self.assertEqual(self.change('undo')['state'], 'removed')
        self.assertEqual(os.readlink(self.ssh/'crypto.conf'), 'crypto/apple.conf')
        self.assertEqual(self.plist.read_bytes(), self.before)

    def test_apple_include_rejects_foreign_rules_and_links(self):
        self.apple_defaults()
        policy = self.ssh/'crypto/apple.conf'
        for rule in ('Match all', 'Include /etc/ssh/crypto.conf', 'AllowUsers=other', 'HostKey /tmp/key'):
            policy.write_text('# test\n'+rule+'\n')
            with self.assertRaisesRegex(ValueError, r'crypto/apple.conf:2'):
                self.change('install')
        policy.unlink()
        policy.symlink_to(self.plist)
        with self.assertRaises(OSError):
            self.change('check')
        alias = self.ssh/'crypto.conf'
        alias.unlink()
        alias.symlink_to('/etc/ssh/crypto/apple.conf')
        with self.assertRaises(ValueError):
            self.change('check')
        (self.conf/'100-macos.conf').write_text('UsePAM yes\nInclude /tmp/other\n')
        with self.assertRaisesRegex(ValueError, r'100-macos.conf:2.*include'):
            self.change('check')
        self.assertFalse((self.ssh/H['HOST']).exists())
        self.assertEqual(self.plist.read_bytes(), self.before)

    def test_roundtrip(self):
        self.assertEqual(self.change('check'), {'state': 'ready'})
        self.assertFalse((self.ssh/H['HOST']).exists())
        result = self.change('install')
        self.assertEqual(self.change('install'), result)
        self.assertEqual(self.change('check'), result)
        self.assertNotEqual(result['host'], self.pub.decode().strip())
        self.assertEqual((self.ssh/H['BACKUP']).read_bytes(), self.before)
        self.assertEqual(plistlib.loads(self.plist.read_bytes()), {**plistlib.loads(self.before), H['LABEL']: False})
        auth = (self.ssh/H['AUTH']).read_bytes()
        self.assertIn(b'restrict,pty ssh-ed25519 ', auth)
        self.assertIn(b'from="10.0.0.0/8,172.16.0.0/12,192.168.0.0/16"', auth)
        self.assertEqual(auth.count(b'\n'), 1)
        for name in (H['AUTH'], H['HOST'], H['BACKUP'], H['RECEIPT']):
            self.assertEqual(stat.S_IMODE((self.ssh/name).stat().st_mode), 0o600)
        self.assertEqual(self.change('undo'), {'state':'removed', 'host':result['host']})
        self.assertEqual(self.plist.read_bytes(), self.before)
        self.assertEqual(sorted(p.name for p in self.ssh.iterdir()), ['sshd_config', 'sshd_config.d'])
        self.assertEqual([p.name for p in self.conf.iterdir()], ['100-macos.conf'])

    def test_undo_preserves_other_overrides(self):
        self.change('install')
        self.plist.write_bytes(plistlib.dumps({'keep': True, H['LABEL']: False, 'extra': False}))
        self.change('undo')
        self.assertEqual(plistlib.loads(self.plist.read_bytes()), {'keep': True, 'extra': False})

    def test_changed_files_not_removed(self):
        self.change('install')
        (self.conf/H['CONFIG']).write_text('PasswordAuthentication no\n')
        with self.assertRaisesRegex(ValueError, 'Geänderte'):
            self.change('undo')
        self.assertTrue((self.ssh/H['AUTH']).exists())

    def test_no_overwrite_or_follow(self):
        target = self.ssh/H['AUTH']
        target.symlink_to(self.plist)
        with self.assertRaises(OSError):
            self.change('install')
        target.unlink()
        target.write_bytes(b'other key')
        with self.assertRaises(ValueError):
            self.change('install')
        self.assertEqual(target.read_bytes(), b'other key')
        self.assertEqual(self.plist.read_bytes(), self.before)
        with self.assertRaises(OSError):
            (self.root/'private/bad').symlink_to(self.ssh)
            with H['directory'](self.fds[0], ('../../bad',)):
                self.fail('accepted symlink')

    def test_existing_settings_and_bad_key(self):
        for key in (b'junk', b'ssh-ed25519 AAAA', b'command="x" '+self.pub):
            with self.assertRaises(ValueError):
                H['key'](key)
        for value in (True, False):
            self.plist.write_bytes(plistlib.dumps({H['LABEL']: value}))
            with self.assertRaises(ValueError):
                self.change('install')
        self.plist.write_bytes(self.before)
        (self.ssh/'sshd_config').write_text('PasswordAuthentication yes\nInclude /etc/ssh/sshd_config.d/*\n')
        with self.assertRaises(ValueError):
            self.change('install')
        self.assertFalse((self.ssh/H['HOST']).exists())

    def test_failed_install_rolls_back(self):
        for stop in range(1,8):
            calls = 0
            def fail():
                nonlocal calls
                calls += 1
                if calls == stop:
                    raise ValueError('volume changed')
            with self.assertRaisesRegex(ValueError, 'volume changed'):
                self.change('install', fail)
            self.assertEqual(self.plist.read_bytes(), self.before)
            self.assertEqual(self.change('check')['state'], 'ready')

    @unittest.skipUnless(shutil.which('sshd'), 'sshd missing')
    def test_effective_policy(self):
        self.change('install')
        config = self.root/'test_config'
        config.write_bytes(H['POLICY'].replace(b'/etc/ssh/rock3a_host_ed25519', bytes(self.ssh/H['HOST'])))
        output = sp.check_output([shutil.which('sshd'), '-T', '-f', config], text=True, timeout=10).lower().splitlines()
        for line in ('passwordauthentication no', 'kbdinteractiveauthentication no', 'allowusers root',
                     'authenticationmethods publickey', 'disableforwarding yes', 'usepam no',
                     'authorizedkeysfile /etc/ssh/rock3a_authorized_keys'):
            self.assertIn(line, output)

    def test_pin_and_client(self):
        local = self.root/'.ssh'/'malum-rock3a'
        known = local/'known_hosts'
        identity = local/'id_ed25519'
        with patch.dict(M['client'].__globals__, LOCAL=local, KNOWN=known, KEY=identity):
            M['safe_local']()
            identity.write_bytes(self.user)
            identity.chmod(0o600)
            host = self.change('install')['host']
            M['pin'](host)
            with self.assertRaises(ValueError):
                M['pin'](self.pub.decode().strip())
            cmd = M['client']('192.168.1.30')
            self.assertIn('StrictHostKeyChecking=yes',cmd)
            self.assertIn('HostKeyAlias=malum-rock3a',cmd)
            self.assertEqual(cmd[-1], 'root@192.168.1.30')
            for invalid in ('127.0.0.1','host','8.8.8.8','192.168.1.30;exit'):
                with self.assertRaises(ValueError):
                    M['client'](invalid)

    def test_wrong_device_refused(self):
        ids = ['disk42','11111111-1111-1111-1111-111111111111','22222222-2222-2222-2222-222222222222',
               'disk8s2','33333333-3333-3333-3333-333333333333']
        for internal, size in [(True,512000000000),(False,128000000000)]:
            with patch.dict(H['target'].__globals__, get=lambda *a: dict(DeviceIdentifier=ids[0],Internal=internal,
                            TotalSize=size,VirtualOrPhysical='Physical',WholeDisk=True)):
                with self.assertRaisesRegex(ValueError,'physische SSD'):
                    H['target'](ids)


if __name__ == '__main__':
    unittest.main()
