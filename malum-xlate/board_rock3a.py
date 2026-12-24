"""Radxa ROCK 3A (Rockchip RK3568) board description for malum_pack.py.

Boot contract (see docs/ROCK3A.md):
  - U-Boot (with Rockchip/TF-A BL31 at EL3) loads the packed image at ROCK3A_LOAD_PA and
    enters stage 1 at EL2 with x0 = FDT, which must stay below SCRATCH_PA (fdt_high=~0).
  - TrustCache, kernelcache, DeviceTree and boot_args use the Pi 5 layout (malum_pack.py) moved
    down by LAYOUT_SHIFT with the same VIRT_BASE, so no translated kernel address changes.
  - XNU manages PHYS_BASE..FB_PA only: RK3568 maps MMIO at 0xf0000000..0xffffffff
    and boot_args describes one contiguous range. RAM above 4 GiB stays unused.

Register addresses are from Linux arch/arm64/boot/dts/rockchip/rk356x-base.dtsi.
"""
from __future__ import annotations

import struct

from appledt import DeviceTree

# U-Boot load address. booti keeps an image with header flag bit 3 in place when
# (addr - text_offset) is 2 MiB aligned; text_offset is 0x80000. The image lies in what later is
# XNU RAM, above everything stage 1 copies (it copies downwards) and below ROCK3A_LOAD_LIMIT,
# far from U-Boot's relocated copy at the top of bank 0.
ROCK3A_LOAD_PA = 0x10080000
ROCK3A_LOAD_LIMIT = 0x30000000
DRAM_BANK0_END = 0xF0000000      # RK3568 DRAM below the 4 GiB MMIO window (4 GB and 8 GB boards)

# Physical layout, mirrored by rock3a_layout.h. XNU addresses kernel memory as VIRT_BASE + (PA -
# PHYS_BASE), so moving PHYS_BASE and every kernel-side PA down by the same amount keeps all kernel
# VAs. The shift is a multiple of 32 MiB (the 16 KiB-granule L2 block), so VA and PA stay congruent
# for block mappings. XNU gets PHYS_BASE..FB_PA, about 3.70 GiB instead of 2.70 GiB.
# Below PHYS_BASE: TF-A BL31 (0x40000..) and the SCMI page (0x10f000) under 2 MiB, where mainline
# U-Boot starts DRAM, then FDT_PA, MLOG_PA, SCRATCH_PA and the EL2 stub.
LAYOUT_SHIFT = 0x40000000
PHYS_BASE = 0x02F04000
TC_PA = PHYS_BASE
KC_PA = 0x03004000
DT_PA = 0x08200000
BA_PA = 0x08280000
RD_PA = 0x08400000               # no ramdisk on ROCK 3A; bounds the panic region
EL2_PA = 0x02080000
EL2_STACK_TOP = 0x0207F000       # CPU n stack: EL2_STACK_TOP - n * 16 KiB, downwards (malum_el2.S)
EL2_STACK_SIZE = 0x4000
FDT_PA = 0x01000000              # config/rock3a-boot.cmd malum_fdt; stage 1 accepts up to 1 MiB
FDT_MAX = 0x100000

# RAM that SPL and U-Boot 2026.04 (build/spi-rock3a-202604 config) and the save phase of
# config/rock3a-boot.cmd write before the RAM areas of a logged run are saved: BL31 and SCMI,
# SPL FIT staging (0x200000), U-Boot (0x800000), scriptaddr/pxefile_addr_r, SPL/U-Boot stacks,
# malloc and BSS (0x3e00000, 0x3f00000, 0x3f80000), and r3buf/r3chk. MLOG, the panic region and
# XNU's message buffer must lie outside.
UBOOT_RESET_RAM = ((0x00000000, 0x00400000), (0x00800000, 0x00900000), (0x00C00000, 0x00F00000),
                   (0x03800000, 0x03F88000), (0x09000000, 0x09200000))
UART2_PA = 0xFE660000            # snps,dw-apb-uart, reg-shift 2 (U-Boot console, 1500000 8N1)
GICD_PA, GICD_SIZE = 0xFD400000, 0x10000
GICR_PA, GICR_SIZE = 0xFD460000, 0x80000  # 4 x 128 KiB GIC-600 redistributor frames

