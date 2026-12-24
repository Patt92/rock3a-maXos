#!/usr/bin/env python3
"""Host tests for the Radxa ROCK 3A (RK3568) port: board DeviceTree edits, packer CLI, EL2/EL1
GICv3 Non-secure-only builds, the AppleARMGICv3 Group 0 patch and the RK3568 PCIe helpers.
None of these run the board; docs/ROCK3A.md lists what remains hardware-unverified."""
from __future__ import annotations

import importlib.util
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
import zlib
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
XLATE = REPO_ROOT / "malum-xlate"
KEXT = REPO_ROOT / "malum-kext"
DRIVER = Path(__file__).resolve().parent / "rock3a_pcie_driver.cpp"
sys.path.insert(0, str(XLATE))

import board_rock3a  # noqa: E402
from appledt import DeviceTree  # noqa: E402

PCIE_CASES = ["bar_plans", "bar_rejects", "bridge_values", "atu_program", "atu_enable_fails"]
CROSS_CC = ["aarch64-linux-gnu-gcc"] if shutil.which("aarch64-linux-gnu-gcc") else []
if not CROSS_CC and shutil.which("clang") and shutil.which("ld.lld"):
    CROSS_CC = ["clang", "--target=aarch64-none-elf"]
CROSS_OBJCOPY = shutil.which("aarch64-linux-gnu-objcopy") or shutil.which("llvm-objcopy")

# ICC Group 0 system-register encodings (MRS/MSR with Rt masked out)
GROUP0_SYSREG_ENCODINGS = {
    "ICC_IAR0_EL1": 0xD538C800, "ICC_EOIR0_EL1": 0xD518C820, "ICC_HPPIR0_EL1": 0xD538C840,
    "ICC_BPR0_EL1 (w)": 0xD518C860, "ICC_BPR0_EL1 (r)": 0xD538C860,
    "ICC_IGRPEN0_EL1 (w)": 0xD518CCC0, "ICC_IGRPEN0_EL1 (r)": 0xD538CCC0,
}


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


def _node(props: dict[str, bytes], children: list[bytes] = ()) -> bytes:
    out = struct.pack("<2I", len(props), len(children))
    for name, value in props.items():
        out += name.encode().ljust(32, b"\0") + struct.pack("<I", len(value))
        out += value + b"\0" * ((-len(value)) % 4)
    return out + b"".join(children)


def _stock_like_dt() -> DeviceTree:
    """Synthetic tree with the node shapes of the stock vma2 DeviceTree that the board edits touch
    (values follow DeviceTree.vma2macosap of 26B131)."""
    s = lambda v: v.encode() + b"\0"  # noqa: E731
    cpus = [_node({"name": s(f"cpu{i}"), "reg": struct.pack("<I", i), "state": s("waiting")}) for i in range(8)]
    arm_io_children = [
        _node({"name": s("uart0"), "compatible": s("arm,pl011"), "reg": struct.pack("<QQ", 0x10010000, 0x10000)}),
        _node({"name": s("gic"), "compatible": b"gic,vmapple1\0ARM,gicv3\0",
               "reg": struct.pack("<6Q", 0, 0x10000, 0x10000, 0x400000, 0xFFF0000, 0x10000)}),
        _node({"name": s("pl031-rtc"), "compatible": s("ARM,pl031"), "reg": struct.pack("<QQ", 0x10050000, 0x1000)}),
        *[_node({"name": s(n)}) for n in ("aes", "avp-ctrr", "avp-sealed-registers", "avp-rtc", "pvpanic",
                                          "pcie", "pl061-buttons", "iosurface-mapper", "gfx",
                                          "cpu-debug-interface")],
    ]
    root = _node({"name": s("device-tree")}, [
        _node({"name": s("chosen")}),
        _node({"name": s("pram"), "device_type": s("pram"), "reg": bytes(16)}),
        _node({"name": s("cpus")}, cpus),
        _node({"name": s("arm-io"), "ranges": struct.pack("<3Q", 0, 0x10000000, 0x70000000)}, arm_io_children),
        _node({"name": s("defaults"), "serial-device": struct.pack("<I", 8)}),
        _node({"name": s("product"), "product-name": s("VirtualMac2,1"), "product-description": s("x"),
               "artwork-display-gamut": s("P3")}),
        _node({"name": s("port-virtual-1")}),
    ])
    return DeviceTree(root)


def inject_el1_shim_defines() -> list[str]:
    """The per-build XNU addresses inject_el1_shim.py passes to malum_el1_shim.c."""
    sys.path.insert(0, str(XLATE))
    import inject_el1_shim
    return inject_el1_shim.shim_defines()


def el2_defines() -> list[str]:
    """The per-build kernel addresses malum_pack.py passes to malum_el2.c."""
    sys.path.insert(0, str(XLATE))
    import kernel_builds
    return kernel_builds.DEFAULT.el2_defines()


