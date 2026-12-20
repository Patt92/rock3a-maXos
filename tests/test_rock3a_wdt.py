"""ROCK 3A watchdog keep-alive policy, compiled on the host."""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

SOURCE = r'''
#include "rock3a/wdt_rk3568.hpp"
using namespace ravyn::rk3568_wdt;
static_assert(keepalive_us(1u, kDefaultMinutes) == kDefaultMinutes * 60000000ULL);
static_assert(keepalive_us(3u, 1u) == 60000000ULL);
static_assert(keepalive_us(0u, 20u) == 0u);           // U-Boot left the watchdog off: never arm it
static_assert(keepalive_us(1u, 0u) == 0u);            // rock3a_wdt_keep_min=0 disables the keep-alive
static_assert(keepalive_us(1u, kMaxMinutes + 1u) == 0u);
static_assert(kKickIntervalMs * 2u < 89000u);         // two kicks per 89.5 s stage at TOP 15, 24 MHz
int main() { return 0; }
'''


class TestRock3aWdt(unittest.TestCase):
    def test_policy(self):
        cxx = shutil.which("clang++") or shutil.which("g++")
        if not cxx:
            self.skipTest("no C++ compiler")
        kext = Path(__file__).resolve().parent.parent / "malum-kext"
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "wdt.cpp"
            src.write_text(SOURCE)
            subprocess.run([cxx, "-std=c++20", "-Wall", "-Wextra", "-Werror", "-I", kext, src,
                            "-o", Path(td) / "wdt"], check=True, timeout=60)
            subprocess.run([Path(td) / "wdt"], check=True, timeout=5)


if __name__ == "__main__":
    unittest.main()