# Zeroed, XNU-unmanaged scratch page(s) below the EL2 stub, cleared by stage 1:
#   +0x00000: pl031-rtc stand-in. RK3568 has no PL031; RTCDR reads 0 until the HYM8563 takes over.
#   +0x10000: third vma2 GIC region (VMApple MSI frame). MSI_TYPER reads 0 = no MSI SPIs;
#             the NVMe driver polls and the stock PCIe node is removed.
SCRATCH_PA = 0x02000000
SCRATCH_SIZE = 0x20000
RTC_STANDIN_PA = SCRATCH_PA
MSI_STANDIN_PA = SCRATCH_PA + 0x10000

ARM_IO_BASE = SCRATCH_PA          # /arm-io ranges parent base (must be non-zero)
ARM_IO_SIZE = 0x100000000 - ARM_IO_BASE

# Reserve scanout above managed RAM. The VOP2 driver accepts only this boot console layout.
FB_WIDTH, FB_HEIGHT = 1920, 1080
FB_STRIDE = FB_WIDTH * 4
FB_RESERVE = 8 * 1024 * 1024
FB_PA = DRAM_BANK0_END - FB_RESERVE

# RAM boot log (malum-xlate/rock3a_mlog.h): text rings that survive a warm reset, saved by the
# next boot.scr as MLOG.BIN. Between the firmware FDT and the scratch page, outside UBOOT_RESET_RAM.
MLOG_PA = 0x01800000
MLOG_SIZE = 0x41000
MLOG_MAGIC = 0x31524448474F4C4D   # b"MLOGHDR1"
MLOG_CPU_OFF, MLOG_CPU_STRIDE = 0x40, 0x40
MLOG_RING_OFF, MLOG_RING_SIZE = 0x1000, 0x10000
MLOG_UBOOT_STAMP = (0x4D4C4F47, 0xB2B3B0B8)
# XNU's embedded panic region (/pram reg + /chosen embedded-panic-log-size). Without it arm64 XNU
# keeps no panic text at all (debug_log_init: "gPanicBase is still not initialized"). XNU maps it
# with io_map(VM_WIMG_WCOMB); pmap_map_bd_with_options makes that Normal non-cacheable only inside
# /chosen dram-base..dram-size and Device-GRE outside it, where bzero's `dc zva` faults (run 5 hung
# there with the region at 0x30100000). So it sits inside XNU's DRAM, in the gap between the
# boot_args page and topOfKernelData (malum_pack checks this): XNU never allocates below
# topOfKernelData and the save-phase boot.scr loads nothing there. Writes reach DRAM uncached;
# boot.scr saves the region as PANIC.BIN.
PANIC_PA = 0x08300000
PANIC_SIZE = 0x20000

CPU_COUNT = 4
CPU_MAX_HZ = 1_992_000_000        # highest RK3568 OPP in rk3568.dtsi

DROPPED_ARM_IO = ("uart0", "pcie", "aes", "avp-ctrr", "avp-rtc", "avp-sealed-registers", "gfx",
                  "pl061-buttons", "pvpanic", "iosurface-mapper")


def mem_size(phys_base: int) -> int:
    return DRAM_BANK0_END - phys_base


def outside_uboot_reset_ram(start: int, end: int) -> bool:
    return all(end <= lo or hi <= start for lo, hi in UBOOT_RESET_RAM)


def check_static_layout() -> None:
    """The areas below PHYS_BASE are disjoint, and the saved RAM areas survive a warm reset."""
    low = ((0x200000, 0x200000), (FDT_PA, FDT_PA + FDT_MAX), (MLOG_PA, MLOG_PA + MLOG_SIZE),
           (SCRATCH_PA, SCRATCH_PA + SCRATCH_SIZE),
           (EL2_STACK_TOP - CPU_COUNT * EL2_STACK_SIZE, EL2_STACK_TOP), (EL2_PA, EL2_PA + 0x10000),
           (PHYS_BASE, PHYS_BASE))
    if any(a_end > b_start for (_, a_end), (b_start, _) in zip(low, low[1:])):
        raise ValueError("ROCK 3A areas below PHYS_BASE overlap or are out of order")
    if not (outside_uboot_reset_ram(MLOG_PA, MLOG_PA + MLOG_SIZE) and
            outside_uboot_reset_ram(PANIC_PA, PANIC_PA + PANIC_SIZE)):
        raise ValueError("ROCK 3A RAM log or panic region overlaps RAM that U-Boot writes on restart")
    if not (TC_PA == PHYS_BASE < KC_PA < DT_PA < BA_PA < RD_PA and PHYS_BASE % 0x4000 == 0):
        raise ValueError("ROCK 3A kernel-side layout is out of order or misaligned")