class TestRock3aDeviceTree(unittest.TestCase):
    def setUp(self) -> None:
        self.dt = _stock_like_dt()
        board_rock3a.patch_devicetree(self.dt)

    def q(self, path: str, prop: str) -> tuple[int, ...]:
        v = self.dt.get(path, prop)
        return struct.unpack(f"<{len(v) // 8}Q", v)

    def test_display_gamut_is_srgb(self) -> None:
        # P3 gave a 10-bit display framebuffer (HasExtendedColorDisplay); the HDMI output is 8-bit sRGB
        self.assertEqual(self.dt.get("/device-tree/product", "artwork-display-gamut"), b"sRGB\x00")
        dt = _stock_like_dt()
        dt.set("/device-tree/product", "artwork-display-gamut", b"sRGB\x00")
        with self.assertRaises(ValueError):
            board_rock3a.patch_devicetree(dt)

    def test_cpus_use_rk3568_affinity(self) -> None:
        self.assertEqual([c.rsplit("/", 1)[1] for c in self.dt.children["/device-tree/cpus"]],
                         ["cpu0", "cpu1", "cpu2", "cpu3"])
        for i in range(4):
            self.assertEqual(struct.unpack("<I", self.dt.get(f"/device-tree/cpus/cpu{i}", "reg"))[0], i << 8)
        self.assertEqual(self.dt.get("/device-tree/cpus/cpu0", "state"), b"running\0")
        self.assertEqual(self.dt.get("/device-tree/cpus/cpu3", "state"), b"waiting\0")

    def test_gic_points_at_gic600_and_zeroed_msi_frame(self) -> None:
        base = self.q("/device-tree/arm-io", "ranges")[1]
        self.assertEqual(base, board_rock3a.ARM_IO_BASE)
        gicd, gicd_sz, gicr, gicr_sz, msi, msi_sz = self.q("/device-tree/arm-io/gic", "reg")
        self.assertEqual((base + gicd, gicd_sz), (0xFD400000, 0x10000))
        self.assertEqual((base + gicr, gicr_sz), (0xFD460000, 0x80000))
        self.assertEqual(base + msi, board_rock3a.MSI_STANDIN_PA)
        self.assertEqual(msi_sz, 0x10000)
        self.assertEqual(self.dt.get("/device-tree/arm-io/gic", "compatible"), b"gic,vmapple1\0ARM,gicv3\0")

    def test_rtc_standin_and_scratch_below_el2_stack(self) -> None:
        base = self.q("/device-tree/arm-io", "ranges")[1]
        self.assertEqual(base + self.q("/device-tree/arm-io/pl031-rtc", "reg")[0], board_rock3a.RTC_STANDIN_PA)
        # malum_el2.S: lowest CPU3 stack byte is EL2_STACK_TOP - 4 * 16 KiB
        b = board_rock3a
        self.assertLessEqual(b.SCRATCH_PA + b.SCRATCH_SIZE, b.EL2_STACK_TOP - 4 * b.EL2_STACK_SIZE)

    def test_serial_console_and_virtual_nodes_removed(self) -> None:
        self.assertNotIn("serial-device", self.dt.nodes["/device-tree/defaults"])
        kept = {c.rsplit("/", 1)[1] for c in self.dt.children["/device-tree/arm-io"]}
        self.assertEqual(kept, {"gic", "pl031-rtc", "cpu-debug-interface"})
        self.assertNotIn("/device-tree/port-virtual-1", self.dt.children["/device-tree"])
        self.assertEqual(self.dt.get("/device-tree/product", "product-soc-name"), b"Rockchip RK3568\0")

    def test_unexpected_gic_rejected(self) -> None:
        dt = _stock_like_dt()
        dt.set("/device-tree/arm-io/gic", "compatible", b"ARM,gicv2\0")
        with self.assertRaises(ValueError):
            board_rock3a.patch_devicetree(dt)

    def test_panic_region_published(self) -> None:
        self.assertEqual(self.q("/device-tree/pram", "reg"), (board_rock3a.PANIC_PA, board_rock3a.PANIC_SIZE))
        self.assertEqual(self.dt.get("/device-tree/chosen", "embedded-panic-log-size"),
                         struct.pack("<I", board_rock3a.PANIC_SIZE))

    def test_unexpected_pram_rejected(self) -> None:
        dt = _stock_like_dt()
        dt.set("/device-tree/pram", "reg", struct.pack("<QQ", 0x1000, 0x1000))
        with self.assertRaises(ValueError):
            board_rock3a.patch_devicetree(dt)

    def test_panic_region_is_xnu_dram_outside_allocatable_memory(self) -> None:
        # pmap_map_bd_with_options maps a write-combined range outside /chosen dram-base..dram-size
        # as Device-GRE, where bzero's `dc zva` faults (run 5); below topOfKernelData XNU allocates nothing.
        b = board_rock3a
        top_kd = (b.BA_PA + 0x10000 + 0x3fffff) & ~0x3fffff
        self.assertEqual(b.PANIC_PA % 0x4000, 0)
        self.assertGreaterEqual(b.PANIC_PA, b.BA_PA + 0x10000)
        self.assertLessEqual(b.PANIC_PA + b.PANIC_SIZE, min(top_kd, b.RD_PA))
        self.assertGreaterEqual(b.PANIC_PA, b.PHYS_BASE)
        self.assertLessEqual(b.PANIC_PA + b.PANIC_SIZE, b.PHYS_BASE + b.mem_size(b.PHYS_BASE))

    def test_memory_stops_below_mmio_hole(self) -> None:
        self.assertEqual(board_rock3a.PHYS_BASE + board_rock3a.mem_size(board_rock3a.PHYS_BASE), 0xF0000000)

    def test_stage1_uart_uses_16550_lsr(self) -> None:
        asm = board_rock3a.stage1_puts_asm()
        self.assertIn("[x20, #0x14]", asm)
        self.assertIn("tbnz    w2, #5, 3f", asm)
        self.assertIn("subs    w3, w3, #1", asm)
        self.assertNotIn("#0x18", asm)


