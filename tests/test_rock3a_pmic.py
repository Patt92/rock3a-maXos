"""Compile and exercise the ROCK 3A RK809 HDMI-rail policy without a kernel or board."""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


class TestRock3aPmic(unittest.TestCase):
    def test_hdmi_rails(self):
        cxx = shutil.which("clang++") or shutil.which("g++")
        if not cxx:
            self.skipTest("no C++ compiler")
        tests = Path(__file__).resolve().parent
        with tempfile.TemporaryDirectory() as td:
            exe = Path(td) / "rock3a_pmic_driver"
            subprocess.run([cxx, "-std=c++20", "-O2", "-Wall", "-Wextra", "-Werror",
                            "-I", tests.parent / "malum-kext", tests / "rock3a_pmic_driver.cpp",
                            "-o", exe], check=True, timeout=60)
            subprocess.run([exe], check=True, timeout=5)


if __name__ == "__main__":
    unittest.main()
