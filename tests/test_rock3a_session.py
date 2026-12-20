"""Session handoff tests; no actual network connections or existing credentials."""
import base64
import io
import os
from pathlib import Path
import runpy
import socket
import subprocess as sp
import tempfile
import time
import unittest
from unittest.mock import patch

S = runpy.run_path(str(Path(__file__).resolve().parents[1]/'scripts/rock3a-session.py'))
PIN = b'malum-rock3a ssh-ed25519 ' + base64.b64encode(b'\0\0\0\x0bssh-ed25519\0\0\0\x20' + b'f'*32) + b'\n'


class TestSession(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory(dir='/tmp')
        self.addCleanup(td.cleanup)
        self.base = Path(td.name)
        self.folder = self.base/'session'
        self.sock = socket.socket(socket.AF_UNIX)
        self.addCleanup(self.sock.close)
        self.sock.bind(str(self.base/'agent'))

    def test_pinned_connection_and_expiration(self):
        self.folder.mkdir(mode=0o700)
        (self.folder/'host').write_bytes(PIN)
        for seconds in (60, -1):
            (self.folder/'session').write_text(f'{time.monotonic()+seconds}\n192.168.1.25\n{self.base}/agent\n')
            if seconds < 0:
                with self.assertRaisesRegex(ValueError, 'abgelaufen'):
                    S['command'](self.folder)
            else:
                cmd = S['command'](self.folder)
                self.assertIn('IdentityFile=none', cmd)
                self.assertIn('ForwardAgent=no', cmd)
                self.assertIn('StrictHostKeyChecking=yes', cmd)
                self.assertIn('UserKnownHostsFile='+str(self.folder/'host'), cmd)
                self.assertEqual(cmd[-1], 'root@192.168.1.25')

    def test_untrusted_inputs(self):
        for bad in (b'bad', PIN+PIN, PIN.replace(b'malum-rock3a',b'other')):
            with self.assertRaises(ValueError):
                S['check_pin'](bad)
        for bad in ('127.0.0.1','10.0.0.1;exit','host','1.1.1.1'):
            with self.assertRaises(ValueError):
                S['board'](bad)

    @unittest.skipIf(os.getuid() == 0, 'receiver requires unprivileged user')
    def test_teardown(self):
        import select
        for failed in (False, True):
            with patch.dict(S['receive'].__globals__, runtime=lambda: self.folder), \
                 patch.dict(os.environ, SSH_AUTH_SOCK=str(self.base/'agent')), \
                 patch.object(S['sys'], 'stdin', io.TextIOWrapper(io.BytesIO(PIN))), \
                 patch.object(S['sys'], 'platform', 'linux'), \
                 patch.object(sp, 'run', side_effect=sp.CalledProcessError(1,'ssh') if failed else None), \
                 patch.object(select, 'select') as wait:
                if failed:
                    with self.assertRaises(sp.CalledProcessError):
                        S['receive']('192.168.1.25')
                    wait.assert_not_called()
                else:
                    S['receive']('192.168.1.25')
                    wait.assert_called_once()
                self.assertFalse((self.folder/'host').exists())
                self.assertFalse((self.folder/'session').exists())
