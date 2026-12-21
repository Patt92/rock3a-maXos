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

