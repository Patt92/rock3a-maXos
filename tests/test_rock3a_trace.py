"""Exercise the bounded U-Boot trace with simulated device commands and temporary files."""
import hashlib
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
TRACE = runpy.run_path(str(ROOT/'scripts/rock3a-trace.py'))


class TestRockTrace(unittest.TestCase):
    def test_checkpoints(self):
        stubs = '''setenv() { printf -v "$1" '%s' "$2"; }
test() { if [ "$1" = -e ]; then [ "$FAIL" = old ]; else builtin test "$@"; fi; }
part() { malum_root=ABC; [ "$FAIL" != uuid ]; }
load() {
    case "$4" in
        /R1234567/TOKEN.BIN) filesize=20;;
        /malum_rock3a.img) filesize=4e69000; [ "$FAIL" != kernel ] || return 1;;
        /dtb/rockchip/rk3568-rock-3a.dtb) filesize=f930; [ "$FAIL" != dtb ] || return 1;;
        *) exit 20;;
    esac
}
fatwrite() {
    [ "$FAIL" != nofat ] || return 1
    [ "$1 $2" = 'nvme 1:1' ] || exit 21
    case "$4" in
        /R1234567/RAM.DTB) [ "$3 $5" = '0x0a000000 f930' ] || exit 22;;
        /R1234567/*.BIN) [ "$3 $5" = '0x09000000 20' ] || exit 23;;
        *) exit 24;;
    esac
    echo "saved ${4##*/}"
}
fdt() { [ "$1" != "$FAIL" ]; }
booti() { echo "handoff $* $bootargs"; [ "$FAIL" = returned ] || exit 0; return 1; }
'''
        code = TRACE['script']('R1234567')[72:].decode()
        for fault, steps, handoff in [('uuid', 1, False), ('kernel', 2, False), ('dtb', 3, False),
                                      ('addr', 4, False), ('resize', 4, False), ('ok', 5, True),
                                      ('returned', 6, True), ('nofat', 0, True), ('old', 0, True)]:
            with self.subTest(fault=fault):
                r = subprocess.run(['/bin/bash', '-c', stubs+code], text=True, capture_output=True,
                                   env={'FAIL': fault, 'devtype': 'nvme', 'devnum': '1', 'distro_bootpart':'1'})
                self.assertIn(r.returncode, (0, 1), r.stderr)
                self.assertEqual([x[6:] for x in r.stdout.splitlines() if x.startswith('saved ')],
                                 list(TRACE['MARKERS'][:steps]))
                self.assertEqual('handoff 0x10080000 - 0x0a000000 root=PARTUUID=ABC' in r.stdout, handoff)

    def test_report_and_corruption(self):
        with tempfile.TemporaryDirectory() as td, patch.dict(TRACE['BOARD'], DTB_HASH=hashlib.sha256(b'dtb').hexdigest()):
            root = Path(td)
            token = bytes(range(32))
            (root/'TOKEN.BIN').write_bytes(token)
            check = TRACE['report']
            self.assertEqual(check(root, token), TRACE['RESULTS'][0])
            for i, marker in enumerate(TRACE['MARKERS']):
                (root/marker).write_bytes(b'dtb' if marker == 'RAM.DTB' else token)
                self.assertEqual(check(root, token), TRACE['RESULTS'][i+1])
            (root/'RAM.DTB').write_bytes(b'wrong')
            with self.assertRaisesRegex(ValueError, 'NICHT'):
                check(root, token)
            (root/'UUID.BIN').unlink()
            with self.assertRaisesRegex(ValueError, 'Lücke'):
                check(root, token)
            with self.assertRaises(ValueError):
                check(root, b'wrong')
