"""Mac sender orchestration. No device, real SSH or network in these tests."""
import hashlib
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch


class ProgramTest(unittest.TestCase):
    def setUp(self):
        path = Path(__file__).resolve().parents[1]/'scripts/rock3a-programm.py'
        self.sender = runpy.run_path(str(path))
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.binary = Path(self.tmp.name)/'rock3a-present'
        self.binary.write_bytes(b'local-test-fixture')
        self.calls = []
        # Never use the developer's SSH identity in a mocked transport test.
        home = patch.object(Path, 'home', return_value=Path(self.tmp.name))
        home.start()
        self.addCleanup(home.stop)
        mock = patch.dict(self.sender['test'].__globals__, run=lambda cmd, **kw: self.calls.append((cmd, kw)))
        mock.start()
        self.addCleanup(mock.stop)

    def test_local_only(self):
        self.assertEqual(self.sender['build'](self.binary.parent), self.binary)
        self.assertEqual([cmd[0] for cmd, _ in self.calls], ['/usr/bin/xcrun', '/usr/bin/codesign', self.binary])
        self.assertEqual(self.calls[-1][0][-1], '--local')

    def test_cpu_uses_local_sdk_and_checks_before_board(self):
        self.sender['build'](self.binary.parent, cpu=True)
        self.assertIn('-DR3_CPU', self.calls[0][0])
        self.assertEqual(self.calls[-1][0], [self.binary, '--local'])
        self.assertEqual(len(self.calls), 3)

    def test_requires_explicit_private_ip(self):
        for ip in ('', '127.0.0.1', '::1', '8.8.8.8', '10.0.0.1;exit', '-oProxyCommand=x', 'host'):
            with self.subTest(ip=ip), self.assertRaises(ValueError):
                self.sender['test'](self.binary, ip)
        self.assertEqual(self.calls, [])

    def test_remote_sequence(self):
        self.sender['test'](self.binary, '192.168.10.11')
        self.assertEqual(len(self.calls), 2)
        for cmd, _ in self.calls:
            self.assertEqual(cmd[-2], 'root@192.168.10.11')
            self.assertIn('PreferredAuthentications=publickey', cmd)
            self.assertIn('StrictHostKeyChecking=ask', cmd)
            self.assertIn('MalumRock3aPresent', cmd[-1])
            subprocess.run(['/bin/sh', '-n', '-c', cmd[-1]], check=True, timeout=5)
        self.assertEqual(self.calls[0][1], {'stdin': subprocess.DEVNULL})
        cmd, kwargs = self.calls[1]
        self.assertEqual(kwargs['input'], self.binary.read_bytes())
        self.assertIn(hashlib.sha256(kwargs['input']).hexdigest(), cmd[-1])
        self.assertIn('"$d/test" --board', cmd[-1])

    def test_provisioned_client_requires_pinned_host(self):
        local = Path(self.tmp.name)/'.ssh'/'malum-rock3a'
        local.mkdir(parents=True)
        identity = local/'id_ed25519'
        identity.touch(mode=0o600)
        with self.assertRaises(FileNotFoundError):
            self.sender['test'](self.binary, '192.168.10.11')
        self.assertFalse(self.calls)
        (local/'known_hosts').touch(mode=0o600)
        self.sender['test'](self.binary, '192.168.10.11')
        self.assertEqual(len(self.calls), 2)
        for cmd, _ in self.calls:
            self.assertIn('StrictHostKeyChecking=yes', cmd)
            self.assertIn('HostKeyAlias=malum-rock3a', cmd)
            self.assertIn(str(identity), cmd)

    def test_preflight_failure_stops_transfer(self):
        call = Mock(side_effect=subprocess.CalledProcessError(1, ['ssh']))
        with patch.dict(self.sender['test'].__globals__, run=call):
            with self.assertRaises(subprocess.CalledProcessError):
                self.sender['test'](self.binary, '10.0.0.3')
        self.assertEqual(call.call_count, 1)


if __name__ == '__main__':
    unittest.main()