class TestRock3aPackCli(unittest.TestCase):
    def test_rejects_pi_only_options(self) -> None:
        pack = _load("malum_pack_rock3a_cli", XLATE / "malum_pack.py")
        for extra in (["--with-ramdisk"], ["--bt-hcd", "x.hcd"], ["--no-keep-rtc"], ["--el2-ramdisk-check"],
                      ["--cpus", "0"], ["--cpus", "-1"], ["--cpus", "8"]):
            argv = ["malum_pack.py", "--board", "rock3a", *extra]
            with self.subTest(extra=extra), unittest.mock.patch.object(sys, "argv", argv):
                with self.assertRaises(SystemExit) as cm:
                    pack.main()
                self.assertIn("rock3a", str(cm.exception))

    def test_console_boot_args(self) -> None:
        # No -v and no XNU spinner (which would draw into the logo's console RAM) by default.
        self.assertEqual(board_rock3a.console_args(False), ["-noprogress"])
        self.assertEqual(board_rock3a.console_args(True), ["-v"])
        pack = _load("malum_pack_rock3a_verbose", XLATE / "malum_pack.py")
        self.assertFalse(pack.build_parser().parse_args(["--board", "rock3a"]).rock3a_verbose)
        with unittest.mock.patch.object(sys, "argv", ["malum_pack.py", "--rock3a-verbose"]):
            with self.assertRaises(SystemExit) as cm:
                pack.main()
            self.assertIn("--board rock3a", str(cm.exception))

    def test_board_defaults(self) -> None:
        pack = _load("malum_pack_rock3a_defaults", XLATE / "malum_pack.py")
        args = pack.build_parser().parse_args(["--board", "rock3a"])
        self.assertEqual(args.board, "rock3a")
        self.assertIsNone(args.extra_args)  # main() substitutes malum_rock3a=1
        self.assertEqual(pack.build_parser().parse_args([]).board, "pi5")

    def test_load_address_keeps_booti_in_place(self) -> None:
        self.assertEqual((board_rock3a.ROCK3A_LOAD_PA - 0x80000) % 0x200000, 0)