def _arm_io_offset(pa: int, size: int) -> int:
    if not (ARM_IO_BASE <= pa and pa + size <= ARM_IO_BASE + ARM_IO_SIZE):
        raise ValueError(f"{pa:#x}+{size:#x} outside the ROCK 3A /arm-io window")
    return pa - ARM_IO_BASE


def _drop(dt: DeviceTree, parent: str, name: str) -> None:
    path = f"{parent}/{name}"
    if path in dt.children.get(parent, []):
        dt.children[parent].remove(path)
        del dt.nodes[path]


def patch_devicetree(dt: DeviceTree) -> None:
    """Board-specific edits to the stock vma2 DeviceTree. malum_pack.py applies the
    board-independent memory, NVRAM and /chosen edits."""
    dt.put("/device-tree/chosen", "dram-type", b"LPDDR4\x00")
    if dt.get("/device-tree/pram", "reg") != bytes(16):
        raise ValueError("unexpected stock vma2 /pram reg; expected an empty placeholder")
    dt.set("/device-tree/pram", "reg", struct.pack("<QQ", PANIC_PA, PANIC_SIZE))
    dt.put("/device-tree/chosen", "embedded-panic-log-size", struct.pack("<I", PANIC_SIZE))
    dt.set("/device-tree/product", "product-name", b"Radxa ROCK 3A\x00")
    dt.set("/device-tree/product", "product-description", b"Radxa ROCK 3A running Project Malum\x00")
    dt.put("/device-tree/product", "product-soc-name", b"Rockchip RK3568\x00")
    # The stock vma2 product says P3, so MobileGestalt answers HasExtendedColorDisplay and QuartzCore picks a
    # 10-bit BGRA10_XR display framebuffer (the Mali back end renders no XR formats). The board's HDMI output is
    # 8-bit sRGB (mfb_rk3568 ColorElements). See also rock3a/vmm_present_rk3568.hpp.
    if dt.get("/device-tree/product", "artwork-display-gamut") != b"P3\x00":
        raise ValueError("unexpected stock vma2 /product artwork-display-gamut; expected P3")
    dt.set("/device-tree/product", "artwork-display-gamut", b"sRGB\x00")

    cpus = "/device-tree/cpus"
    for i in range(CPU_COUNT, 32):
        _drop(dt, cpus, f"cpu{i}")
    for i in range(CPU_COUNT):
        cpu = f"{cpus}/cpu{i}"
        if cpu not in dt.nodes:
            raise ValueError(f"Missing {cpu} in the vma2 DeviceTree")
        # AppleARMGICv3 builds ICC_SGI1R targets and finds redistributors from this value;
        # it must equal the core's MPIDR affinity (A55: Aff1 = core). EL2 sets VMPIDR to match.
        dt.set(cpu, "reg", struct.pack("<I", i << 8))
        dt.set(cpu, "clock-frequency", struct.pack("<Q", CPU_MAX_HZ))
        dt.set(cpu, "state", b"running\x00" if i == 0 else b"waiting\x00")

    arm_io = "/device-tree/arm-io"
    if dt.get(f"{arm_io}/gic", "compatible") != b"gic,vmapple1\x00ARM,gicv3\x00":
        raise ValueError("unexpected stock vma2 GIC compatible; expected the GICv3 node")
    dt.set(arm_io, "ranges", struct.pack("<QQQ", 0, ARM_IO_BASE, ARM_IO_SIZE))
    dt.set(f"{arm_io}/gic", "reg", struct.pack(
        "<6Q",
        _arm_io_offset(GICD_PA, GICD_SIZE), GICD_SIZE,
        _arm_io_offset(GICR_PA, GICR_SIZE), GICR_SIZE,
        _arm_io_offset(MSI_STANDIN_PA, 0x10000), 0x10000))
    dt.set(f"{arm_io}/pl031-rtc", "reg", struct.pack("<QQ", _arm_io_offset(RTC_STANDIN_PA, 0x1000), 0x1000))
    for name in DROPPED_ARM_IO:
        _drop(dt, arm_io, name)
    _drop(dt, "/device-tree", "port-virtual-1")
    # XNU ships no 16550/DW-APB console driver (pe_serial.c: PL011, Samsung, dockchannel).
    # Without /defaults/serial-device serial_init() leaves the kernel console off instead of
    # driving UART2 with PL011 register offsets. Stage 1 and EL2 still log on UART2.
    dt.nodes.get("/device-tree/defaults", {}).pop("serial-device", None)


