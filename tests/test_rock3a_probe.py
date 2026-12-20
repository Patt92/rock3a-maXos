"""Mac inspection using diskutil fixtures; exercise U-Boot command flow with shell stubs."""
import hashlib
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import uuid

ROOT = Path(__file__).resolve().parents[1]
CHECK = runpy.run_path(str(ROOT / 'scripts/check-rock3a-mac.py'))
GUID = uuid.UUID(int=42)


class BootProbe(unittest.TestCase):
    def test_selects_external_partition_not_its_name(self):
        parts = [{'DeviceIdentifier': f'disk39s{n}', 'Content': kind} for n, kind in
                 enumerate(('EFI', 'Apple_APFS', 'Apple_APFS_ISC'), 1)]
        disk = dict(DeviceIdentifier='disk39', WholeDisk=True, VirtualOrPhysical='Physical', Internal=False,
                    Content='GUID_partition_scheme', Partitions=parts)
        boot = dict(DeviceIdentifier='disk39s1', ParentWholeDisk='disk39', MountPoint='/Volumes/BOOT 1')
        info = {'disk39': disk, 'disk39s1': boot, '/Volumes/BOOT 1': boot,
                'disk39s2': dict(DeviceIdentifier='disk39s2', DiskUUID=str(GUID))}

        def run(action, flag, device):
            self.assertIn(action, ('info', 'list'))
            self.assertEqual(flag, '-plist')
            return info[device] if action == 'info' else {'AllDisksAndPartitions': [disk]}

        with patch.object(Path, 'is_mount', return_value=True):
            self.assertEqual(CHECK['boot_volume']('disk39s1', run), (Path('/Volumes/BOOT 1'), GUID))
            for name in ('disk39s2', 'disk39', 'disk41s1', 'disk7s1'):
                with self.assertRaises((ValueError, KeyError)):
                    CHECK['boot_volume'](name, run)
            with patch.dict(disk, Internal=True), self.assertRaises(ValueError):
                CHECK['boot_volume']('disk39s1', run)
            with patch.dict(disk, Partitions=parts[:2]), self.assertRaises(ValueError):
                CHECK['boot_volume']('disk39s1', run)
            with patch.dict(boot, MountPoint=''), self.assertRaisesRegex(ValueError, 'readOnly'):
                CHECK['boot_volume']('disk39s1', run)
            with patch.dict(info, {'/Volumes/BOOT 1': {'DeviceIdentifier': 'disk7s1'}}), self.assertRaises(ValueError):
                CHECK['boot_volume']('disk39s1', run)

    def test_inspection(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            for name in ('normal', 'led-test', 'ssd'):
                (base/name).mkdir()
                (base/name/'boot.scr').write_bytes(name.encode())
            root = base/'ssd'
            (root/'malum_rock3a.img').write_bytes(b'test')
            digest = hashlib.sha256(b'test').hexdigest()
            (base/'normal/SHA256SUMS').write_text(f'{digest}  malum_rock3a.img\n')
            (root/'boot.scr.uimg').touch()
            (root/'cmdline.txt').write_text(f'root=PARTUUID={GUID}\n')
            for data, want in ((b'normal', 'korrigierte'), (b'led-test', 'LED-Test'), (b'ssd', 'unbekannte')):
                (root/'boot.scr').write_bytes(data)
                report = CHECK['inspect'](root, GUID, base)
                self.assertIn(want, report[0])
                self.assertIn('passt', report[1])
                self.assertIn('passt zu s2', report[2])
                self.assertIn('boot.scr.uimg', report[3])
            (root/'malum_rock3a.img').write_bytes(b'wrong')
            self.assertIn('weicht ab', CHECK['inspect'](root, GUID, base)[1])

    def test_blink_sequences(self):
        src = (ROOT/'config/rock3a-probe.cmd').read_text()
        for line in src.splitlines():
            if line and not line.startswith('#'):
                self.assertIn(line.strip().split()[0], ('echo', 'if', 'setenv', 'else', 'fi', 'exit', 'sleep',
                                                        'led', 'for', 'done'))
        stubs = '''setenv() { printf -v "$1" '%s' "$2"; }
led() { [ "$1" = "$LABEL" ] || return 1; echo "$2"; }
sleep() { echo "delay:$1"; }
part() { [ "$UUID_OK" = yes ]; }
test() { if [ "$1" = -e ]; then [ "$FILE_OK" = yes ]; else builtin test "$@"; fi; }
'''
        for label in ('led-0', 'blue:heartbeat', 'missing'):
            for uid, exists, count in [('no', 'yes', 1), ('yes', 'no', 2), ('yes', 'yes', 3)]:
                r = subprocess.run(['/bin/bash', '-c', stubs+src], text=True, capture_output=True,
                                   env={'LABEL': label, 'UUID_OK': uid, 'FILE_OK': exists}, timeout=3)
                self.assertEqual(r.returncode, 1)
                self.assertEqual(r.stderr, '')
                if label == 'missing':
                    self.assertNotIn('delay:', r.stdout)
                else:
                    self.assertEqual(r.stdout.split('delay:2\n')[1:4],
                                     ['on\ndelay:0.4\noff\ndelay:0.4\n' * count] * 3)
