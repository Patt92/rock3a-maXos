"""scripts/rock3a-mlog.py against a simulated BOOT partition (no disk, no diskutil)."""
import hashlib
import plistlib
import runpy
import shutil
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
GUID = 'a56ad94a-e944-4127-aaef-29eac51cb0d4'


def h(b):
    return hashlib.sha256(b).hexdigest()


class TestMacTool(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        d = Path(self.td.name)
        self.pkg, self.root = d/'pkg', d/'boot'
        for p in (self.pkg/'NEW', self.pkg/'OLD', self.root):
            p.mkdir(parents=True)
        shutil.copyfile(ROOT/'scripts/rock3a-logfix.py', self.pkg/'logfix.py')
        shutil.copyfile(ROOT/'scripts/rock3a-mlog-read.py', self.pkg/'reader.py')
        self.mod = runpy.run_path(str(ROOT/'scripts/rock3a-mlog.py'), init_globals={})
        lf = self.mod['LOGFIX']
        v2 = {'malum_rock3a.img': b'kernel v2', 'boot.scr': b'old scr', 'boot.cmd': b'old cmd',
              'rk3568-rock-3a.dtb': b'dtb', 'R3ID.TXT': lf['OLD'], 'INFO.TXT': b'info'}
        self.base = ''.join(f'{h(v)}  {k}\n' for k, v in v2.items()).encode()
        (self.pkg/'base.sha256').write_bytes(self.base)
        for k, v in v2.items():
            (self.root/k).write_bytes(v)
        (self.root/'R3ID.TXT').write_bytes(lf['NEW'])
        fixed = self.base.replace(h(lf['OLD']).encode(), h(lf['NEW']).encode())
        (self.root/'SHA256SUMS').write_bytes(fixed)
        (self.root/'cmdline.txt').write_text('root=PARTUUID='+GUID+'\n')
        files = {'NEW/malum_mlog.img': b'kernel mlog' * 100, 'NEW/boot.scr': b'new scr', 'NEW/boot.cmd': b'new cmd',
                 'NEW/MLOGLAYOUT.JSON': (ROOT/'build/rock3a-boot-mlog/MLOGLAYOUT.JSON').read_bytes()
                 if (ROOT/'build/rock3a-boot-mlog/MLOGLAYOUT.JSON').is_file() else b'{}',
                 'OLD/boot.scr': b'old scr', 'OLD/boot.cmd': b'old cmd'}
        for k, v in files.items():
            (self.pkg/k).write_bytes(v)
        (self.pkg/'MANIFEST.sha256').write_text(''.join(f'{h(v)}  {k}\n' for k, v in files.items()))
        self.patches = [patch.dict(lf['verify'].__globals__, BASE=h(self.base)),
                        patch.dict(self.mod['apply'].__globals__, HERE=self.pkg)]
        for p in self.patches:
            p.start()
        self.fixed = fixed

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.td.cleanup()

    def apply(self, mode):
        pkg = self.mod['Package'](self.pkg)
        self.mod['apply'](self.root, mode, pkg, GUID, lambda: self.root, self.pkg)
        return pkg

    def logs(self):
        return sorted(p.name for p in self.pkg.glob('LOGS-*'))

    def test_install_read_original_roundtrip(self):
        (self.root/'U1START.TXT').write_bytes(b'x')
        (self.root/'U4BOOTI.TXT').write_bytes(b'x')
        pkg = self.apply('install')
        self.assertEqual((self.root/'SHA256SUMS').read_bytes(), pkg.mlog)
        self.assertEqual((self.root/'boot.scr').read_bytes(), b'new scr')
        self.assertEqual((self.root/'malum_mlog.img').read_bytes(), b'kernel mlog' * 100)
        self.assertFalse((self.root/'U1START.TXT').exists())
        self.assertEqual(len(self.logs()), 1)
        log = self.root/'R3LOG'
        self.assertEqual(list(log.iterdir()), [])  # fresh, empty directory for U-Boot
        self.apply('install')  # idempotent
        # a run with a warm reset
        img = bytearray(0x41000)
        struct.pack_into('<Q', img, 0, 0x31524448474F4C4D)
        struct.pack_into('<II', img, 0x10, 0x4D4C4F47, 0xB2B3B0B8)
        struct.pack_into('<I', img, 0x40, 6)
        img[0x1000:0x1006] = b'hello\n'
        (log/'MLOG.BIN').write_bytes(bytes(img))
        for name in ('U0WDT24.TXT', 'U4BOOTI.TXT', 'U6REBOOT.TXT', 'U7RAMOK.TXT', 'E1MSGBUF.TXT', '._MLOG.BIN'):
            (log/name).write_bytes(b'x')
        (self.root/'U4BOOTI.TXT').write_bytes(b'old')  # left in the root by an older script
        import time
        time.sleep(1.1)
        self.apply('lesen')
        newest = self.pkg/self.logs()[-1]
        self.assertIn('hello', (newest/'MLOG.TXT').read_text())
        self.assertEqual(list(log.iterdir()), [])  # the next start boots Malum again
        self.assertFalse((self.root/'U4BOOTI.TXT').exists())
        self.assertEqual((newest/'ROOT-U4BOOTI.TXT').read_bytes(), b'old')
        info = (newest/'BOOTINFO.TXT').read_text()
        self.assertIn('  boot.scr\n', info)
        self.assertNotIn('E1MSGBUF.TXT', info)  # listed after the run files left BOOT
        self.assertTrue((newest/'U7RAMOK.TXT').is_file())
        self.apply('original')
        self.assertEqual((self.root/'SHA256SUMS').read_bytes(), self.fixed)
        self.assertEqual((self.root/'boot.scr').read_bytes(), b'old scr')
        self.assertFalse((self.root/'malum_mlog.img').exists())
        self.assertFalse(log.exists())

    def test_live_preserves_kernel_saves_logs_and_reverses(self):
        pkg = self.apply('install')
        files = ['malum_mlog.img', 'boot.cmd', 'boot.scr', 'cmdline.txt']
        before = [(self.root/n).read_bytes() for n in files]
        (self.root/'R3LOG'/'U4BOOTI.TXT').write_bytes(b'last run')
        self.apply('live')
        self.assertEqual(self.mod['state'](self.root, pkg), 'live')
        self.assertEqual((self.root/'R3ID.TXT').read_bytes(), self.mod['LOGFIX']['OLD'])
        self.assertEqual((self.pkg/self.logs()[0]/'U4BOOTI.TXT').read_bytes(), b'last run')
        self.assertEqual(list((self.root/'R3LOG').iterdir()), [])
        self.apply('live')
        self.apply('lesen')
        self.assertEqual(self.mod['state'](self.root, pkg), 'live')
        self.apply('diagnose')
        self.assertEqual(self.mod['state'](self.root, pkg), 'mlog')
        self.assertEqual([(self.root/n).read_bytes() for n in files], before)

    def test_live_repairs_only_known_interruption(self):
        pkg = self.apply('install')
        (self.root/'R3ID.TXT').write_bytes(self.mod['LOGFIX']['OLD'])
        with self.assertRaises(ValueError):
            self.apply('lesen')
        self.apply('live')
        self.assertEqual(self.mod['state'](self.root, pkg), 'live')
        (self.root/'R3ID.TXT').write_bytes(b'foreign')
        with self.assertRaises(ValueError):
            self.apply('diagnose')
        self.assertEqual((self.root/'R3ID.TXT').read_bytes(), b'foreign')

    def test_live_wrong_partition_or_modified_kernel(self):
        with self.assertRaises(ValueError):
            self.apply('live')
        self.apply('install')
        marker = self.root/'R3LOG'/'U4BOOTI.TXT'
        marker.write_bytes(b'keep')
        (self.root/'cmdline.txt').write_bytes(b'root=PARTUUID=foreign')
        with self.assertRaisesRegex(ValueError, 'PARTUUID'):
            self.apply('live')
        self.assertTrue(marker.exists())
        (self.root/'malum_mlog.img').write_bytes(b'unknown')
        with self.assertRaisesRegex(ValueError, 'SHA-256'):
            self.apply('live')
        self.assertTrue(marker.exists())

    def test_verdict_names_restart_ram_and_failed_writes(self):
        v = self.mod['verdict']
        self.assertIn('nicht gestartet', v(['U1START.TXT']))
        self.assertIn('kein Neustart', v(['U4BOOTI.TXT', 'U0WDT24.TXT']))
        ok = ['U4BOOTI.TXT', 'U6REBOOT.TXT', 'U7RAMOK.TXT', 'PANIC.BIN', 'MSGBUF.BIN', 'MSGHDR.BIN', 'MLOG.BIN']
        self.assertTrue(v(ok).endswith('mit erhaltenem RAM; Log gesichert.'))
        self.assertIn('MSGBUF.BIN (U-Boot meldete E1MSGBUF.TXT)', v(ok[:4] + ['E1MSGBUF.TXT', 'MSGHDR.BIN', 'MLOG.BIN']))
        self.assertIn('MSGBUF.BIN ohne Fehlermarker', v(ok[:4] + ['MSGHDR.BIN', 'MLOG.BIN']))
        self.assertIn('PANIC.BIN (U-Boot meldete E0PANIC.TXT)', v(ok[:3] + ['E0PANIC.TXT'] + ok[4:]))
        self.assertIn('OHNE RAM-Stempel', v(['U4BOOTI.TXT', 'U6REBOOT.TXT', 'MLOG.BIN']))
        self.assertIn('kam poweroff zurück', v(ok + ['E4POWOFF.TXT']))
        self.assertNotIn('poweroff', v(ok))
        self.assertEqual(set(self.mod['MEANING']), set(self.mod['RUN_FILES']))

    def test_gui_check_reads_launchd_overrides(self):
        check = self.mod['display_overrides']
        folder = self.root/'private/var/db/com.apple.xpc.launchd'
        folder.mkdir(parents=True)
        path = folder/'disabled.plist'
        for val, expected in ((True, 'deaktiviert'), (False, 'aktiviert'), (None, 'kein Eintrag')):
            entries = {'com.apple.DumpPanic': True}
            if val is not None:
                entries['com.apple.WindowServer'] = val
            raw = plistlib.dumps(entries, fmt=plistlib.FMT_BINARY)
            path.write_bytes(raw)
            self.assertEqual(check(self.root), (expected, 'kein Eintrag'))
            self.assertEqual(path.read_bytes(), raw)
            if val is not None:
                entries['com.openssh.sshd'] = val
                path.write_bytes(plistlib.dumps(entries))
                self.assertEqual(check(self.root), (expected, expected))
        path.write_bytes(plistlib.dumps({'com.apple.WindowServer': 'false'}))
        with self.assertRaises(ValueError):
            check(self.root)
        path.unlink()
        path.symlink_to(self.pkg/'base.sha256')
        with self.assertRaises(OSError):
            check(self.root)

    def test_gui_check_only_matching_volume_group(self):
        resolve = self.mod['data_volume']
        vols = [{'DeviceIdentifier': 'disk7s1', 'Roles': ['System']},
                {'DeviceIdentifier': 'disk7s2', 'Roles': ['Data']}]
        os_disk = {'ContainerReference': 'disk7', 'PhysicalStores': [{'DeviceIdentifier': 'disk5s2'}],
                   'Volumes': vols}
        devices = {v['DeviceIdentifier']: dict(v, ParentWholeDisk='disk7', APFSVolumeGroupUUID=GUID,
                                                VolumeUUID='23a50209-44ce-4a14-87e0-8cbd0a19d489') for v in vols}
        containers = [{'PhysicalStores': [{'DeviceIdentifier': 'disk0s2'}]}, os_disk]
        self.assertEqual(resolve(containers, 'disk5', devices.__getitem__)[0], 'disk7s2')
        for wrong in ('disk0s1', 'disk5s3'):
            with self.assertRaises(ValueError):
                resolve([dict(os_disk, PhysicalStores=[{'DeviceIdentifier': wrong}])], 'disk5', devices.__getitem__)
        with self.assertRaises(ValueError):
            resolve([dict(os_disk, Volumes=vols + [vols[1]])], 'disk5', devices.__getitem__)
        missing = dict(devices, disk7s2=dict(devices['disk7s2'], APFSVolumeGroupUUID=None))
        self.assertIsNone(resolve(containers, 'disk5', missing.__getitem__))
        conflict = dict(devices, disk7s1=dict(devices['disk7s1'], VolumeGroupUUID=devices['disk7s1']['VolumeUUID']))
        with self.assertRaisesRegex(ValueError, 'widersprüchlich'):
            resolve(containers, 'disk5', conflict.__getitem__)
        devices['disk7s2']['APFSVolumeGroupUUID'] = devices['disk7s2']['VolumeUUID']
        with self.assertRaises(ValueError):
            resolve(containers, 'disk5', devices.__getitem__)

    def test_gui_log_matches_group_and_partition(self):
        folder = self.pkg/'LOGS-20261220-125551'
        folder.mkdir()
        text = (f'[RAVYN-BOOT] BSD root disk0s2 is the recorded startup partition PARTUUID={GUID}\n'
                f'[RAVYN-BOOT] /chosen boot-uuid={GUID} (startup volume group) set\n').encode()
        img = bytearray(0x41000)
        struct.pack_into('<Q', img, 0, 0x31524448474F4C4D)
        struct.pack_into('<II', img, 0x10, 0x4D4C4F47, 0xB2B3B0B8)
        struct.pack_into('<I', img, 0x40, len(text))
        img[0x1000:0x1000+len(text)] = text
        (folder/'MLOG.BIN').write_bytes(img)
        group = self.mod['logged_group']
        self.assertEqual(str(group(folder.name, GUID)), GUID)
        with self.assertRaises(ValueError):
            group(folder.name, '23a50209-44ce-4a14-87e0-8cbd0a19d489')
        with self.assertRaises(ValueError):
            group('../'+folder.name, GUID)
        img[16] = 0
        (folder/'MLOG.BIN').write_bytes(img)
        with self.assertRaises(ValueError):
            group(folder.name, GUID)

    def test_gui_no_install_and_registry_fallback(self):
        import uuid
        vols = [{'DeviceIdentifier': 'disk7s1', 'Roles': ['System']},
                {'DeviceIdentifier': 'disk7s2', 'Roles': ['Data']}]
        listing = {'Containers': [{'ContainerReference': 'disk7', 'Volumes': vols,
                                   'PhysicalStores': [{'DeviceIdentifier': 'disk5s2'}]}]}
        devices = {v['DeviceIdentifier']: dict(v, ParentWholeDisk='disk7', VolumeUUID=GUID) for v in vols}
        devices['disk5s2'] = dict(DeviceIdentifier='disk5s2', ParentWholeDisk='disk5', DiskUUID=GUID)
        rows = [{'BSD Name': v['DeviceIdentifier'], 'VolGroupUUID': GUID} for v in vols]
        registry = plistlib.dumps(rows + [{'BSD Name': 'disk0s1', 'VolGroupUUID': 'unrelated'}])
        g = self.mod['main'].__globals__
        with patch.object(g['sp'], 'check_output', return_value=registry):
            resolve = self.mod['data_volume']
            self.assertEqual(resolve(listing['Containers'], 'disk5', devices.__getitem__, uuid.UUID(GUID))[0], 'disk7s2')
            with self.assertRaisesRegex(ValueError, 'Bootprotokoll'):
                resolve(listing['Containers'], 'disk5', devices.__getitem__, uuid.UUID(int=42))
        with patch.object(g['sp'], 'check_output', return_value=plistlib.dumps(rows + rows)):
            with self.assertRaisesRegex(ValueError, 'IORegistry'):
                resolve(listing['Containers'], 'disk5', devices.__getitem__, uuid.UUID(GUID))
        board = dict(info=devices.__getitem__, select=lambda disks: 'disk5',
                     identify=lambda disk: dict(DiskUUID=GUID, MountPoint=str(self.root)),
                     check_mount=lambda disk, uid: self.root)
        with patch.object(g['sys'], 'argv', ['run.py', 'gui', '--log', 'LOGS-20261220-125551']), \
             patch.object(g['sys'], 'platform', 'darwin'), patch.object(g['os'], 'geteuid', return_value=501), \
             patch.object(g['runpy'], 'run_path', return_value=board), \
             patch.object(g['sp'], 'check_output', return_value=plistlib.dumps({'AllDisksAndPartitions': []})), \
             patch.object(g['sp'], 'run') as command, patch.object(Path, 'stat', autospec=True,
                 side_effect=self.mock_mount_stat(Path.stat)), patch.dict(g, logged_group=lambda *a: uuid.UUID(GUID)), \
             patch.dict(g, apply=lambda *a: self.fail('unexpected BOOT write')), \
             patch.dict(g, check_gui=lambda *a: self.assertEqual(a[-1], uuid.UUID(GUID))):
            self.mod['main']()
        command.assert_called_once_with([self.mod['DISKUTIL'], 'eject', 'disk5'], check=True, timeout=60)
        self.assertEqual((self.root/'boot.scr').read_bytes(), b'old scr')
        self.assertEqual(self.logs(), [])

    def test_missing_group_skips_data_and_installs_boot(self):
        # Some diskutil versions omit the group UUID in both info and apfs list.
        vols = [{'DeviceIdentifier': 'disk7s1', 'Roles': ['System']},
                {'DeviceIdentifier': 'disk7s2', 'Roles': ['Data']}]
        listing = {'Containers': [{'ContainerReference': 'disk7', 'Volumes': vols,
                                   'PhysicalStores': [{'DeviceIdentifier': 'disk5s2'}]}]}
        devices = {v['DeviceIdentifier']: dict(v, ParentWholeDisk='disk7') for v in vols}
        devices['disk5s2'] = dict(DeviceIdentifier='disk5s2', ParentWholeDisk='disk5', DiskUUID=GUID)
        board = dict(info=devices.__getitem__, select=lambda disks: 'disk5',
                     identify=lambda disk: dict(DiskUUID=GUID, MountPoint=str(self.root)),
                     check_mount=lambda disk, uid: self.root)
        main = self.mod['main']
        g = main.__globals__
        with patch.object(g['sys'], 'argv', ['run.py', 'install', '--gui-check']), \
             patch.object(g['sys'], 'platform', 'darwin'), patch.object(g['os'], 'geteuid', return_value=501), \
             patch.object(g['runpy'], 'run_path', return_value=board), \
             patch.object(g['sp'], 'check_output', side_effect=[plistlib.dumps({'AllDisksAndPartitions': []}),
                                                               plistlib.dumps(listing)]), \
             patch.object(g['sp'], 'run') as command, patch.object(Path, 'stat', autospec=True,
                 side_effect=self.mock_mount_stat(Path.stat)), patch('builtins.print') as output:
            main()
        command.assert_called_once_with([self.mod['DISKUTIL'], 'eject', 'disk5'], check=True, timeout=60)
        self.assertIn('GUI-Check: übersprungen', str(output.call_args_list))
        self.assertEqual((self.root/'boot.scr').read_bytes(), b'new scr')
        self.assertTrue((self.root/'malum_mlog.img').is_file())

    def mock_mount_stat(self, real_stat):
        def stat(path, **kwargs):
            value = real_stat(path, **kwargs)
            if path == self.root:
                return type(value)(value[:2] + (value.st_dev + 1,) + value[3:])
            return value
        return stat

    def test_unknown_file_in_log_directory_is_not_deleted(self):
        self.apply('install')
        (self.root/'R3LOG'/'notes.txt').write_bytes(b'mine')
        with self.assertRaises(ValueError):
            self.apply('lesen')
        self.assertEqual((self.root/'R3LOG'/'notes.txt').read_bytes(), b'mine')

    def test_refuses_unknown_boot_and_damaged_package(self):
        (self.root/'boot.scr').write_bytes(b'someone else')
        with self.assertRaises(ValueError):
            self.apply('install')
        (self.root/'boot.scr').write_bytes(b'old scr')
        (self.pkg/'NEW/boot.scr').write_bytes(b'tampered')
        with self.assertRaises(ValueError):
            self.apply('install')

    def test_damaged_install_is_not_accepted_as_installed(self):
        self.apply('install')
        (self.root/'malum_mlog.img').write_bytes(b'broken')
        with self.assertRaises(ValueError):
            self.apply('lesen')


if __name__ == '__main__':
    unittest.main()
