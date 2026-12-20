import hashlib
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
MOD = runpy.run_path(str(ROOT/'scripts/rock3a-logfix.py'))
GUID = 'a56ad94a-e944-4127-aaef-29eac51cb0d4'


class TestLogFix(unittest.TestCase):
    def test_hex_checkpoint_lengths(self):
        cmd = (ROOT/'config/rock3a-malum.cmd').read_text()
        for key, val in (('@KERNEL_NAME@','malum_rock3a.img'),('@KERNEL_HEX@','4e69040'),('@DTB_HEX@','1ea60'),
                         ('@MSGHDR_PA@','0x46b86000'),('@MSGBUF_PA@','0x46c09000'),('@MSGBUF_HEX@','21000')):
            cmd = cmd.replace(key, val)
        stubs = '''setenv() { printf -v "$1" '%s' "$2"; }
part() { malum_root=ABC; }
load() {
    case $4 in
        /R3ID.TXT) filesize=$length;;
        /malum_rock3a.img) filesize=4e69040;;
        /rk3568-rock-3a.dtb) filesize=1ea60;;
        /R3LOG/U4BOOTI.TXT) return 1;;
        *) exit 20;;
    esac
}
fatwrite() { case $4 in /R3LOG/U0WDT*) ;; *) echo "marker ${4#/R3LOG/} $5";; esac; }
mw.l() { :; }
itest.l() { return 1; }
sleep() { :; }
fdt() { return 0; }
booti() { echo handoff; return 1; }
'''
        for name in ['OLD','NEW']:
            r = subprocess.run(['/bin/bash', '-c', stubs+cmd], env={'length':format(len(MOD[name]),'x')},
                               capture_output=True,text=True,timeout=4)
            self.assertIn('handoff',r.stdout)
            markers = [(x.split()[1], int(x.split()[2],16)) for x in r.stdout.splitlines() if x.startswith('marker ')]
            expected = [(k, 125536 if k.endswith('DTB') else 32) for k,_ in MOD['MARKS']]
            self.assertEqual(markers,expected if name=='NEW' else [])

    def test_patch_and_restore(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            root = d/'boot'
            root.mkdir()
            (root/'cmdline.txt').write_text('root=PARTUUID='+GUID+'\n')
            (root/'R3ID.TXT').write_bytes(MOD['OLD'])
            base = (hashlib.sha256(MOD['OLD']).hexdigest()+'  R3ID.TXT\n').encode()
            (root/'SHA256SUMS').write_bytes(base)
            def apply(mode):
                MOD['apply'](root, mode, base, GUID, lambda:root, d)
            with patch.dict(MOD['verify'].__globals__, BASE=MOD['digest'](base)):
                apply('fix')
                apply('fix')
                self.assertEqual((root/'R3ID.TXT').read_bytes(),MOD['NEW'])
                (root/'U1START.TXT').write_bytes(MOD['NEW'])
                with self.assertRaises(ValueError):
                    apply('fix')
                apply('original')
                self.assertEqual((root/'R3ID.TXT').read_bytes(),MOD['OLD'])
                self.assertEqual((root/'SHA256SUMS').read_bytes(),base)
                (root/'R3ID.TXT').write_bytes(b'other')
                with self.assertRaises(ValueError):
                    apply('fix')
