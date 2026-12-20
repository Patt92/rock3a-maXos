import runpy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
POWER = runpy.run_path(str(ROOT/'scripts/rock3a-power.py'))


def layout(disk, size, kinds):
    return dict(DeviceIdentifier=disk, Size=size, Content='GUID_partition_scheme', Partitions=[
        dict(DeviceIdentifier=f'{disk}s{i}', Content=k) for i, k in enumerate(kinds, 1)])


class TestPowerProbe(unittest.TestCase):
    def test_select_by_layout_not_number(self):
        target = layout('disk55', 512110000000, ['EFI', 'Apple_APFS', 'Apple_APFS_ISC'])
        others = [layout('disk39', 128000000000, ['Microsoft Basic Data', 'Linux Filesystem']),
                  layout('disk7', 1000000000000, ['EFI', 'Apple_APFS'])]
        self.assertEqual(POWER['select'](others+[target]), 'disk55')
        for disks in (others, [target, target], [dict(target, Size=128000000000)]):
            with self.assertRaises(ValueError):
                POWER['select'](disks)

    def test_reject_internal_and_wrong_parent(self):
        whole = dict(DeviceIdentifier='disk55', TotalSize=512110000000, Internal=False,
                     VirtualOrPhysical='Physical', WholeDisk=True)
        boot = dict(DeviceIdentifier='disk55s1', ParentWholeDisk='disk55', DiskUUID='id', Content='EFI')
        with patch.dict(POWER['identify'].__globals__, info={'disk55': whole, 'disk55s1': boot}.__getitem__):
            self.assertEqual(POWER['identify']('disk55'), boot)
            for item, attrs in [(whole, dict(Internal=True)), (boot, dict(ParentWholeDisk='disk7'))]:
                with patch.dict(item, **attrs), self.assertRaises(ValueError):
                    POWER['identify']('disk55')

    def test_swap_and_stale_file(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            dst = root/'boot.scr'
            dst.write_bytes(b'old')
            with self.assertRaises(ValueError):
                POWER['replace_script'](root, b'other', b'test', lambda: root)
            self.assertEqual(dst.read_bytes(), b'old')
            self.assertEqual(list(root.iterdir()), [dst])
            POWER['replace_script'](root, b'old', b'test', lambda: root)
            self.assertEqual(dst.read_bytes(), b'test')
            POWER['replace_script'](root, b'test', b'old', lambda: root)
            self.assertEqual(dst.read_bytes(), b'old')
