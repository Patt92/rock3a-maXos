"""Storage-free unit fixtures for the Mac dual-image installer."""
import gzip
import hashlib
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import patch

UPDATE = runpy.run_path(str(Path(__file__).resolve().parents[1]/'scripts/rock3a-update.py'))


class TestUpdate(unittest.TestCase):
    def test_stage_and_rollback_safety(self):
        data = b'fixture' * 1024
        stage = UPDATE['stage']
        with tempfile.TemporaryDirectory() as tmp, patch.dict(stage.__globals__, SIZE=len(data),
                                                              SHA=hashlib.sha256(data).hexdigest()):
            base = Path(tmp)
            root = base/'boot'
            root.mkdir()
            dst = root/UPDATE['FIX']
            src = base/(UPDATE['FIX']+'.gz')
            for broken in (b'short', bytes(len(data)), data+b'extra'):
                src.write_bytes(gzip.compress(broken))
                with self.assertRaises(ValueError):
                    stage(root, base, lambda: root)
                self.assertEqual(list(root.iterdir()), [])
            src.write_bytes(gzip.compress(data))
            stage(root, base, lambda: root)
            stage(root, base, lambda: root)
            self.assertEqual(dst.read_bytes(), data)
            dst.write_bytes(b'unknown')
            with self.assertRaises(ValueError):
                stage(root, base, lambda: root)
            self.assertEqual(dst.read_bytes(), b'unknown')