class TestRock3aPcie(unittest.TestCase):
    exe: Path
    _tmp: tempfile.TemporaryDirectory[str]

    @classmethod
    def setUpClass(cls) -> None:
        cxx = shutil.which("clang++") or shutil.which("g++")
        if cxx is None:
            raise unittest.SkipTest("no C++ compiler")
        cls._tmp = tempfile.TemporaryDirectory()
        cls.exe = Path(cls._tmp.name) / "rock3a_pcie_driver"
        proc = subprocess.run([cxx, "-std=c++20", "-O1", "-Wall", "-Wextra", "-Werror", "-I", str(KEXT),
                               str(DRIVER), "-o", str(cls.exe)], capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            cls._tmp.cleanup()
            raise AssertionError(proc.stderr)

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def test_cases_listed(self) -> None:
        out = subprocess.run([str(self.exe)], capture_output=True, text=True, check=True).stdout.split()
        self.assertEqual(out, PCIE_CASES)

    def test_cases(self) -> None:
        for case in PCIE_CASES:
            with self.subTest(case=case):
                proc = subprocess.run([str(self.exe), case], capture_output=True, text=True, check=False)
                self.assertEqual(proc.returncode, 0, proc.stdout)


class TestRock3aPeripherals(unittest.TestCase):
    def test_rtc(self):
        self.run_driver("rock3a_rtc_driver", ["rtc_roundtrip", "rtc_rejects", "i2c_values", "transfers"])

    def test_usb(self):
        self.run_driver("rock3a_usb_driver", ["masked_writes", "register_offsets", "controller_table",
                                             "superspeed_state", "dwc3_values", "clocks_and_gpio"])

    def test_sensors_and_board(self):
        self.run_driver("rock3a_board_driver", ["identity", "tsadc", "tsadc_setup", "pipe", "cpu", "storage"])

    def test_mali_bring_up(self):
        self.run_driver("rock3a_gpu_driver", ["ready", "refused_before_gpu", "not_g52", "resets",
                                              "power_timeout", "already_on", "raises_clock", "keeps_clock",
                                              "measures_clock", "raises_clock_fast", "keeps_clock_fast",
                                              "falls_back_to_gpll"])

    def test_cpu_clock_raise(self):
        self.run_driver("rock3a_cpufreq_driver", ["raises", "already", "no_scmi", "vdd_fails", "refused_goes_back", "back_confirmed_by_rate",
                                                  "keeps_voltage_if_not_back", "levels", "level_up", "level_down",
                                                  "scmi_messages"])

    def test_vmm_present_hidden_from_windowserver(self):
        self.run_driver("rock3a_vmm_present_driver", ["hidden_from_windowserver", "others_see_device_tree",
                                                      "no_vmm_in_device_tree"])

    def test_mali_write_value_job(self):
        self.run_driver("rock3a_gpu_job_driver", ["writes_value", "syncs", "pool", "layout", "faults", "timeout_stops_slot", "long_job_completes",
                                                  "refuses", "disables"])

    def test_mali_gpu_address_space(self):
        self.run_driver("rock3a_gpu_vm_driver", ["maps", "unmaps", "free_list", "bounds"])

    def run_driver(self, name, cases) -> None:
        cxx = shutil.which("clang++") or shutil.which("g++")
        if cxx is None:
            self.skipTest("no C++ compiler")
        with tempfile.TemporaryDirectory() as td:
            exe = Path(td) / name
            proc = subprocess.run([cxx, "-std=c++20", "-O1", "-Wall", "-Wextra", "-Werror", "-I", str(KEXT),
                                   str(DRIVER.with_name(name + ".cpp")), "-o", str(exe)],
                                  capture_output=True, text=True, check=False)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            listed = subprocess.run([str(exe)], capture_output=True, text=True, check=True).stdout.split()
            self.assertEqual(listed, cases)
            for case in cases:
                with self.subTest(case=case):
                    run = subprocess.run([str(exe), case], capture_output=True, text=True, check=False)
                    self.assertEqual(run.returncode, 0, run.stdout)


class TestRock3aBootScript(unittest.TestCase):
    def test_legacy_header_and_crc(self) -> None:
        import boot_scr
        script = (REPO_ROOT / "config" / "rock3a-boot.cmd").read_bytes()
        blob = boot_scr.build(script)
        info = boot_scr.verify(blob)
        self.assertEqual((info["size"], info["name"]), (len(script), "boot.scr"))
        self.assertEqual(blob[:4], bytes.fromhex("27051956"))
        self.assertEqual(blob[28:32], bytes([5, 22, 6, 0]))  # Linux, ARM64, script, no compression
        # source() treats scripts as one-component legacy multi-images, not raw text.
        self.assertEqual(struct.unpack_from(">I", blob, 12)[0], len(script) + 8)
        self.assertEqual(struct.unpack_from(">II", blob, 64), (len(script), 0))
        self.assertEqual(blob[72:], script)
        for corrupt in (blob[:-1] + bytes([blob[-1] ^ 1]), blob[:8] + bytes([blob[8] ^ 1]) + blob[9:]):
            with self.assertRaises(ValueError):
                boot_scr.verify(corrupt)

    def test_table_required_even_with_valid_crcs(self) -> None:
        import boot_scr
        script = b"echo test\n"
        header = bytearray(boot_scr.build(script)[:64])
        for table in (b"", struct.pack(">II", 0, 0), struct.pack(">II", len(script), 1),
                      struct.pack(">II", len(script) + 1, 0)):
            data = table + script
            struct.pack_into(">I", header, 12, len(data))
            struct.pack_into(">I", header, 24, zlib.crc32(data))
            struct.pack_into(">I", header, 4, 0)
            struct.pack_into(">I", header, 4, zlib.crc32(header))
            with self.subTest(table=table), self.assertRaises(ValueError):
                boot_scr.verify(bytes(header) + data)

class TestNvmeBuilderToolPaths(unittest.TestCase):
    def test_bare_out_name_resolves_helpers_absolutely(self) -> None:
        mod = _load("build_nvme_image_tools", XLATE / "build_nvme_image.py")
        tools, grow, grow_xart = mod.tool_paths(Path("malum-rock3a-nvme.img"), None)
        self.assertTrue(tools.is_absolute() and grow.is_absolute() and grow_xart.is_absolute())
        self.assertEqual(grow, tools / "apfs_grow")
        explicit, grow2, _ = mod.tool_paths(Path("work/x.img"), Path("/tmp/tools"))
        self.assertEqual((explicit, grow2), (Path("/tmp/tools"), Path("/tmp/tools/apfs_grow")))


class TestRock3aMalumProfile(unittest.TestCase):
    def test_flat_boot_layout_and_uboot_contract(self) -> None:
        text = (REPO_ROOT / "config" / "rock3a-boot.cmd").read_text()
        for needle in ("setenv malum_addr 0x10080000", f"setenv malum_fdt {board_rock3a.FDT_PA:#x}",
                       "/@KERNEL_NAME@", "/rk3568-rock-3a.dtb", "/R3ID.TXT",
                       "fatwrite", "root=PARTUUID=", "booti ${malum_addr} - ${malum_fdt}"):
            self.assertIn(needle, text)
        # build_nvme_image.py copies only regular files, so BOOT must stay flat.
        self.assertNotIn("/dtb/", text)
        rest = text
        for key in ("@KERNEL_NAME@", "@KERNEL_HEX@", "@DTB_HEX@", "@MSGHDR_PA@", "@MSGBUF_PA@", "@MSGBUF_HEX@"):
            rest = rest.replace(key, "")
        self.assertNotIn("@", rest)
        rendered = text.replace("@KERNEL_HEX@", format(82219072, "x")).replace("@DTB_HEX@", format(125536, "x"))
        self.assertIn('"4e69040"', rendered)
        self.assertIn('"1ea60"', rendered)

    @unittest.skipUnless(shutil.which("mkimage"), "U-Boot mkimage not installed")
    def test_matches_uboot_mkimage(self) -> None:
        import boot_scr
        cmd = REPO_ROOT / "config" / "rock3a-boot.cmd"
        with tempfile.TemporaryDirectory() as tmp:
            ref = Path(tmp) / "boot.scr"
            subprocess.run(["mkimage", "-A", "arm64", "-O", "linux", "-T", "script", "-C", "none",
                            "-n", "boot.scr", "-d", str(cmd), str(ref)], check=True,
                           env={**os.environ, "SOURCE_DATE_EPOCH": "0"}, capture_output=True)
            self.assertEqual(boot_scr.build(cmd.read_bytes()), ref.read_bytes())



def _c_defines(path: Path) -> dict[str, int]:
    defs = {}
    for line in path.read_text().splitlines():
        parts = line.split()
        if len(parts) >= 3 and parts[0] == "#define":
            try:
                defs[parts[1]] = int(parts[2].rstrip("ULu"), 0)
            except ValueError:
                pass
    return defs


class TestRock3aPhysicalLayout(unittest.TestCase):
    """The ROCK 3A layout is the Pi 5 layout moved down by LAYOUT_SHIFT with the same VIRT_BASE."""

    def setUp(self) -> None:
        self.pack = _load("malum_pack_rock3a_layout", XLATE / "malum_pack.py")
        self.b = board_rock3a

    def test_kernel_vas_unchanged(self) -> None:
        b, pack = self.b, self.pack
        self.assertEqual(b.LAYOUT_SHIFT % 0x2000000, 0)  # 16 KiB-granule L2 block: VA and PA stay congruent
        pi5, rock3a = pack.phys_layout(False), pack.phys_layout(True)
        self.assertEqual(pi5, (pack.EL2_PA, pack.PHYS_BASE, pack.TC_PA, pack.KC_PA, pack.DT_PA, pack.BA_PA, pack.RD_PA))
        self.assertEqual(rock3a, (b.EL2_PA, b.PHYS_BASE, b.TC_PA, b.KC_PA, b.DT_PA, b.BA_PA, b.RD_PA))
        for pi5_pa, pa in zip(pi5[1:], rock3a[1:]):  # every kernel-side address; EL2 is not XNU memory
            self.assertEqual(pi5_pa - pa, b.LAYOUT_SHIFT)
            self.assertEqual(pack.VIRT_BASE + (pa - b.PHYS_BASE), pack.VIRT_BASE + (pi5_pa - pack.PHYS_BASE))
        self.assertEqual(pack.VIRT_BASE + (b.KC_PA - b.PHYS_BASE), 0xFFFFFE0007004000)  # kernel_builds.VIRT_BASE

    def test_xnu_gets_one_more_gib(self) -> None:
        b = self.b
        managed = b.mem_size(b.PHYS_BASE) - b.FB_RESERVE
        self.assertEqual(managed, 0xEF800000 - 0x02F04000)
        self.assertEqual(managed - (b.mem_size(self.pack.PHYS_BASE) - b.FB_RESERVE), b.LAYOUT_SHIFT)

    def test_low_areas_are_disjoint_and_below_xnu(self) -> None:
        b = self.b
        b.check_static_layout()
        self.assertGreaterEqual(b.FDT_PA, 0x200000)  # mainline U-Boot DRAM start: BL31 and SCMI below
        self.assertLessEqual(b.FDT_PA + b.FDT_MAX, b.SCRATCH_PA)  # stage 1 records an FDT only below scratch
        self.assertLessEqual(b.EL2_STACK_TOP, b.EL2_PA)
        for name, value in (("MLOG_PA", 0x03C00000), ("PANIC_PA", 0x00800000), ("MLOG_PA", b.SCRATCH_PA - 0x1000)):
            with self.subTest(name=name, value=value), unittest.mock.patch.object(b, name, value):
                with self.assertRaises(ValueError):
                    b.check_static_layout()

    def test_load_window_is_above_every_destination(self) -> None:
        b = self.b
        top_kd = (b.BA_PA + 0x10000 + 0x3fffff) & ~0x3fffff
        self.assertGreaterEqual(b.ROCK3A_LOAD_PA, top_kd)
        self.assertGreaterEqual(b.ROCK3A_LOAD_LIMIT - b.ROCK3A_LOAD_PA, 96 * 1024 * 1024)
        self.assertTrue(b.PHYS_BASE <= b.ROCK3A_LOAD_PA and b.ROCK3A_LOAD_LIMIT <= b.FB_PA)

    def test_c_and_kext_constants_match(self) -> None:
        b = self.b
        layout = _c_defines(XLATE / "rock3a_layout.h")
        self.assertEqual(layout, {"ROCK3A_EL2_STACK_TOP": b.EL2_STACK_TOP, "ROCK3A_PHYS_BASE": b.PHYS_BASE,
                                  "ROCK3A_KC_PA": b.KC_PA, "ROCK3A_BOOT_ARGS_PA": b.BA_PA,
                                  "ROCK3A_RAMDISK_PA": b.RD_PA, "ROCK3A_FB_PA": b.FB_PA})
        self.assertEqual(_c_defines(XLATE / "rock3a_mlog.h")["MLOG_XNU_CLEAN_PA"], b.KC_PA)
        vo = (REPO_ROOT / "malum-kext/rock3a/rk3568_vo_soc.hpp").read_text()
        self.assertIn(f"kFramebuffer = {b.FB_PA:#x}u", vo)
        self.assertIn(f"kXnuDramBase = {b.PHYS_BASE:#010x}u", vo)
        boot = (REPO_ROOT / "config/rock3a-boot.cmd").read_text()
        self.assertIn(f"setenv malum_fdt {b.FDT_PA:#x}", boot)
        self.assertIn(f"{b.PANIC_PA:#x} /R3LOG/PANIC.BIN {b.PANIC_SIZE:x}", boot)


class TestRock3aFramebuffer(unittest.TestCase):
    def test_graphics_console_and_early_clear(self):
        # v_display 1: XNU's graphics console, under the kext's boot logo; 0 only for --rock3a-verbose.
        self.assertEqual(board_rock3a.boot_video(0xef800000), (0xef800000, 1, 7680, 1920, 1080, 32))
        self.assertEqual(board_rock3a.boot_video(0xef800000, verbose=True), (0xef800000, 0, 7680, 1920, 1080, 32))
        with self.assertRaises(ValueError):
            board_rock3a.boot_video(0xef400000)
        asm = board_rock3a.stage1_clear_scratch_asm()
        for boundary in (0x02000000, 0x02020000, 0xef800000, 0xf0000000):
            self.assertIn(f"={boundary:#x}", asm)
        self.assertEqual(asm.count("dc      cvac"), 2)
        self.assertNotIn("x17", asm)  # firmware DTB pointer survives the clear

    def test_framebuffer_reserve_holds_1080p_at_top_of_xnu_memory(self) -> None:
        self.assertGreaterEqual(board_rock3a.FB_RESERVE, board_rock3a.FB_STRIDE * board_rock3a.FB_HEIGHT)
        b = board_rock3a
        self.assertEqual(b.PHYS_BASE + b.mem_size(b.PHYS_BASE) - b.FB_RESERVE,
                         board_rock3a.FB_PA)
        self.assertEqual(board_rock3a.FB_PA % 0x200000, 0)


@unittest.skipUnless(CROSS_CC and CROSS_OBJCOPY, "needs AArch64 GCC or Clang/LLD and objcopy")
class TestRock3aCrossBuilds(unittest.TestCase):
    def _text_words(self, elf: Path, td: Path) -> list[int]:
        # Relocatable .text.* sections can all have address zero. Dump them separately so
        # objcopy cannot overlay the GIC helpers with another function at the same address.
        words = []
        for section in (".text", ".text.entry", ".text.gicv2"):
            out = td / (elf.stem + section)
            subprocess.run([CROSS_OBJCOPY, "-O", "binary", "-j", section, str(elf), str(out)], check=True)
            data = out.read_bytes()
            if section == ".text.gicv2":
                self.assertGreater(len(data), 0)
            words.extend(w for w, in struct.iter_unpack("<I", data[:len(data) // 4 * 4]))
        return words

    def _group0(self, words: list[int]) -> list[str]:
        return [n for n, enc in GROUP0_SYSREG_ENCODINGS.items() if any((w & 0xFFFFFFE0) == enc for w in words)]

    def test_el1_shim_ns_only_never_touches_group0(self) -> None:
        with tempfile.TemporaryDirectory() as tdn:
            td = Path(tdn)
            base = [*CROSS_CC, "-ffreestanding", "-nostdlib", "-O2", "-mgeneral-regs-only", "-ffixed-x18",
                    "-fno-pic", "-fno-stack-protector", *inject_el1_shim_defines(), "-c", str(XLATE / "malum_el1_shim.c")]
            subprocess.run([*base, "-mcpu=cortex-a55", "-DMALUM_GICV3_NS_ONLY", "-o", str(td / "ns.o")], check=True)
            subprocess.run([*base, "-mcpu=cortex-a76", "-o", str(td / "pi5.o")], check=True)
            self.assertEqual(self._group0(self._text_words(td / "ns.o", td)), [])
            # Control: the default build does read ICC_IAR0_EL1, so the scan can see Group 0 accesses.
            self.assertIn("ICC_IAR0_EL1", self._group0(self._text_words(td / "pi5.o", td)))

    def test_el2_rock3a_builds_without_rwx(self) -> None:
        with tempfile.TemporaryDirectory() as tdn:
            elf = Path(tdn) / "el2.elf"
            linker = ["-fuse-ld=lld"] if CROSS_CC[0] == "clang" else []
            subprocess.run([*CROSS_CC, *linker, "-ffreestanding", "-nostdlib", "-Os", "-Wall", "-Wextra", "-Werror",
                            "-mcpu=cortex-a55", "-DTARGET_ROCK3A", *el2_defines(), "-Wl,--build-id=none",
                            "-Wl,-T," + str(XLATE / "malum_el2.ld"),
                            f"-Wl,--defsym=MALUM_EL2_BASE={board_rock3a.EL2_PA:#x}", str(XLATE / "malum_el2.S"),
                            str(XLATE / "malum_el2.c"), "-o", str(elf)], check=True)

            data = elf.read_bytes()
            self.assertEqual(data[:6], b"\x7fELF\x02\x01")
            self.assertEqual(struct.unpack_from("<Q", data, 24)[0], board_rock3a.EL2_PA)  # e_entry: linked there
            phoff, = struct.unpack_from("<Q", data, 32)
            entsize, count = struct.unpack_from("<HH", data, 54)
            loads = [struct.unpack_from("<II", data, phoff + i * entsize) for i in range(count)]
            flags = [f for kind, f in loads if kind == 1]
            self.assertIn(5, flags)  # executable text
            self.assertIn(6, flags)  # writable data
            self.assertFalse(any(f & 3 == 3 for f in flags))

    def test_el2_targets_are_exclusive(self) -> None:
        proc = subprocess.run([*CROSS_CC, "-ffreestanding", "-nostdlib", "-DTARGET_PI5", "-DTARGET_ROCK3A", *el2_defines(),
                               "-c", str(XLATE / "malum_el2.c"), "-o", os.devnull],
                              capture_output=True, text=True, check=False)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("mutually exclusive", proc.stderr)


class TestGicv3Group0Patch(unittest.TestCase):
    def setUp(self) -> None:
        self.inj = _load("inject_el1_shim_rock3a", XLATE / "inject_el1_shim.py")
        sites = (*self.inj.GICV3_GROUP0_WRITES, self.inj.RESET_VECTOR_CPU_MASK[:2])
        self.kc = bytearray(max(va for va, _ in sites) - self.inj.VIRT_BASE + 4)
        for va, orig in sites:
            struct.pack_into("<I", self.kc, va - self.inj.VIRT_BASE, orig)

    def test_patches_both_writes(self) -> None:
        self.inj.patch_gicv3_ns_only(self.kc, allow_already_patched=False)
        for va, _ in self.inj.GICV3_GROUP0_WRITES:
            self.assertEqual(self.inj.rd32(self.kc, va), self.inj.NOP_INSN)

    @staticmethod
    def _and_imm64(insn: int) -> tuple[int, int, int]:
        """(rd, rn, mask) of AND (immediate, 64-bit, N=1); enough for the reset-vector mask."""
        assert insn & 0xFFC00000 == 0x92400000, hex(insn)
        immr, imms = (insn >> 16) & 0x3F, (insn >> 10) & 0x3F
        ones = (1 << (imms + 1)) - 1
        mask = ((ones >> immr) | (ones << (64 - immr))) & (2**64 - 1) if immr else ones
        return insn & 31, (insn >> 5) & 31, mask

    def test_reset_vector_matches_cpus_by_aff1(self) -> None:
        va, orig, new = self.inj.RESET_VECTOR_CPU_MASK
        self.assertEqual(self._and_imm64(orig), (0, 15, 0xFF))
        self.inj.patch_gicv3_ns_only(self.kc, allow_already_patched=False)
        self.assertEqual(self.inj.rd32(self.kc, va), new)
        rd, rn, mask = self._and_imm64(new)
        self.assertEqual((rd, rn), (0, 15))
        # EL1 reads VMPIDR = 0x80000000 | cpu << 8 (malum_el2.c); cpu_phys_id is the DT cpuN/reg.
        dt = _stock_like_dt()
        board_rock3a.patch_devicetree(dt)
        for cpu in range(4):
            phys_id = struct.unpack("<I", dt.get(f"/device-tree/cpus/cpu{cpu}", "reg"))[0]
            self.assertEqual((0x80000000 | cpu << 8) & mask, phys_id)
        # The stock Aff0 mask gives every core the key of CPU 0.
        self.assertEqual({(0x80000000 | cpu << 8) & self._and_imm64(orig)[2] for cpu in range(4)}, {0})

    def test_fresh_patch_rejects_already_patched_or_foreign_bytes(self) -> None:
        self.inj.patch_gicv3_ns_only(self.kc, allow_already_patched=False)
        with self.assertRaises(RuntimeError):
            self.inj.patch_gicv3_ns_only(self.kc, allow_already_patched=False)
        self.inj.patch_gicv3_ns_only(self.kc, allow_already_patched=True)  # reinject is idempotent
        va = self.inj.GICV3_GROUP0_WRITES[0][0]
        struct.pack_into("<I", self.kc, va - self.inj.VIRT_BASE, 0x12345678)
        with self.assertRaises(RuntimeError):
            self.inj.patch_gicv3_ns_only(self.kc, allow_already_patched=True)

    def test_board_shim_flags(self) -> None:
        self.assertIn("-DMALUM_GICV3_NS_ONLY", self.inj.BOARD_SHIM_FLAGS["rock3a"])
        self.assertNotIn("-DMALUM_GICV3_NS_ONLY", self.inj.BOARD_SHIM_FLAGS["pi5"])


class TestRock3aKextSources(unittest.TestCase):
    def test_rock3a_suite_has_no_pi_hardware_drivers(self) -> None:
        build = _load("build_malum_kext_rock3a", KEXT / "build_malum_kext.py")
        pi_only = {"vc_mailbox.cpp", "pcie_bcm2712.cpp", "nvme_host_bcm2712.cpp", "led_bcm2712.cpp",
                   "malum_pi5_entry.cpp", "rp1_bus.cpp"}
        self.assertFalse(pi_only & set(build.ROCK3A_SOURCES))
        self.assertIn("nvme_host_rk3568.cpp", build.ROCK3A_SOURCES)
        self.assertNotIn("nvme_host_rk3568.cpp", build.SOURCES)
        self.assertIn("nvme_host_bcm2712.cpp", build.SOURCES)
        self.assertIn("xhci_host_rp1.cpp", build.SOURCES)
        self.assertNotIn("xhci_host_rp1.cpp", build.ROCK3A_SOURCES)
        for adapter in ("xhci_host_rk3568.cpp", "eth_dwmac_rk3568.cpp", "rtc_hym8563.cpp",
                        "tsadc_rk3568.cpp", "display_rk3568.cpp", "bootlogo_rk3568.cpp"):
            self.assertIn(adapter, build.ROCK3A_SOURCES)
            self.assertNotIn(adapter, build.SOURCES)


    def test_deployable_rock3a_build_needs_the_logo_source(self) -> None:
        env = {k: v for k, v in os.environ.items() if k != "MALUM_IPSW"}
        proc = subprocess.run([sys.executable, str(KEXT / "build_malum_kext.py"), "--board", "rock3a"],
                              capture_output=True, text=True, env=env, check=False, timeout=30)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("--ipsw", proc.stderr)


if __name__ == "__main__":
    unittest.main()
