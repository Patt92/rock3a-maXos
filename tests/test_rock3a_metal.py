"""Test portability of the existing WindowServer CPU pixel path, not Metal enumeration."""
from pathlib import Path
import runpy
import shutil
import subprocess
import tempfile
import unittest

METAL = Path(__file__).resolve().parents[1] / 'malum-metal'


raster_source = runpy.run_path(str(METAL.parent/'scripts/build-rock3a-raster.py'))['raster_source']


class Rock3aMetalTest(unittest.TestCase):
    def test_software_commands(self):
        cc = shutil.which('clang')
        if not cc:
            self.skipTest('clang missing')
        with tempfile.TemporaryDirectory() as td:
            exe = Path(td)/'commands'
            subprocess.run([cc, '-std=gnu17', '-O2', '-DNDEBUG', '-Wall', '-Wextra', '-Werror',
                            '-I', METAL, METAL.parent/'tests/graphics/rock3a_commands.c', '-o', exe],
                           check=True, timeout=30)
            subprocess.run([exe], check=True, timeout=10)

    def test_cpu_pixels_without_v3d(self):
        cc = shutil.which('clang')
        if not cc:
            self.skipTest('clang missing')
        with tempfile.TemporaryDirectory() as td:
            exe = Path(td)/'raster'
            subprocess.run([cc, '-std=gnu17', '-O2', '-DNDEBUG', '-Wall', '-Wextra', '-Werror',
                            '-I', METAL, '-I', METAL/'compositor', '-I', METAL.parent/'tests/graphics',
                            '-x', 'c', '-', '-lm', '-o', exe], input=raster_source()+'\n#include "rock3a_raster_vectors.h"\n', text=True,
                           check=True, timeout=60)
            subprocess.run([exe], check=True, timeout=10)

    def test_full_frames(self):
        cc = shutil.which('clang')
        if not cc:
            self.skipTest('clang missing')
        with tempfile.TemporaryDirectory() as td:
            exe = Path(td)/'frames'
            (Path(td)/'rv_cpu.inc').write_text(raster_source())
            subprocess.run([cc, '-std=gnu17', '-O2', '-DNDEBUG', '-Wall', '-Wextra', '-Werror',
                            '-I', td, '-I', METAL, '-I', METAL/'compositor', '-I', METAL.parent/'malum-kext/tools',
                            METAL.parent/'tests/graphics/rock3a_cpu_frames.c', '-lm', '-o', exe],
                           check=True, timeout=60)
            subprocess.run([exe], check=True, timeout=10)


if __name__ == '__main__':
    unittest.main()