def stage1_mlog_init_asm() -> str:
    """Mark the RAM log as written by stage 1 (x2, x3 clobbered). boot.scr cleared the counters."""
    return f"""    ldr     x2, ={MLOG_PA:#x}
    ldr     x3, ={MLOG_MAGIC:#x}
    str     x3, [x2]
"""


def stage1_puts_asm() -> str:
    """`puts` for stage 1 (x20 = UART base, x0 = NUL-terminated string; clobbers w1, w2, w3, w16).

    Every byte also goes to CPU 0's RAM log ring (MMU off: stores reach DRAM). A stuck UART
    drops that character only, so the RAM copy stays complete and relocation never blocks."""
    return f"""puts:
    ldrb    w1, [x0], #1
    cbz     w1, 2f
    cmp     w1, #13
    b.eq    4f                          /* the log keeps LF line ends only */
    ldr     x2, ={MLOG_PA + MLOG_CPU_OFF:#x}
    ldr     w3, [x2]                    /* CPU 0 bytes written */
    add     w16, w3, #1
    str     w16, [x2]
    and     w3, w3, #{MLOG_RING_SIZE - 1:#x}
    ldr     x2, ={MLOG_PA + MLOG_RING_OFF:#x}
    strb    w1, [x2, x3]
4:  mov     w3, #10000
1:  ldr     w2, [x20, #0x14]            /* LSR */
    tbnz    w2, #5, 3f                  /* THRE */
    subs    w3, w3, #1
    b.ne    1b
    b       puts                        /* stuck UART: skip this character */
3:
    str     w1, [x20, #0x00]            /* THR */
    b       puts
2:  ret
"""


def boot_video(base: int, verbose: bool = False) -> tuple[int, ...]:
    # XNU pexpert/arm/pe_init.c PE_create_console: v_display 1 selects the graphics console, which
    # draws no text; malum-kext/rock3a/bootlogo_rk3568.cpp then draws the boot logo. 0 is the text console.
    if base != FB_PA or FB_STRIDE * FB_HEIGHT > FB_RESERVE or (FB_PA | FB_RESERVE) & 63:
        raise ValueError("ROCK 3A framebuffer and RAM reservation disagree")
    return base, 0 if verbose else 1, FB_STRIDE, FB_WIDTH, FB_HEIGHT, 32


def console_args(verbose: bool) -> list[str]:
    # -noprogress keeps XNU from initializing vc_progress (PE_init_iokit), whose spinner would
    # otherwise start at kPEAcquireScreen and draw into the same console RAM as the boot logo.
    # -v is only useful with the text console.
    return ["-v"] if verbose else ["-noprogress"]


def stage1_clear_scratch_asm() -> str:
    # No prior display owner initializes scanout. Clear both disjoint reservations, not the
    # intervening RAM (which contains the EL2 stack and kernel). Never write after XNU takes over.
    def clear(name: str, base: int, length: int) -> str:
        return f"""    ldr     x0, ={base:#x}
    ldr     x1, ={base + length:#x}
clr_{name}:
    stp     xzr, xzr, [x0, #0]
    stp     xzr, xzr, [x0, #16]
    stp     xzr, xzr, [x0, #32]
    stp     xzr, xzr, [x0, #48]
    dc      cvac, x0
    add     x0, x0, #64
    cmp     x0, x1
    b.lo    clr_{name}
"""

    return clear("scratch", SCRATCH_PA, SCRATCH_SIZE) + clear("scanout", FB_PA, FB_RESERVE) + "    dsb sy\n"
