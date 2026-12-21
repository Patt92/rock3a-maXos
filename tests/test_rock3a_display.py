"""Compile and exercise the ROCK 3A display path without a kernel or board."""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class TestRock3aDisplay(unittest.TestCase):
    def test_bootfb_lifecycle(self):
        cxx = shutil.which('clang++') or shutil.which('g++')
        if not cxx:
            self.skipTest('no C++ compiler')
        tests = Path(__file__).resolve().parent
        kext = tests.parent / 'malum-kext'
        with tempfile.TemporaryDirectory() as td:
            exe = Path(td) / 'bootfb'
            subprocess.run([sys.executable, kext / 'gen_vma2_kpi.py', '--synthetic', '--out-dir', td],
                           check=True, timeout=30)
            subprocess.run([cxx, '-std=c++20', '-O2', '-DNDEBUG', '-Wall', '-Wextra', '-Werror',
                            '-I', td, '-I', kext, tests / 'rock3a_bootfb_driver.cpp',
                            kext / 'rock3a/bootfb_rk3568.cpp', '-o', exe], check=True, timeout=60)
            subprocess.run([exe], check=True, timeout=5)

    def test_boot_logo(self):
        cxx = shutil.which('clang++') or shutil.which('g++')
        if not cxx:
            self.skipTest('no C++ compiler')
        tests = Path(__file__).resolve().parent
        kext = tests.parent / 'malum-kext'
        with tempfile.TemporaryDirectory() as td:
            exe = Path(td) / 'bootlogo'
            subprocess.run([sys.executable, kext / 'gen_vma2_kpi.py', '--synthetic', '--out-dir', td],
                           check=True, timeout=30)
            subprocess.run([sys.executable, '-I', kext / 'gen_bootlogo.py', '--synthetic', '--out-dir', td],
                           check=True, timeout=30)
            subprocess.run([cxx, '-std=c++20', '-O2', '-DNDEBUG', '-Wall', '-Wextra', '-Werror',
                            '-I', td, '-I', kext, tests / 'rock3a_bootlogo_driver.cpp',
                            kext / 'rock3a/bootlogo_rk3568.cpp', '-o', exe], check=True, timeout=60)
            for case in ('pure', 'graphics', 'text', 'foreign', 'map-fails'):
                with self.subTest(case=case):
                    subprocess.run([exe, case], check=True, timeout=30)

    def test_presentation(self):
        cxx = shutil.which('clang++') or shutil.which('g++')
        if not cxx:
            self.skipTest('no C++ compiler')
        tests = Path(__file__).resolve().parent
        kext = tests.parent / 'malum-kext'
        with tempfile.TemporaryDirectory() as td:
            subprocess.run([sys.executable, kext / 'gen_vma2_kpi.py', '--synthetic', '--out-dir', td],
                           check=True, timeout=30)
            for name, sources in [('driver', []), ('client', [kext / 'rock3a/present_client_rk3568.cpp'])]:
                with self.subTest(name=name):
                    exe = Path(td) / name
                    subprocess.run([cxx, '-std=c++20', '-O2', '-DNDEBUG', '-Wall', '-Wextra', '-Werror',
                                    '-I', td, '-I', kext, tests / f'rock3a_present_{name}.cpp', *sources,
                                    '-o', exe], check=True, timeout=60)
                    subprocess.run([exe], check=True, timeout=10)

    def test_accelerator(self):
        cxx = shutil.which('clang++') or shutil.which('g++')
        if not cxx:
            self.skipTest('no C++ compiler')
        tests = Path(__file__).resolve().parent
        kext = tests.parent / 'malum-kext'
        with tempfile.TemporaryDirectory() as td:
            exe = Path(td) / 'accel'
            subprocess.run([sys.executable, kext / 'gen_vma2_kpi.py', '--synthetic', '--out-dir', td],
                           check=True, timeout=30)
            subprocess.run([cxx, '-std=c++20', '-O2', '-DNDEBUG', '-Wall', '-Wextra', '-Werror',
                            '-I', td, '-I', kext, tests / 'rock3a_accel_driver.cpp',
                            kext / 'rock3a/accel_rk3568.cpp', '-o', exe], check=True, timeout=60)
            for case in ('publish', 'no-resources', 'no-family', 'too-large', 'start-fails'):
                with self.subTest(case=case):
                    subprocess.run([exe, case], check=True, timeout=5)

    def test_mobile_framebuffer(self):
        cxx = shutil.which('clang++') or shutil.which('g++')
        if not cxx:
            self.skipTest('no C++ compiler')
        tests = Path(__file__).resolve().parent
        kext = tests.parent / 'malum-kext'
        with tempfile.TemporaryDirectory() as td:
            exe = Path(td) / 'mfb'
            subprocess.run([sys.executable, kext / 'gen_vma2_kpi.py', '--synthetic', '--out-dir', td],
                           check=True, timeout=30)
            sys.path.insert(0, str(tests.parent / 'malum-xlate'))
            import kernel_builds
            cached = f'-DMALUM_MFB_CACHED_SIZE={kernel_builds.DEFAULT.mfb_cached_size:#x}u'
            subprocess.run([cxx, '-std=c++20', '-O2', '-DNDEBUG', '-Wall', '-Wextra', '-Werror', cached,
                            '-I', td, '-I', kext, tests / 'rock3a_mfb_driver.cpp',
                            kext / 'rock3a/mfb_rk3568.cpp', '-o', exe], check=True, timeout=60)
            for case in ('clients', 'no-ioav', 'no-family', 'too-large', 'start-fails'):
                with self.subTest(case=case):
                    subprocess.run([exe, case], check=True, timeout=5)

    def test_driver(self):
        cxx = shutil.which("clang++") or shutil.which("g++")
        if not cxx:
            self.skipTest("no C++ compiler")
        tests = Path(__file__).resolve().parent
        with tempfile.TemporaryDirectory() as td:
            exe = Path(td) / "rock3a_display_driver"
            subprocess.run([cxx, "-std=c++20", "-O2", "-DNDEBUG", "-Wall", "-Wextra", "-Werror",
                            "-I", tests.parent / "malum-kext", tests / "rock3a_display_driver.cpp",
                            "-o", exe], check=True, timeout=60)
            for case in ("layout", "scanout", "failures"):
                with self.subTest(case=case):
                    subprocess.run([exe, case], check=True, timeout=5)


if __name__ == "__main__":
    unittest.main()
