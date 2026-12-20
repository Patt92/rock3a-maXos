"""Exercise the external FDT path, without requiring the user's binary or a physical SSD."""
import hashlib
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
INSTALL = runpy.run_path(str(ROOT/'scripts/rock3a-power.py'))['install_dtb']


class ExternalDTB(unittest.TestCase):
    def test_existing_tree_is_preserved_and_wrong_source_rejected(self):
        data = b'fixture'
        digest = hashlib.sha256(data).hexdigest()
        with tempfile.TemporaryDirectory() as td, patch.dict(INSTALL.__globals__, DTB_HASH=digest):
            root = Path(td)
            target = root/'dtb/rockchip/rk3568-rock-3a.dtb'
            with self.assertRaises(ValueError):
                INSTALL(root, b'wrong', lambda: root)
            self.assertFalse(target.exists())
            INSTALL(root, data, lambda: root)
            INSTALL(root, data, lambda: root)
            self.assertEqual(target.read_bytes(), data)
            target.write_bytes(b'other')
            with self.assertRaises(ValueError):
                INSTALL(root, data, lambda: root)
            self.assertEqual(target.read_bytes(), b'other')
            with self.assertRaises(ValueError):
                INSTALL(root, data, lambda: None)

    def test_uboot_flow(self):
        script = (ROOT/'config/rock3a-armbian.cmd').read_text()
        stubs = '''setenv() { printf -v "$1" '%s' "$2"; }
part() { echo "part $*"; malum_root=ABC; [ "$FAIL" != uuid ]; }
load() { echo "load $*"; [ "$FAIL" != "$4" ]; }
fdt() { echo "fdt $*"; [ "$FAIL" != "$1" ]; }
booti() { echo "booti $* $bootargs $fdt_high"; }
'''
        path = '/dtb/rockchip/rk3568-rock-3a.dtb'
        for fault in ('', 'uuid', '/malum_rock3a.img', path, 'addr', 'resize'):
            with self.subTest(fault=fault):
                r = subprocess.run(['/bin/bash', '-c', stubs+script], capture_output=True, text=True,
                                   env={'devtype': 'nvme', 'devnum': '1', 'distro_bootpart': '1', 'FAIL': fault})
                if fault:
                    self.assertNotEqual(r.returncode, 0)
                    self.assertNotIn('booti ', r.stdout)
                else:
                    self.assertEqual(r.returncode, 0)
                    self.assertIn('part uuid nvme 1:2 malum_root', r.stdout)
                    self.assertIn('load nvme 1:1 0x0a000000 '+path, r.stdout)
                    self.assertIn('booti 0x10080000 - 0x0a000000 root=PARTUUID=ABC 0xffffffffffffffff', r.stdout)
