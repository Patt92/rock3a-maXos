"""Host-only logic tests for the ROCK 3A DWMAC driver."""

from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


class Rock3aEthernetTests(unittest.TestCase):
    def test_rx_mbuf_abi(self):
        # XNU bsd/sys/kpi_mbuf.h: only setdata and setrcvif return an error.
        # Reading w0 after setnextpkt dropped every RX frame on 26B131.
        kext = Path(__file__).resolve().parents[1] / 'malum-kext'
        cxx = shutil.which('clang++') or shutil.which('g++')
        if not cxx:
            self.skipTest('needs a C++20 compiler')
        with tempfile.TemporaryDirectory() as work:
            subprocess.run([sys.executable, kext / 'gen_vma2_kpi.py', '--synthetic', '--out-dir', work],
                           check=True, timeout=30)
            subprocess.run([cxx, '-std=c++20', '-Werror', '-fsyntax-only', '-I', work, '-I', kext,
                            '-x', 'c++', '-'], input='''
#include "vma2_kpi.hpp"
using namespace ravyn;
void (*link_packet)(mbuf_t, mbuf_t) = kpi_mbuf_setnextpkt;
ravyn::errno_t (*set_data)(mbuf_t, void *, size_t) = kpi_mbuf_setdata;
ravyn::errno_t (*set_interface)(mbuf_t, ifnet_t) = kpi_mbuf_pkthdr_setrcvif;
''', text=True, check=True, timeout=30)

    def test_driver(self):
        tests = Path(__file__).resolve().parent
        cxx = shutil.which("clang++") or shutil.which("g++")
        if not cxx:
            self.skipTest("needs a C++20 compiler")
        with tempfile.TemporaryDirectory() as work:
            exe = Path(work) / "rock3a_eth"
            subprocess.run([cxx, "-std=c++20", "-Wall", "-Wextra", "-Werror", "-O2", "-DNDEBUG",
                            "-I", str(tests.parent / "malum-kext"), str(tests / "rock3a_eth_driver.cpp"),
                            "-o", str(exe)], check=True)
            subprocess.run([str(exe)], check=True, timeout=10)


if __name__ == "__main__":
    unittest.main()
