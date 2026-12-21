# Radxa ROCK 3A (RK3568) port

> [!WARNING]
> **Source port, not a hardware-verified release.** Driver tests use fake registers and synthetic
> kernel symbols. They prove neither electrical setup nor a successful boot. Keep a known-good
> boot medium and use a spare SSD with no important data: the storage driver can write.
> The [upstream security limitations](../README.md#security) also apply.

## What the ROCK 3A build contains

| Component | Implemented path and limits |
|---|---|
| U-Boot / EL2 | A55 affinity, UART2, 24 MHz check, firmware FDT and Group 1 GICv3 timer path. No XNU serial tty. |
| NVMe | Polled PCIe3x2 on a link already trained by U-Boot. Checks power, clocks, reset, endpoint class and BAR0. Not a cold PCIe PHY initializer. |
| Ethernet | [GMAC1](../malum-kext/rock3a/eth_dwmac_rk3568.cpp) in RGMII-ID mode with RTL8211F/VD at address 0. Polled BSD en0; DHCP and ping confirmed in run 12. SSH not tested. |
| USB | [DWC3 host](../malum-kext/rock3a/xhci_host_rk3568.cpp) and shared xHCI HID and bulk-only mass storage after root selection. No EHCI/OHCI or UASP. |
| HDMI | [VOP2 Smart0 → VP0 → DW-HDMI](../malum-kext/rock3a/display_rk3568.cpp), fixed 1080p60 boot framebuffer. No hotplug, audio, EDID mode selection or WindowServer display service. |
| Clock | [HYM8563](../malum-kext/rock3a/rtc_hym8563.cpp) at I2C5 address 0x51 via IORTC. No wake alarms. Invalid battery-backed dates use the existing time floor; this is not accurate wall time. |
| Thermal | [Read-only TSADC](../malum-kext/rock3a/tsadc_rk3568.cpp), only when firmware already configured it. No thermal throttling, fan control or changes to hardware shutdown settings. |
| Halt/restart | The shared halt action requests GMAC and xHCI DMA stop and NVMe normal shutdown. Check logs for timeouts. |

No Mali-G52 / Metal driver, Wi-Fi, Bluetooth, onboard audio or LED driver is included in this target.
USB Bluetooth dongles (e.g. CSR `0a12:0001`) stay unused: the shared xHCI driver sets their
configuration but binds no interface. `bluetoothd` (26B131) finds dongles only as `IOUSBHostDevice`
nubs of Apple's USB stack (`bm3_usb`: class 0xE0/0xEF/0xFF, vendor 0x0a12 or 0x0a5c), which this
target does not run, so it stays on the virtual `HIDShim` controller (`kern.hv_vmm_present=1`,
transport PCIe). Its `Server.Coex` "ReTry Timer to ensure WiFi is up" lines every ~11 s come from the
missing Wi-Fi, not from a dongle (same rate over every boot since 08:20, board log 2026-12-20).
A visible boot console is not a macOS desktop.

## Local driver checks (Linux, no Git or Apple downloads needed)

From the project directory, with Python 3, Clang/Clang++, LLD, llvm-objcopy and llvm-nm:

```bash
bash scripts/check-rock3a.sh
```

This runs board and shared-driver tests, then cross-compiles and links the ROCK 3A and Pi 5 suites
with synthetic KPIs and `-Werror` in temporary directories. It never writes a deployable image.

## Hardware

- ROCK 3A with **4 GB or 8 GB** RAM. XNU gets one contiguous range, `[0x42F04000, 0xEF800000)`
  (about 2.7 GiB), because RK3568 maps MMIO at `0xF0000000..0xFFFFFFFF`. RAM above 4 GiB is unused.
  The top 8 MiB below the hole are reserved for scanout. **Do not try on a 2 GB board**: this fixed
  layout would address absent memory. Verify actual RAM and reserved regions in U-Boot before testing.
- An NVMe SSD in the M.2 M-key slot (PCIe 3.0 x2).
- U-Boot (mainline, `rock-3a-rk3568_defconfig`, with TF-A BL31) on microSD, eMMC or SPI flash, with
  PCIe, NVMe, `part uuid` and `fdt` commands. It must boot at EL2.
- A 3.3 V USB serial adapter on the debug header at **1500000 8N1** (UART2, the U-Boot console).

## Firmware prerequisites

- Use a single NVMe namespace, BOOT on `nvme 0:1` and APFS on `nvme 0:2`. The U-Boot control FDT
  must identify both `radxa,rock3a` and `rockchip,rk3568`. The kext refuses fixed board MMIO if
  either string is missing. This check is later than the stage-1 copies, not a RAM-size guard.
- Connect a 1080p60 monitor **before** power-on. Firmware must leave the display unused, both VOP
  IOMMUs in direct mode, and the HDMI supplies and parent clocks available. A live or incompatible
  pipeline is rejected. The console producer needs a DMA-visible mapping of the reserved memory.
- GMAC1 needs a powered PHY, external 125 MHz and correct I/O voltage. Supply a valid MAC via the
  firmware FDT (`/aliases/ethernet0` or `/ethernet@fe010000`). With no MAC the driver uses a unique
  board serial to derive a local address; with neither it skips registration. There is no automatic
  recovery from a fatal DMA fault.
- Use the dedicated USB 3 host connector for a keyboard, mouse or hub. Start with USB 2 devices.
  SuperSpeed requires an already configured and locked combphy. Do not leave a U-Boot USB stack
  doing DMA at handoff. The OTG port is disabled by default; **never force host mode with a second
  host connected** because this drives VBUS. The black EHCI/OHCI ports are outside this driver.
- With `--extra-args`, keep `malum_rock3a=1` in the string. For isolation, the switches
  `rock3a_hdmi=0`, `malum_eth=0`, `malum_eth_phyreset=0` and `rock3a_usb=0` are documented in the
  [driver table](../malum-kext/README.md). These are XNU arguments, not U-Boot `bootargs`.

## Build

Two halves: the boot side builds on Linux or macOS from your own IPSW, the APFS disk side needs
macOS. Nothing from Apple is committed to the project. The one-command flow, the configuration
file (account, SSH, logging, verbose, graphics) and the write instructions are in
[ROCK3A-INSTALL.md](../ROCK3A-INSTALL.md); the steps below are the same tools spelled out.

Build host: an Apple-silicon Mac is preferred and can do the whole flow (kernel, BOOT and the
APFS image). Linux is supported for the kernel/BOOT half only. Open TODO for Linux builds:
`liblzfse` is required to unwrap a fresh IPSW (install `liblzfse1` or set `MALUM_LZFSE_SO`; macOS
uses `libcompression` instead), and `images/boot` is not cleaned on a profile switch.

### 1. Linux: kernel image and boot files

Built and verified in this session against the real IPSW and the hardware findings from
`build/debian-rock3a/Befund-400e661b.md`. Inputs: python3, `aarch64-linux-gnu-*` or clang/lld,
llvm-objcopy/-nm, liblzfse for Apple's IM4P files (`MALUM_LZFSE_SO` if not found), U-Boot
`mkimage`/`dumpimage` optional for comparison.

```bash
python3 -I malum-xlate/malum_xlate.py                       # MALUM_WORK_DIR=<work>
python3 -I malum-xlate/inject_el1_shim.py --board rock3a
python3 malum-kext/build_malum_kext.py --board rock3a --ipsw <UniversalMac_27.2.1_26B131_Restore.ipsw>   # or MALUM_IPSW; boot logo source
python3 -I malum-xlate/malum_pack.py --board rock3a --trustcaches "$(ls build/macos27-rootfs/*.trustcache | paste -sd, -)" --out <out>/malum_rock3a.img
```

The result used here is `build/rock3a-boot-v2/` and holds flat files only, because
`build_nvme_image.py` copies regular files and creates no directories:

| File | Contents |
|---|---|
| `malum_rock3a.img` | 82,219,072 bytes (0x4E69040). Stage 1, EL2 stub, merged TrustCache (19,589 entries from six IPSW files), Apple DeviceTree (text console, framebuffer at `0xEF800000`), boot_args, translated kernelcache with the ROCK 3A driver suite (hook `0xFFFFFE0008D9DE50`) |
| `boot.scr` / `boot.cmd` | `config/rock3a-malum.cmd` rendered with the real file sizes; byte-identical to `mkimage -A arm64 -O linux -T script -C none -n boot.scr` |
| `rk3568-rock-3a.dtb` | Armbian 26.11.3 ROCK 3A DTB, 125,536 bytes, the tree the running Debian 6.18.65 kernel used |
| `R3ID.TXT`, `INFO.TXT`, `SHA256SUMS` | 32-byte token (hex `20`) for optional U-Boot checkpoints, notes, digests |

`boot.scr` loads the image at `0x10080000` and the firmware DTB at `0x0A000000` (stage 1 only
records an FDT that ends below `0x40000000`), sets `root=PARTUUID=` from partition 2 and calls
`booti` with an explicit FDT. The image header keeps U-Boot's `booti` from relocating it.

`build/rock3a-boot-v2/` predates the boot logo and still requests the text console. Current packs
request a graphics console without `-v`; see [Boot screen](#boot-screen-logo-and-progress-bar).

### 2. macOS: the APFS disk

A bootable NVMe disk needs the APFS side: the sealed System volume, a Data volume grouped with it,
Preboot, VM, the iSC container with its xART role, and `apfs_grow`. That has no usable Linux
implementation (see [INSTALL.md](INSTALL.md#why-linux-needs-a-base-image)), so this step runs on an
Apple silicon Mac with the Xcode command line tools.

`build/ROCK3A-Mac-Image/` (also `build/ROCK3A-Mac-Image.tar.gz`) contains the Mac scripts, the
cmdline template and the complete `BOOT/` directory. Copy it to the project folder on the Mac and run:

```bash
shasum -a 256 -c BOOT/SHA256SUMS
```

```bash
./run.sh /Pfad/zur/UniversalMac_27.2.1_26B131_Restore.ipsw
```

The script decrypts OS, SystemOS and AppOS through `/usr/bin/aea` (`extract_os_images.py`, pinned
digests) into `build/macos27-rootfs`, then runs `build_nvme_image.py --board rock3a` with
`--boot-dir BOOT`. `SIZE` (default `48g`), `OUT`, `HOSTNAME_`, `ACCOUNT`, `SSH_KEY` and
`ROOT_SSH_KEY` are optional. The Mac needs about 60 GB free and `sudo` for the disk image only.
The result is a raw GPT image: EFI/BOOT, APFS on partition 2, iSC on partition 3. `cmdline.txt`
written by the builder is not used by the ROCK script; the partition UUID comes from `part uuid`.

### Previous package (Fix 1) (existing external-DTB installation only)

`build/ROCK3A-Fix` is a local, build-specific update, not a disk image. It uses the same
`dtb/rockchip/rk3568-rock-3a.dtb` as the existing Armbian-DTB profile. Copy the complete package to
the Mac, not to BOOT. Run `python3 -I run.py fix` from the copied folder with the external 512 GB
Malum SSD connected. Only mounting may request sudo. The helper checks the expected layout,
original kernel, DTB and active script. It stages `R3FIX1.IMG` beside the old image, checks SHA-256,
saves the old script on the Mac and switches `boot.scr` last. The original kernel stays intact.
To return to the original **external DTB** startup, run `python3 -I run.py original` from this
same folder. This switches the script back; it does not delete the second image. Wait for successful
ejection before unplugging. This helper does not resize or flash the disk or change SPI firmware.
Old trace/LED tools do not recognize this new profile. Do not mix them with it.

Fix 1 clears the reserved framebuffer before XNU and requests a text console, not a desktop. The
HDMI path bounds the HPD wait at one second, waits for VP0 to latch before evaluating frame status
and clears inherited scrambling on supported TX revisions. Link negotiation must resolve before
GMAC traffic starts. The sole NVMe is published before root selection, even if a preliminary GPT
probe would fail; XNU still handles partition matching. Neither the tested register logic nor a
monitor reporting 1080p60 establishes that the machine reached userspace.

### No boot activity: check the disk before changing firmware

The full disk image and the small `malum_rock3a.img` **are not interchangeable**. The second
is a file inside partition 1. This disk profile does not install a loader in SPI, eMMC or SD.
It expects the existing loader to enumerate NVMe and support the U-Boot legacy script method.
A FAT volume label alone does not provide `extlinux.conf` or an EFI executable.

1. On a Mac with the SSD in an enclosure, `diskutil list external physical` should show a GPT,
   EFI first, Apple_APFS second and iSC third. Verify the SSD's identity and size. Do not initialize
   or reformat it if prompted. If GPT or APFS is missing, replacing a script alone will not fix it.
2. If the SSD has that layout and `malum_rock3a.img` is in the root of its FAT partition, back up
   the old `boot.scr` off the SSD and replace only that script with the corrected one. Also refresh
   `SHA256SUMS` if the kernel matches. The old 1166-byte script lacked the big-endian size table
   required by U-Boot `source`. It passed the previous CRC-only check. No APFS changes are required.
3. Capture UART2 from power-on (3.3 V TTL, 1500000 8N1, common ground, no VCC). If possible,
   interrupt autoboot and inspect `version`, `printenv bootcmd boot_targets boot_scripts boot_prefixes`,
   `nvme scan`, `part list nvme 0` and `ls nvme 0:1 /`. Check for a higher-priority `boot.scr.uimg`,
   or a loader that only searches for extlinux or EFI. Do not save environment changes or reflash SPI
   based on LED state. If there is no U-Boot banner, check the serial wiring and test a known-good
   boot medium before debugging the kernel.
4. The first message from the corrected script is `ROCK3A: boot.scr started`. If that appears, the
   firmware found and interpreted the script. `ROCK3A: starting booti` is the handoff attempt, not
   proof that the next stage ran. HDMI is initialized much later in the driver suite.

`malum-install` and `install_compose.py` are Pi 5 specific (armstub, `config.txt`, `kernel_2712.img`);
they are not used for this board. `extract_ipsw.py --decrypt` also works on Linux but needs the
`cryptography` package; `extract_os_images.py` is the macOS path (`/usr/bin/aea`, no pip packages).

## Boot screen: logo and progress bar

HDMI shows no boot text. It shows the Apple logo on black with a progress bar below it until
WindowServer takes the display.

- **Console mode.** `malum_pack.py --board rock3a` sets `v_display=1` (graphics console) and passes
  `-noprogress` instead of `-v -noprogressonce`. In graphics mode XNU calls `gc_enable(FALSE)` and
  draws no text. `-noprogress` stops `PE_init_iokit` from setting up `vc_progress`.
  Without it, `initialize_screen(kPEAcquireScreen)` would start XNU's spinner with no delay in the
  same console RAM. The 26B131 kernel contains the `-noprogress` string. The RAM boot log and klog
  read the msgbuf directly and do not depend on `-v`.
- **Text console for debugging.** `malum_pack.py --board rock3a --rock3a-verbose` restores
  `v_display=0` and `-v`. The kext then sees a text console and draws no logo. The flag is rejected
  without `--board rock3a`. The Pi boot arguments are unchanged.
- **Logo source.** `malum-kext/gen_bootlogo.py` reads
  `Firmware/all_flash/applelogo@2x~mac-USBc.im4p` from your own IPSW. The file is pinned by SHA-256
  `ea667655…73e1f6`. The script decodes the iBootIm `lzss`/`grey` payload (152×186, white mark,
  alpha as coverage). It writes `<kext work>/bootlogo_mask.h` into the build directory only.
  Nothing from Apple goes into the repository. `build_malum_kext.py --board rock3a` refuses to run
  without `--ipsw` or `MALUM_IPSW`. `--synthetic-kpi` builds use a placeholder disc.
- **Drawing.** `malum-kext/rock3a/bootlogo_rk3568.cpp` runs right after `register_display` in the ROCK 3A
  boot hook. Before drawing, it checks two things: the console matches the 1080p XRGB scanout at
  `0xEF800000`, and `v_display` is 1. It maps that RAM with `ml_io_map`, which gives Device memory;
  XNU's own console mapping is also non-cacheable. It draws the logo at (884,447) and a 320×6 bar
  at (800,729), then issues one `dsb sy`. Each later milestone repaints only the newly filled
  columns. Only the serialized IOFindBSDRoot hook draws, and only before launchd.
  The kernel log shows `[ROCK3A-LOGO]` lines with the drawing time, and the hook report shows
  `logo+`/`logo-`.

| Stage | Point in `malum_rock3a_entry.cpp` | Fill |
|---|---|---|
| `kDisplay` | `register_display` succeeded | 15 % (48 px) |
| `kDrivers` | before `IOFindBSDRoot` | 40 % (128 px) |
| `kRoot` | root UUID published | 55 % (176 px) |
| `kUsb` | after the USB driver | 65 % (208 px) |

The fill levels are fixed positions, not time estimates, and the bar never moves back. No milestone
reports progress after the hook, so the bar stays at 65 % until WindowServer takes the display.
With `rock3a_present_test=1`, the RGB test ramp shows for about 2 s before `restore_console` brings
the console, and with it the logo, back. The present path never writes console RAM.

Host checks: `tests/test_rock3a_bootlogo.py` (decoder, pinned digest, malformed payloads; set
`MALUM_IPSW` to also check the real logo). `tests/test_rock3a_display.py::test_boot_logo` runs
`tests/rock3a_bootlogo_driver.cpp`. It checks layout limits, pixel-exact logo and bar in a host copy
of the console RAM after every stage, no drawing for a text or foreign console or a failed mapping,
and that a second `show()` maps nothing.

Build of 2026-12-20, **not yet on the board**, in `build/rock3a-boot-logo/`. It was built from
copies of the current translated kernels in `build/work-rock3a-logo/`:

- `malum_mlog.img`: 82,220,416 bytes, SHA-256 `bd81aba3…910027f7f`. It uses the trust caches and
  Metal CDHashes of the installed BOOT (`--extra-cdhashes bbfb5f59…,af6b44e5…`). Boot arguments:
  `debug=0x14a -noprogress keepsyms=1 -vm_compressor_wk_sw malum_rock3a=1 rock3a_bootfb=1
  rock3a_present=1 rock3a_present_test=1 rock3a_metal=1 rock3a_mfb=1`.
- `BOOT-disk0s1.new.img`: SHA-256 `ccf1a3dc…5b225189`. It is the installed BOOT partition
  (`2473603e…`) with only `malum_mlog.img` and `SHA256SUMS` replaced. The image size is unchanged,
  so the `boot.scr` size check still holds. `fsck.fat -n` reports it clean.
- `preview-kUsb.png`: the real mask and bar at 65 %, rendered on the host.

A new Metal bundle needs a repack with its CDHashes. Run from the repository root with the clang
wrappers on `PATH`:

```bash
MALUM_WORK_DIR=build/work-rock3a-logo/pack python3 malum-xlate/malum_pack.py --board rock3a --trustcaches "$(ls build/macos27-rootfs/*.trustcache | paste -sd, -)" --extra-cdhashes <cdhashes> --extra-args "malum_rock3a=1 rock3a_bootfb=1 rock3a_present=1 rock3a_present_test=1 rock3a_metal=1 rock3a_mfb=1" --out build/rock3a-boot-logo/malum_mlog.img
```

Not verified on hardware: whether HDMI shows the logo, XNU's graphics console behaviour on this
board, and how long the Device-memory writes take.

## Boot contract

1. U-Boot must discover the SSD before it can read `boot.scr` from it. The base script loads
   `malum_rock3a.img` at `0x10080000` and copies its control DT to `0x0a000000`. The alternative
   Armbian profile loads the external DTB there instead (Fix 1 uses `R3FIX1.IMG` at the same image
   address). Both use `fdt_high=0xffffffffffffffff` and `booti` with x0 = FDT, entering at EL2.
2. Stage 1 logs on UART2, zeroes the RTC/MSI scratch and reserved scanout regions, copies the
   EL2 stub, TrustCache, DeviceTree, boot_args and kernelcache to the Pi 5 layout, records the FDT in
   `/chosen/firmware-fdt` (only if it ends below `0x40000000`) and jumps to EL2 at `0x40080000`.
3. EL2 checks `CNTFRQ_EL0 == 24 MHz`, sets `VMPIDR_EL2 = 0x80000000 | core << 8` (the Apple DeviceTree
   `cpuN/reg` is patched to `core << 8`, so AppleARMGICv3 targets SGIs and finds redistributors by the real
   A55 affinity) and enters XNU at EL1. Secondary cores start through PSCI `CPU_ON` to BL31.
4. The EL1 shim's `pe_fiq_init` hook enables PPI 27 in this core's redistributor and programs only the Group 1
   CPU interface. `sleh_irq` takes PPI 27 (it is Group 1 Non-secure here, not the Group 0 FIQ the vma2 kernel
   expects). `inject_el1_shim.py --board rock3a` NOPs AppleARMGICv3's `ICC_BPR0_EL1` and `ICC_IGRPEN0_EL1`
   writes after checking their original encodings.
5. The kext (`malum_rock3a=1`) reads `root=PARTUUID=` from the FDT `/chosen/bootargs`, checks the PCIe3x2
   LTSSM link-up bits, programs the root port's bus numbers and MEM window and two outbound iATU regions
   (CFG0 at `0xF0000000`, MEM at `0xF0200000`), assigns the SSD's BAR0 and publishes it as the startup disk.

## RAM boot log (no UART)

With the 32-byte `R3ID.TXT` token, `config/rock3a-malum.cmd` keeps a boot log in RAM and gets it
back after a reset, without a serial cable (`malum-xlate/rock3a_mlog.h`):

- Before `booti` U-Boot clears `0x30000000..0x30041000`, writes a stamp at `+0x10` and arms the
  `snps,dw-wdt` at `0xFE600000` (TOP 15, interrupt first, reset on the second expiry: about
  3 minutes at 24 MHz). `U0WDT24.TXT`, `U0WDTFST.TXT` or `U0WDTOFF.TXT` record whether the counter
  moved one second later. The diagnostic kext feeds it every 30 s for five minutes by default;
  the reset follows about 179 s after the **last** feed, not after power-on.
- Stage 1 `puts`, every EL2 message (with counter timestamps, one ring per CPU) and kext `klog()`
  (HVC `0x77770009`, 24 bytes per call) land in that area. Per CPU, EL2 also keeps the time, ESR,
  ELR and FAR of the last trap.
- Every run file lives in `/R3LOG`, which the Mac tool recreates empty before each run.
- A logged run is two starts, told apart by marker files on BOOT (the Mac tool clears them).
  A start after `U4BOOTI` writes `U6REBOOT` (`U7RAMOK` if the stamp survived), saves `PANIC.BIN`,
  `MSGBUF.BIN`, the two pages around XNU's static `struct msgbuf` (`MSGHDR.BIN`) and `MLOG.BIN`,
  leaves an `E0`…`E3` marker for each failed write, clears the stamp, waits 20 s and powers off.
- The wait is needed because U-Boot's NVMe driver never sends a Flush (`drivers/nvme/nvme.c` only
  reads `vwc`): runs 2–4 each lost exactly the last file written before `poweroff`. The earlier
  "full root directory" explanation was wrong; `fat_write.c` extends the root directory.
- Hardware results (2026-12-20): a U-Boot-only control test showed that the dw-wdt resets the
  board. Its stamp, written with `mw.l` under U-Boot's data cache and never cleaned, did not
  survive, which says nothing about DRAM; the stamp written before `booti` (which cleans the cache)
  did. In the Malum run, XNU started at 8.05 s, took its first virtual-timer IRQ on CPU 0 at
  10.38 s and started CPUs 1–3 at 10.47 s. Each secondary made one HVC (`0xc1000000`, PA
  `0x45ed4350`, before its MMU is on) and then nothing more reached EL2; their GIC breadcrumb
  `0x6510` never came, and neither did the kext entry. `struct msgbuf` was intact with
  `0x616c` bytes written, but `MSGBUF.BIN` was not written for an unknown reason.
- Run 3 (2026-12-20): XNU's own buffer ends with `cpu_start() cpu: 0`, a gap of two 64-byte
  cache lines (likely `cpu_start() cpu: 1`), then `DebuggerXCallEnter: cpu_signal failed. cpu=2`
  at 10.128 s (XNU clock), right after CPU 1 came online. Something entered the debugger or
  panicked; the panic text itself was still in the cache when the watchdog reset the board.
- With `debug=0x14e`, DB_NMI makes arm64 XNU spin for a debugger after a panic. ROCK 3A builds
  use `debug=0x14a`, so a panic restarts through the patched `halt_all_cpus` (PSCI via EL2).
  Before a logged reset EL2 cleans `0x43004000` up to the boot_args page to PoC.
- Run 4 (2026-12-20): the msgbuf is complete. `cpu_start()` runs for CPUs 0, 1 and 2, then
  `DebuggerXCallEnter: cpu_signal failed` (ret 5), `ApplePSCI` reports the unhandled
  `PE_halt_restart` type 7 (`kPEPanicBegin`) and then `system reset`: a panic, which now restarts.
  Its text was not recorded, because arm64 XNU has no static panic buffer.
- Panic region: `board_rock3a.patch_devicetree` sets the stock empty `/pram` `reg` to
  `0x48300000`/`0x20000` and `/chosen` `embedded-panic-log-size`. U-Boot saves it as `PANIC.BIN`
  and the reader decodes `struct embedded_panic_header` ("FUNK") into `PANIC.TXT`.
- Run 5 (2026-12-20) had the region at `0x30100000` and stopped at XNU 7.94 s, before the
  `pe_fiq_init` crumb. `pe_arm_init_debug` maps `/pram` with `io_map(VM_WIMG_WCOMB)`;
  `pmap_map_bd_with_options` (26B131) gives that AttrIndx 1 (MAIR `0x44`, Normal non-cacheable)
  only inside `/chosen dram-base..dram-size` and AttrIndx 7 (`0x0c`, Device-GRE) outside it. `bzero`
  stores the first 64 bytes and then faults on `dc zva`; `PANIC.BIN` showed exactly that line
  zeroed. The region now lies inside XNU's DRAM, between the boot_args page and `topOfKernelData`,
  which XNU never allocates. The top of DRAM is not usable: U-Boot relocates there on the save start.
  The same run delivered all four files, which confirms the 20 s wait.
- Run 6 (2026-12-20): the panic region worked. Text (cut short by the reset):
  `panic(cpu 0 caller 0xfffffe000a8494e8): Kernel instruction fetch abort at pc 0xfffffe000705c0ec,
  lr 0xfffffe000705c0ec`. The pc is the format string `cpu_start() cpu: %d\n`. EL2 showed CPU 1
  online 1 ms before the panic and CPU 2 calling `SYSTEM_RESET` right after coming online.
  Cause: `LowResetVectorBase` matches `MPIDR & 0xff` against `cpu_phys_id`, but on the ROCK 3A EL2
  sets `VMPIDR = cpu << 8` and the DT `reg` is `cpu << 8` (Aff1, needed for GICv3 SGIs). Every
  secondary therefore took CPU 0's `cpu_data` and stacks. `inject_el1_shim.py --board rock3a` now
  changes that one instruction to `and x0, x15, #0xff00` (`RESET_VECTOR_CPU_MASK`). On a panic,
  ApplePSCI resets the board on `kPEPanicBegin` before XNU writes the log lengths, so the reader
  shows the raw text after `panic_log_offset`.
- Run 7 (2026-12-20, `LOGS-20261220-104328`): no panic; the watchdog reset came at about 184 s.
  All four CPUs were up, APFS mounted VM, xART, iSCPreboot, Hardware and Data, and launchd logged
  "Early boot complete" at 58.8 s. Drivers: `rtc+ nvme+ hdmi- eth+ temp- shutdown+`, then `usb+`
  (hub, HID keyboard). GMAC1 linked at 1000 Mbps full duplex; the log shows IPv6 link-local DAD but
  no IPv4 lease. `IOFindBSDRoot` took 30 s (11.6 to 41.6 s; not investigated). `loginwindow`
  restarted about every 10.7 s, each time followed by ReportCrashService (cause not identified).
  The display path reported `no HDMI HPD`.
- Run 8 package: before the HDMI probe, `pmic_rk809.cpp` reads RK809 LDO1 (`vdda0v9_image`,
  0.9 V) and LDO9 (`vcca1v8_image`, 1.8 V) over I2C0. These are the DW-HDMI `avdd-0v9`/`avdd-1v8`
  supplies, neither boot-on nor always-on. A rail that is off is switched on only when its ON
  selector already holds the DT voltage; no voltage is written and nothing is switched off. Whether
  these rails gate HPD detection is a hypothesis; the run logs the register values and, on a
  missing HPD, the raw `PHY_CONF0`/`PHY_STAT0`. Boot-arg `rock3a_hdmi_rails=0` skips the PMIC.
- Run 8 (2026-12-20, `LOGS-20261220-110406`): both rails were off and were switched on (selectors
  0x0c = 0.9 V and 0x30 = 1.8 V already set; POWER_EN 0xb2 and 0xb4 read 0x0f afterwards). The
  display then logged `VP0 frame and HDMI lock: 1080p60`, and the verbose boot was visible on the
  monitor. This confirms the missing rails as the cause of `no HDMI HPD`. clk_i2c0 was PPLL
  200 MHz / 2. Again no panic; watchdog end at about 184 s. All four files were saved, but
  afterwards the board drew about 5 W with the blue LED off instead of powering off. Whether U-Boot's
  `poweroff` returned is unknown. Since run 9 the script writes `E4POWOFF.TXT` when it returns.
- Run 9 (2026-12-20, `LOGS-20261220-111408`): same picture, no panic, watchdog end at 184 s, no
  `E4POWOFF.TXT`, so `poweroff` did not return. The user saw the draw fall from 8 W to 5 W with the
  blue LED off and reads that as off (earlier runs, without the HDMI rails and monitor, showed about
  1 W; the 5 W is not explained). Userspace: five `mobileactivationd` corpses (crash reports),
  `loginwindow` relaunched about every 10 s, no WindowServer process in the log. Network: configd
  attaches bpf to en0 (DHCP attempts), but the user's router saw no lease and known IPs do not
  answer; TX/RX are not yet verified.
- Run 10 package: `wdt_rk3568.cpp` restarts the U-Boot-armed dw-wdt every 30 s for
  `rock3a_wdt_keep_min` minutes (default 20, 0 disables, at most 1440). It never arms a watchdog that
  U-Boot left off. When the keep-alive ends, the reset and log save follow within 3 minutes. The
  GMAC1 worker logs `[ROCK3A-ETH] STAT` lines (every 10 s for 3 minutes, then every minute):
  driver TX/RX counts, MMC frame/error counters (0x700 block) and MAC/DMA state, so TX and RX can
  be told apart at the MAC/RGMII boundary.
- Run 10 (2026-12-20, `LOGS-20261220-114304`): only U0–U4 markers. The power was cut during
  the 20-minute keep-alive, so no RAM log. The user saw the console flooded with
  `xHCI… giving up after 5 failed recoveries`. Cause: after the budget was spent,
  `hid_watchdog_locked` found the endpoint still Halted and requeued it, so the line repeated
  every 250 ms. `HidDeviceCtx::abandoned` now ends recovery for that enumeration (cleared on
  re-enumeration by `mem_zero`), and the line is logged once with the last completion code. The
  user also saw five-digit "drops" in the STAT lines and still no DHCP lease. The STAT line now
  splits TX drops into ring full, interface or link down, and bad length, and adds TX head/tail,
  TDES3 of the oldest descriptor and MTL TX/RX debug. The keep-alive default is 5 minutes, so the log
  save comes before anyone needs to cut power.
- Run 11 (2026-12-20, `LOGS-20261220-120047`): all four RAM dumps, no recorded panic, last
  traps at 459.61 s, consistent with the watchdog. No repeated `giving up`; one HID transfer
  `cc=36` on xHCI1 slot 3 (`32d7:0001`), endpoint 5. The highest captured GMAC snapshot has
  `tx_ok=reclaimed=tx_g=43`, `rx_gb=rx_drop=7410`, `rx=rx_err=rx_crc=rx_ovf=0`.
  The driver tested `mbuf_setnextpkt` as an errno, but [XNU declares it void](https://github.com/apple-oss-distributions/xnu/blob/main/bsd/sys/kpi_mbuf.h).
  On 26B131 the setter at `0xfffffe000a505600` is `str x1, [x0, #8]; ret`. The old caller
  tested `w0` (low pointer bits), dropping packets before BPF and ifnet.
- Run 12: use the void ABI and append the mbuf only after successful preparation. `STAT rx`
  counts packets in batches accepted by `ifnet_input_extended`, not DHCP success. Keep each
  line below the 256-byte RAM-log limit. `LOGS-20261220-122019`: at 420.885 s `rx=rx_gb=8528`,
  `rx_drop=rx_err=rx_crc=rx_ovf=0`, `tx_ok=tx_g=1848`. Router lease and ping confirmed by the
  operator. Two xHCI1 slot 3 endpoint 5 `cc=36` events, no `giving up` flood. No panic recorded;
  last traps at 459.53 s consistent with the diagnostic watchdog, not a clean OS shutdown.
- Run 13 (`LOGS-20261220-125551`): `IOGraphicsFamily` loaded and `IOBootFramebuffer` passed probe
  and started at 10.665 s (1920×1080, stride 7680). No visible desktop. The retained XNU text
  has 33 `loginwindow` start messages; sandbox lookups by other clients do not establish that
  WindowServer ran. At 420.87 s `rx=8097 rx_drop=0 tx_g=745`; no recorded panic, last CPU traps
  at 459.51 s consistent with the diagnostic watchdog. The earlier `LOGS-20261220-124632`
  directory has no RAM dumps. Pack with `--extra-args 'malum_rock3a=1 rock3a_bootfb=1'`.
  Only after VP0 frame and HDMI lock, [bootfb_rk3568.cpp](../malum-kext/rock3a/bootfb_rk3568.cpp) checks for an
  existing IOBootFramebuffer and attempts to attach Apple's own driver to a fixed display provider.
  See Apple [probe and aperture](https://github.com/apple-oss-distributions/IOGraphics/blob/main/IOGraphicsFamily/IOBootFramebuffer.cpp)
  and [start](https://github.com/apple-oss-distributions/IOGraphics/blob/main/IOGraphicsFamily/IOFramebuffer.cpp).
  `IOBootFramebuffer started` means the driver returned success, not that any GUI client rendered.
  Omit `rock3a_bootfb` to retain the run-12 path. The Mac image builder's `provision_data` explicitly
  disables `com.apple.WindowServer` without a Metal bundle. Optional `install --gui-check` reads just
  this override from the validated Data volume before changing BOOT; no launchd settings are changed.
  Plain `install` skips APFS. If diskutil omits group UUIDs on the initial optional check, report
  the override as unknown and install BOOT without mounting or reading Data. Conflicting IDs,
  changed mappings and read errors still abort before installation.

  After `lesen`, use `run.py gui --log LOGS-YYYYMMDD-HHMMSS` for an independent read-only check.
  This command verifies the recorded startup partition and volume group against the SSD. If diskutil
  omits the group, match `AppleAPFSVolume` by BSD device in the Mac IORegistry and require the same
  `VolGroupUUID` for both roles and the boot log. It does not install, reset R3LOG or edit launchd.
  The operator ran this check on the run-13 SSD (2026-12-20): `com.apple.WindowServer` was
  **disabled** in Data's `disabled.plist`. The tool ejected the disk. This confirms the installer
  override, not the live process state or the cause of the repeated `loginwindow` messages.

- Run 14 (`LOGS-20261220-134842`, 2026-12-20): the operator saw the test image early in boot.
  EL2 handed off to XNU at 8.242 s, the kext entered `bsd_init` at 10.574 s, and the IOSurface test
  ran at 10.777–13.189 s (`rc=0x0 flips=10 console=1`). The diagnostic service registered at
  13.194 s, before `IOFindBSDRoot` at 13.446 s and root resolution at 43.480 s. This confirms
  visible kernel-generated output, not a WindowServer frame. Cursor motion was not separately
  confirmed by the operator. Last traps at 459.55 s; no panic recorded.
  Use `--extra-args 'malum_rock3a=1 rock3a_bootfb=1 rock3a_present=1 rock3a_present_test=1'`.
  [Presentation](../malum-kext/rock3a/present_rk3568.cpp) creates two kernel IOSurfaces for the diagnostic:
  a 1920×1080 RGB ramp and a moving 64×64 pointer. The CPU composites into two separate contiguous
  scanout buffers; Smart0 changes address only, keeping HDMI timings and the XNU console allocation.
  A fresh frame after CFG_DONE and address readback is required before reuse. An uncertain flip pins
  both buffers until reset. `rc=0x0 flips=10 console=1` plus visible motion and return to text are the
  board acceptance criteria. This is a fixed 60 Hz output mode, not a 60 fps throughput claim.

  [MalumRock3aPresent](../malum-kext/rock3a/present_client_rk3568.cpp) is an opt-in diagnostic IOService, not
  IOMobileFramebufferLegacy (nine pure virtual slots in 26B131). A single type-0 connection is allowed
  for root or UID 88 with process name WindowServer, bound to the task. Selectors: begin 4, submit 5,
  poll 6, dimensions 8, link 25, cancel 52/81, displayed ID 83, last accepted 91. Only a synchronous
  0x6e0 record with a completed, CPU-readable, nonplanar BGRA base and/or cursor is supported. First
  submit must include a base. No raw address or client memory mapping is exported. Closing restores
  the console. The kernel test does not exercise user-space lookup or the client connection.
  A real WindowServer adapter and rendering backend remain necessary; the test does not enable launchd,
  provide Mali/Metal acceleration, process mouse input or demonstrate an interactive desktop.

- User-space test for the existing run-14 kernel: on an Apple Silicon Mac with Command Line Tools,
  `python3 ROCK3A-MLog/programm.py` builds the [C sender](../malum-kext/tools/rock3a-present.c) with
  the local SDK and paints two private IOSurfaces without opening a display. No SSD is needed.
  The read-only `gui --log` command also reports the `com.openssh.sshd` override, not authentication.
  Only if a working root SSH key already exists, use `python3 ROCK3A-MLog/programm.py --board IP`
  with the verified DHCP lease and SSH host key. It checks the registry name, streams the binary
  to a private temporary directory, verifies its digest and runs it once. No new daemon or login
  changes. Normal exit removes the executable; a watchdog reset can interrupt cleanup.
  Expect APP 01–12 on dark blue, an orange dot, 37 acknowledgements (12 base+cursor,
  24 cursor-only, 1 hide), then the console. No WindowServer or Metal dependency. The host
  test models hardware and IOSurface lookup. On 2026-12-20 the operator confirmed a root SSH shell
  on 26B131, WindowServer disabled, and the live sender returned 37 acknowledgements. APP 01–12
  and the moving dot were visible without reported artifacts. The subsequent MacBook process list
  is not evidence about the board's load or services.

- While the stamp is set, EL2 turns PSCI `SYSTEM_OFF` into `SYSTEM_RESET`, so a halt or panic
  power-off keeps the log instead of cutting power. `malum-xlate/rock3a_boot_files.py` locates `msgbuf` in the kernelcache at build time
  and renders the script; `scripts/rock3a-mlog-read.py` decodes the files.
- The U-Boot stamp also tests whether DRAM survives the reset at all. The framebuffer is not saved:
  U-Boot's malloc area covers it and is cleared at init (`SYS_MALLOC_CLEAR_ON_INIT`).

Mac side: `build/ROCK3A-MLog` (`scripts/build-rock3a-mlog-package.py`), `run.py install | lesen | original`.

For an already installed run-14 kernel, `run.py live` archives pending logs, verifies the image and
PARTUUID and switches R3ID from the 32-byte diagnostic token to the original 20-byte token. It updates
SHA256SUMS but not the kernel, script or APFS. Cold start: the U-Boot test for hex size 20 is false;
no watchdog writes, capture stamp, log replay or automatic dumps. Use `run.py diagnose` on the Mac
to restore the diagnostic mode. The driver keep-alive parameter alone does not disarm the watchdog.
Hardware check (2026-12-20, 26B131): SSH remained available at 12 minutes with the same boot session
UUID, beyond the previous 459 s reset. `en0` reported zero input/output errors. Ordinary shutdown and
long-term stability remain untested.

### Live WindowServer trial (2026-12-20, board local time)

- Before the test, `launchd` reported WindowServer disabled and the job absent. The loginwindow
  instance retried every ~10 s: SkyLight could not look up `com.apple.windowserver` (1102), then
  LoginPortJuggler logged an init error and exited (last exit code 0). Not a recurring crash of that process.
- `IOBootFramebuffer`, `IOSurfaceRoot`, `IODisplayWrangler` and `MalumRock3aPresent` were active.
  No IOMobileFramebuffer, IOGPU or IOAccelerator match was found. `/Library/GPUBundles` was empty.
- A temporary `launchctl load -F` trial started PID 831. At 06:07:51 IOMobileFramebuffer logged
  `FB Count = 0`; at 06:07:55 CoreAnimation enabled a VirtualDisplay. At 06:07:56 SkyLight logged
  `Metal device initially absent.` At 06:08:26 it logged `No suitable Metal devices present after 30 seconds.`
  The process self-aborted (SIGABRT, 36.678 s total; `WindowServer-2026-12-20-060853.ips`).
  Loginwindow reported server death. The job was removed and the disabled override verified unchanged.
- A CPU-driven IOSurface client is not a Metal device. Next acceptance gates: a real Metal device
  with successful rendering and readback, and a display discoverable by IOMobileFramebuffer.
  The virtual display log does not establish physical HDMI output from WindowServer.
- Early one-minute load fell from 93.22 to 2.69 by minute 12. Separately, `audiomxd` logged 2,624
  `UpdateAudioState failed` events in a 5 s window with no GUI user. No audio or other service settings changed.

For temporary access from this project's Linux host, the Mac user can run `session.py share IP user@dev`.
The dedicated agent holds only the board key for at most 1800 s; the normal Mac agent is not forwarded.
Only use a trusted development host. Processes able to use that socket can authenticate as board root.
The receiver validates the pinned board key, runs a system identification check and removes the session
metadata at disconnect/expiry. On the host use `python3 -I scripts/rock3a-session.py exec -- uptime`.
Stopping the share prevents new logins; it does not forcibly disconnect existing connections.

### Metal investigation (26B131, 2026-12-20)

Two independent SSH probes on the running ROCK returned an empty, non-null `MTLCopyAllDevices()`
array and a nil `MTLCreateSystemDefaultDevice()`. No IORegistry service published `MetalPluginName`.
The display client remained active at 21 minutes. Reproduce in a board shell, without starting WindowServer:

```bash
/usr/bin/osascript -l JavaScript -e 'ObjC.import("Metal");var a=$.MTLCopyAllDevices();var d=$.MTLCreateSystemDefaultDevice();JSON.stringify({emptyArray:!a.isNil() && Number(a.count)===0,defaultIsNil:d.isNil()})'
```

- The installed AppleParavirtGPU personality expects `AppleARMIODevice` matching
  `paravirtualizedgraphics,gpu`, not the RK3568 Mali. The Debian capture
  `build/debian-rock3a/LOGS/400e661b/DMESG.LOG:717–729` identifies a Mali-G52 (0x7402) via Panfrost.
  The firmware DTB describes `arm,mali-bifrost` at 0xfde60000 with GPU and bus clocks, a power domain,
  a supply and job/MMU/GPU interrupts. This proves neither a macOS driver nor current power state.
- The Pi [accelerator](../malum-kext/malum_v3d_service.cpp) publishes the plug-in name and device class.
  `RavynV3DMTLDevice::initWithAcceleratorPort:options:` still opens the service and calls
  [malum_probe_gpu](../malum-metal/v3d/iokit_probe.h) under `MALUM_CPU_ONLY`. That probe requires V3D 7.1,
  QPUs and queue support. The existing display mapping and AIR-to-QPU backend are also hardware-specific.
  The Pi-only `disp0` DT entry is absent on the ROCK. Adding a name alone would supply neither a display
  service nor a renderer.
- `python3 -m unittest tests.test_rock3a_metal` compiled the actual C raster section of
  [MalumV3DMetal.m](../malum-metal/MalumV3DMetal.m) unchanged on Linux x86-64, clang 23.1.5.
  Float2 bounds, scissor, padded BGRA copy, premultiplied source-over and A8 masks passed, including a
  separate ASan/UBSan run. The test starts with decoded vertices, not Metal commands. It does not cover
  shader translation, YCbCr (GPU-only in this path), native device discovery, performance or Aqua.

### CPU raster test on the ROCK (26B131, 2026-12-20)

`python3 -I scripts/build-rock3a-raster.py --out build/rock3a-cpu/rock3a-raster` builds for ARM64
with Clang/LLD 23.1.5 on Linux (use a fresh output path). The executable uses the resident Apple
frameworks; its SHA-256 was `c5bf19956ff970f52d0b825265aedf4f6bb92f7689b8a5d7c480aac438fa5dc3`.
The signature verified on the ROCK. `--local` on the board compared 12 frames without display access.
`--board` used the same binary and the installed run-14 client, with no change to launchd or BOOT.
A Mac with the updated package can rebuild from source using `programm.py --cpu --board IP`.

The [test scene](../malum-kext/tools/rock3a-raster.h) renders a BGRA background, checker texture,
clipped half-alpha panel and A8 CPU 01–12 labels via `rv_raster_tri`. For the HDMI run, all
24,883,200 active source pixels matched the integer reference before submit. All 12 tickets, displayed
IDs and the active HDMI status were acknowledged; no physical monitor readback is implied.
The first frame is included. Per-frame means (ms): draw 33.750, verification 33.218, submit plus
acknowledgements 40.773. Timing excludes input generation, lock/unlock and the deliberate 650 ms
hold. This is a paced functional test, not a throughput or UI frame-rate measurement. Source checks
exclude the separate orange pointer, the final scanout copy and the monitor. The SSH runner removed
both temporary directories. The `--local` pass averaged 34.336 ms draw and 33.230 ms verification.

On a second `--board` run with the same binary the operator saw the test on HDMI and reported
no visible artifacts. All 12 source comparisons and submissions passed again. Per-frame means (ms):
draw 33.631, verification 33.241, submit plus acknowledgements 39.710. The visual check confirms
this scene reached the monitor; it is not a pixel-by-pixel readback of HDMI.

Next gate: profile the driver's full-frame copy, cache clean and VOP2 wait separately before tuning.
A Metal trial still needs a distinct backend, real device enumeration, successful command completion
and correct readback; test native IOMobileFramebuffer independently. This test exercises no Metal GPU.

### Process-local Metal command test (26B131, 2026-12-20)

`python3 -I scripts/build-rock3a-raster.py --metal --out <new path>` links
[Device.m](../malum-metal/rock3a/Device.m) (a `_MTLDevice` subclass, `R3Device`) with
[rock3a_commands.m](../tests/metal/rock3a_commands.m). The tested binary had SHA-256
`f75f8c0d42ea8a3c173e6aaf7d2d605094d8850b27472e3b05d459c0c4e256f9`; a rebuild was byte-identical.
The test creates the device explicitly in its own process. It is not registered with IOKit or
`MTLCopyAllDevices`, publishes no accelerator and compiles no shaders. Before and during the
run, `MTLCopyAllDevices()` returned 0 devices and `MTLCreateSystemDefaultDevice()` nil.

Scope: BGRA8Unorm 2D textures (host memory or one-plane BGRA IOSurface), one queue, a render pass
with exactly one clear colour attachment, an optional single texture-to-texture blit, synchronous
execution at `commit`, status codes from 26B131 BridgeSupport and NSError on rejection. Descriptor
objects come from the board's Metal.framework (`MTLTextureDescriptor`, `MTLRenderPassDescriptor`).

Results on the ROCK (`--local`, then `--board`):

- Rejected: wrong pixel format, plane 1, load action Load, commit with an unfinished encoder,
  bad pitch/mip level/overflowing origin, and an out-of-bounds copy (no pixels changed).
- Deferred execution: the pixel stayed unchanged after encoding and changed only after commit.
  A descriptor change after encoding did not alter the encoded clear colour.
- Clear plus a 1792×984 inset blit of the CPU 07 raster frame into a shared IOSurface: the green
  64/48-pixel border and all 2,073,600 pixels matched the reference after readback. The blit source
  was released before commit and stayed alive through the command buffer's retain.
- `--board` then presented that verified surface via `MalumRock3aPresent` and closed the client.
  WindowServer remained disabled; the board stayed up (1 h uptime, same boot session).
  The operator saw the green border and CPU 07 on HDMI and reported no visible artifacts.

The first board run crashed (SIGSEGV in `rock3a_metal_test`): the freestanding `NSObject`
declaration lacked `isa`, so subclass ivars started at offset 0 and overwrote the class pointer.
Fixed in [MetalABI.h](../malum-metal/rock3a/MetalABI.h); `R3Texture.owner` moved from offset 0 to 8.

Host checks: `python3 -m unittest tests.test_rock3a_metal` (command state machine, bounds and
deferred execution, plus a separate ASan/UBSan run) and 34 related graphics/package tests passed.

Not covered: shaders/pipelines, draws, buffers, other formats, asynchronous completion handlers,
system device discovery, IOMobileFramebuffer and WindowServer. Next gate: decide how an honestly
named software device is discovered by Metal.framework (plug-in loading path on 26B131), then run
WindowServer's own render pipelines through the existing CPU rasterizer.

### Metal device discovery on the ROCK (read-only, 2026-12-20)

The Pi 5 path on 26B131 ([malum-xlate README](../malum-xlate/README.md) step 4,
[malum_v3d_service.cpp](../malum-kext/malum_v3d_service.cpp)) needs three parts:

1. A kernel service of class `IOAccelerator` (or `IOGPU`) with `IOMatchCategory=IOAccelerator`,
   `MetalPluginName` and `MetalPluginClassName`. Metal opens it and calls
   `initWithAcceleratorPort:options:` on the plug-in's principal class.
2. The signed plug-in bundle under `/Library/GPUBundles/` on the Data volume.
3. The executable's CDHash in the boot trust cache (`malum_pack.py --extra-bins`).

On the running ROCK: `ioclasscount` reports `IOAccelerator = 0` (class present from IOGraphicsFamily,
no instance), `IOGPU` and `IOMobileFramebuffer` absent (IOGPUFamily and IOMobileGraphicsFamily not
loaded). `/Library/GPUBundles` is empty with the `restricted` flag. The packed run-14 kernelcache sets
`csr_active_config = 0x1ff7` (including `unrestricted_fs` and `executable_policy_override`);
`csrutil status` still prints "enabled", so do not use that output as the effective mask.
The accelerator KPIs (`kpi_IOAccelerator_ctor`, vtable, metaclass) are already generated for both boards;
the generic `ServiceClass` helper in [v3d_service_class.hpp](../malum-kext/v3d_service_class.hpp) has no V3D
dependency. No user-space-only route exists: Metal enumerates only registered kernel services.

### Metal device: system discovery works (2026-12-20)

Built on Linux, host-tested, installed on the ROCK and verified (see "Board result" below):

- Kernel: [accel_rk3568.cpp](../malum-kext/rock3a/accel_rk3568.cpp) registers `MalumRock3aAccelerator`
  (subclass of `IOAccelerator`, attached to IOResources) only with the boot argument `rock3a_metal=1`.
  Properties: `IOMatchCategory=IOAccelerator`, `MetalPluginName=MalumRock3aMetal`,
  `MetalPluginClassName=MalumRock3aMTLDevice`, `MalumRenderer=cpu-software-v1`, `model`
  "ROCK 3A software renderer (CPU)". No user client, no hardware access, a single attempt per boot.
  `IOAccelRevision=2`/`IOAcceleratorTypes=1` repeat the Pi values; they claim no GPU.
- Plug-in: [Plugin.m](../malum-metal/rock3a/Plugin.m) (principal class, subclass of `R3Device`, so
  still only clear + blit on the CPU). `initWithAcceleratorPort:options:` returns nil unless the
  registry entry says `MalumRenderer=cpu-software-v1`. **WindowServer receives nil** unless the file
  `/private/var/db/malum-rock3a-ws-metal` exists, because render pipelines are still missing.
  Pi stability values: `featureProfile` 10001, empty `initFeatureQueries`, Common1 (3001) only,
  `argumentBuffersSupport` 0, `readWriteTextureSupport` 1, `supportsFeatureSet` NO.
- Bundle: `python3 scripts/build-rock3a-metal-bundle.py --out build/rock3a-metal-bundle/MalumRock3aMetal.bundle`.
  arm64 is linked with ld64.lld; the arm64e slice is the same image with its chained fixups
  converted to `DYLD_CHAINED_PTR_ARM64E_USERLAND24` (Python port of
  [slice.hpp](../malum-metal/packaging/slice.hpp)). Without macOS codesign the linker's ad-hoc
  CodeDirectory is rehashed per slice and the linker-signed flag cleared; Info.plist is **not sealed**
  (difference from the Pi bundle; trust comes from the trust cache). Reproducible: two builds gave
  identical bytes. Device.m's classes are built with a `MalumRock3a` prefix inside the bundle so a
  test program that links Device.m itself has no duplicate classes.
- Boot files in `build/rock3a-boot-metal/`: run-14 recipe plus the accelerator object
  (`build/work-rock3a-metal/vma2_arm64_e_kext.img`), `--extra-bins` with the bundle executable
  (packer printed both CDHashes) and the boot arguments
  `malum_rock3a=1 rock3a_bootfb=1 rock3a_present=1 rock3a_present_test=1 rock3a_metal=1`.
  `boot.cmd` differs from run 14 only in the image size check; `MLOGLAYOUT.JSON` is identical.
- Discovery probe: `build/rock3a-metal-discovery/rock3a-metal` (the Metal command test, now also
  printing the default device name). Expected after installation: `enumerated=1 default=yes`.
- Host tests: `python3 -m unittest tests.test_rock3a_display tests.test_rock3a_metal_bundle`
  (service publication and four failure cases with modeled KPIs; slices, fixup equality,
  signatures, kernel/plug-in names).

Board result (2026-12-20, board time 07:26 boot):

- BOOT (FAT, 209.7 MB, partition UUID `8AD4B164-F15B-4FC7-BC02-866E9A699B00`) cannot be mounted on the
  board (msdosfs.kext does not load). It was read raw over SSH (backup:
  `build/rock3a-boot-backup-20261220-run14/BOOT-disk0s1.img`, SHA-256 `ee5196c2…`), changed locally
  with mtools (`malum_mlog.img`, `boot.scr`, `boot.cmd`, their lines in `SHA256SUMS`; `R3ID.TXT`
  unchanged; `fsck.fat` clean) and written back with `dd` to `/dev/rdisk0s1`, read-back hash identical.
- After the reboot: `kern.bootargs` contains `rock3a_metal=1`, `ioclasscount IOAccelerator = 1`, the
  registry entry carries all properties above.
- First bundle: Metal loaded it and created the device, then `MTLAddDevice` asserted
  `[newDevice conformsToProtocol:@protocol(MTLDevice)]`. Fix as in the Pi device: answer
  `conformsToProtocol:` for `MTLDevice`/`MTLDeviceSPI` by name.
- Fixed bundle (CDHashes arm64 `5f7f277e1f455e1b6e3875410344f2865608f176`, arm64e
  `225f4faa470225350c48b9cf612a47d7abd1b6d9`), copied over the first one without a new BOOT image:
  `rock3a-metal-discovery --local` prints `enumerated=1 default=yes`, default device
  "ROCK 3A software renderer (CPU)". The previous bundle is kept as
  `/var/root/rock3a/MalumRock3aMetal.bundle.v1`.
- System device test (same boot): the probe runs its clear/blit checks first on its own process-local
  device, then unchanged on the object from `MTLCreateSystemDefaultDevice()` (class
  `MalumRock3aMTLDevice` from the bundle, not wrapped by Metal.framework). Both pass: rejected
  invalid formats/planes/load actions, deferred clear with descriptor snapshot, bounds checks,
  1920x1080 clear + inset blit into a shared BGRA IOSurface compared pixel by pixel with the CPU
  reference. Only the expected report of the first (protocol-assert) run was added; no panic.
- **Trust cache is one step behind:** BOOT still lists the first bundle's CDHashes. A normal process
  loads the fixed bundle anyway; WindowServer (platform process, library validation) will need a
  repacked BOOT image with the current CDHashes. Repack whenever the bundle changes.

Not verified: render pipelines/shaders (not implemented), the arm64e slice (the test program is arm64),
WindowServer. Rollback: write the backup image back to the BOOT partition (or copy its run-14
`boot.scr` and `malum_mlog.img`); without `rock3a_metal=1` the bundle is never loaded.

### WindowServer: remaining gates (analysis of the Pi path, 2026-12-20)

Code reading only, nothing built. Two independent gaps remain:

1. **Display (IOMobileFramebuffer).** The Pi publishes `RavynPi5MobileFramebuffer`
   (chain `AppleCLCD2 -> IOMobileFramebufferLegacy`, runtime metaclasses, loads
   `com.apple.iokit.IOMobileGraphicsFamily`), attached to a `RavynPi5Display` IOService, plus a
   `/arm-io/disp0` DT node (`device_type=display-subsystem`, added by `malum_pack.py` only outside
   the ROCK branch). Its own user client (class name must start with `IOMobileFramebuffer`, the
   WindowServer sandbox only allows that prefix and IOSurface) implements the swap selectors
   4/5/6/52/81/91/92 with the same 0x6e0 record and `SwapReceipts` the ROCK present client already
   uses, plus info selectors (7, 8, 12, 18, 23, 25, 28/90, 29, 53, 77, 83, 123), notification ports
   and hot-plug selector 72. The IOMFB glue in `display_bcm2712.cpp` (metaclasses, properties, user
   client) is board-independent but has no backend interface; `present::submit` is the natural ROCK
   backend. "FB Count = 0" on the ROCK matches the missing `disp0` node and service.
2. **Metal rendering for WindowServer.** The Pi plug-in ignores WindowServer's shader code,
   classifies pipelines by function name and draws either on V3D (mfrp/mfws/mfcs) or with the CPU
   rasterizer (`rv_raster_tri`, blend, scissor, sampling). Its constructor and presentation need
   the V3D user client (`malum_probe_gpu`, framebuffer selectors), so it cannot run on the ROCK
   unchanged; the CPU tier would have to be separated from ~300 GPU call sites, and compute/blur
   passes have no CPU path (they are skipped, so Liquid Glass degrades).

### IOMobileFramebuffer for the ROCK (installed, 2026-12-20)

Gap 1 above, implemented in [mfb_rk3568.cpp](../malum-kext/rock3a/mfb_rk3568.cpp). Enabled only with the
boot argument `rock3a_mfb=1` (together with `rock3a_bootfb=1 rock3a_present=1`):

- `present::run` then publishes `MalumRock3aMobileFramebuffer` instead of the diagnostic
  `MalumRock3aPresent`. Both use `present::submit`, never at the same time.
- Class chain `MalumRock3aMobileFramebuffer -> AppleCLCD2 -> IOMobileFramebufferLegacy`. The runtime
  metaclasses and the cloned Legacy vtable follow the Pi glue. The instance is 0x2000 bytes, and
  width/height are cached at +0x1bf0/+0x1bf4. The provider is `MalumRock3aDisplay` (`boot_provider()`).
- Properties are the Pi set with fixed values:
  - Timing: 1920x1080@60, CEA timing 2200x1125 at 148.5 MHz with positive syncs (from
    `rk3568_vo_soc.hpp`). The IDs are timing 1000 and color 100.
  - Layers: `CursorPlane=1`, `MaxNumLayers=2`.
  - Scaling: `RGBLayer_MinScaleFraction=1`, so no HiDPI canvas is offered. `MaxSrc*` is 1920x1080.
  - Also published: IOAV `TimingElements`/`ColorElements`, `DisplayAttributes`, and `Transport` HDMI.
  - `DisplayID` is the registry entry ID.
- User client `IOMobileFramebufferMalumRock3aUserClient`:
  - Any process may open it and read the display description (selectors 7, 8, 18, 23, 24, 25,
    27/17, 28/90, 29, 42, 49, 51/57, 53, 67, 72, 74, 77, 79 type 0x41, 83, 123, plus the no-op list).
  - Only one client may swap. It must be root or uid 88 `WindowServer`, and the calling task must be
    the client's own. The first SwapBegin (4) claims the display; any later claim gets
    `kIOReturnExclusiveAccess`.
  - When the owner closes or is destroyed, the console is restored, at the latest after a submit
    that is still running.
- SwapSubmit (5):
  - The ticket is claimed, then the record goes through `present::decode` and `present::submit`
    without holding the client lock.
  - A record outside the supported subset, or a failed submit, still completes the ticket and returns
    success, as the Pi single-output path does. It is logged as `[ROCK3A-MFB] swap not shown`, rate
    limited.
- Other selectors:
  - SetCanvasSize (53) with a different size is accepted and logged; the output stays at 1080p.
  - RequestPowerChange (12) is only stored; there is no HDMI blanking.
  - SetGammaTable (17) is stored and returned by 27, but not applied.
- `malum_pack.py` adds `/arm-io/disp0` (`device_type=display-subsystem`,
  `compatible=malum,rock3a-display`) in the ROCK branch, **only** when the boot arguments contain
  `rock3a_mfb=1`.
- Host test: `tests/rock3a_mfb_driver.cpp` (via `tests.test_rock3a_display.test_mobile_framebuffer`).
  It covers properties, the timing element, reference counts, reader versus owner, swaps,
  rejections, notification ports, close during submit, and three publication failures.
  - The synthetic KPI header had `kSlotUCExternalMethod` and `kSlotUCRegisterNotificationPort` both
    on slot 295, so the second assignment overwrote external methods.
  - Corrected to 272 as in the real KC (`build/malum-kext-rock3a/vma2_kpi_slots.hpp`).
  - All 275 ROCK/synthetic-KPI tests pass.
- Boot files in `build/rock3a-boot-mfb/`:
  - `malum_mlog.img` (SHA-256 `cd8a2be2…`) from kext KC `build/work-rock3a-mfb/vma2_arm64_e_kext.img`.
  - Trust cache with the **current** bundle CDHashes (`5f7f277e…`/`225f4faa…`; this closes the
    trust-cache lag noted above).
  - Boot arguments `malum_rock3a=1 rock3a_bootfb=1 rock3a_present=1 rock3a_present_test=1
    rock3a_metal=1 rock3a_mfb=1`.
  - `boot.scr` `fb963807…`. `boot.cmd` differs from the Metal build only in the size check, and
    `MLOGLAYOUT.JSON` is identical.
- Not verified on hardware:
  - whether `IOMobileFramebufferLegacy::start` runs on the RK3568 kernel the way it does on the Pi;
  - what WindowServer does with the display but without a Metal device. The plug-in still returns
    nil for WindowServer without `/private/var/db/malum-rock3a-ws-metal`.
- A panic during boot can only be undone with the SSD on the Mac (BOOT restore from
  `build/rock3a-boot-backup-*`).

Board result (2026-12-20, board time 07:58 boot):

- BOOT before the write was byte-identical to `build/rock3a-boot-metal/BOOT-disk0s1.new.img`
  (`717ae130…`). That file is kept as the backup in `build/rock3a-boot-backup-20261220-metal/`.
- The new BOOT image `build/rock3a-boot-mfb/BOOT-disk0s1.new.img` was built with mtools:
  - changed files: `malum_mlog.img`, `boot.scr`, `boot.cmd`, `SHA256SUMS`;
  - `R3ID.TXT` is unchanged and `fsck.fat` is clean.
- Written with `dd`. The read-back hash matched (`776b7fc1…`). The board rebooted over SSH and was
  reachable again after about 2 minutes.
- Checks after the reboot:
  - `kern.bootargs` contains `rock3a_mfb=1`.
  - `ioclasscount`: `MalumRock3aMobileFramebuffer = 1`, `AppleCLCD2 = 1`,
    `IOMobileFramebufferLegacy = 1`, `IOAccelerator = 1`; `MalumRock3aPresent` no longer exists.
  - So `IOMobileFramebufferLegacy::start` works on the RK3568 kernel.
  - The node is registered with `DisplayID = 534`, `IOUserClientClass`, `TimingElements`
    (total 2200), `DPTimingModeId = 1000`, and `IOMFBScalingLimits` as built.
  - `/arm-io/disp0` (`malum,rock3a-display`) is in the IODeviceTree.
- No client has the framebuffer open yet. WindowServer is still disabled by the launchd override.
- The `[ROCK3A-MFB]` lines go to the RAM log, not to `dmesg`.

WindowServer trial with the framebuffer (2026-12-20, board time 08:02, approved by the user):

- **Method.** WindowServer was started temporarily with
  `launchctl load -F /System/Library/LaunchDaemons/com.apple.WindowServer.plist` and watched for
  50 s. The job was then removed again (`unload -F`, `remove`). Afterwards:
  - the override is still `disabled`, no job is loaded and no WindowServer process runs;
  - no framebuffer user client is left open.
  - Logs and the crash report are in `build/rock3a-ws-trial-mfb/`.
- **The display gate is passed.**
  - IOMobileFramebuffer logged `iomfb_match_callback: external-0` and
    `All Display Instances enumerated successfully - FB Count = 1`, then
    `IOMobileFramebufferOpenByName: ... found=1 ... Name = external-0`.
  - Each WindowServer process opened two `IOMobileFramebufferMalumRock3aUserClient`s.
  - CoreAnimation logged `Display 1 1 timing modes, 1 color modes` and
    `current mode (1920 x 1080) [1000 100], preferred mode (1920 x 1080) [1000 100]`.
  - Only optional keys were missing (e.g. `IOMFBSupportsSecureIndicator`, `IOMFBSupportsLFC`,
    `DisplayPipeStrideRequirements`). The RelbufInfo notification is unsupported (0xe00002c7), which
    is not fatal.
- **The next gate is Metal.**
  - `Metal device initially absent.` at +7 s, then
    `No suitable Metal devices present after 30 seconds.`
  - The process aborted in `SkyLight __WSSystemCanCompositeWithMetal_block_invoke` (from
    `WSCompositorActivateDefault`, `WSInitialize`). The crash report is
    `WindowServer-2026-12-20-080357.ips` (PID 463, SIGABRT); launchd had restarted it once.
  - This is expected: the plug-in returns nil to WindowServer as long as
    `/private/var/db/malum-rock3a-ws-metal` is missing. No compositor ran, so no swaps reached the
    framebuffer.
- **Unrelated reports.** `DumpPanic-2026-12-20-080326.000.ips` is a crash of the DumpPanic process
  itself (bug_type 309, 300 s after boot), not a kernel panic. It happens on every boot, as at 06:07.
  The kernel stayed up; uptime and boot time are unchanged.

### Metal for WindowServer: the Pi CPU compositor (bundle installed, 2026-12-20)

Gap 2 of "WindowServer: remaining gates". Experimental: everything renders on the CPU.

- **Design.** [CpuDevice.m](../malum-metal/rock3a/cpu/CpuDevice.m) `#include`s the Pi plug-in
  `MalumV3DMetal.m` **unchanged** and adds the principal class
  `MalumRock3aMTLDevice : RavynV3DMTLDevice`. Its `initWithAcceleratorPort:options:` keeps the ROCK
  contract (`MalumRenderer=cpu-software-v1`, WindowServer only with
  `/private/var/db/malum-rock3a-ws-metal`) and never opens a V3D connection. With `gDev.conn == 0`
  and `gDev.useHwBo == 0`, every V3D path of the Pi code stays off:
  - there is no 3D/2D engine context;
  - buffers and textures live in host memory or in their IOSurface;
  - direct scanout and display-directed swaps are off, so WindowServer presents through
    IOMobileFramebuffer SwapSubmit.
- **Stubs.** [GpuStubs.c](../malum-metal/rock3a/cpu/GpuStubs.c) replaces the V3D back ends that the
  Pi build links from Mesa and LLVM (mfws, mfrp, mfcs, air_stitch). Each one reports
  "unavailable" the way the Pi code expects:
  - pipeline creation returns NULL, and dispatches and draws fail;
  - waits on work that was never queued succeed.
  `rock3a/cpu/stub/` holds placeholders for the generated V3D program image and two Mesa register
  headers; they are only there so the shared headers compile.
- **Build.** `python3 scripts/build-rock3a-metal-bundle.py --out <new>/MalumRock3aMetal.bundle`.
  - It uses the Pi compiler flags with `-mcpu=cortex-a55` and targets macOS 15.0.
  - TBD stubs are derived from the actual imports. A symbol outside the seven system images
    fails the build.
  - The build is reproducible: arm64 CDHash `bbfb5f59…`, arm64e `af6b44e5…`, executable SHA-256
    `d9e3ca42…`, 1.18 MB.
  - [Plugin.m](../malum-metal/rock3a/Plugin.m) is no longer built; it is replaced by CpuDevice.m.
- **Scope.** The CPU compositor exists only in WindowServer mode (process name `WindowServer`):
  - it classifies pipelines by SkyLight/QuartzCore function names (`malum_rv_classify`) and rasterizes;
  - other processes get the Pi app encoder, which needs mfrp, so their own shaders fail with a
    command-buffer error;
  - named QuartzCore function constants are not resolved (no LLVM bitcode reader), and blur and
    compute outputs are marked unusable, as on a Pi without GPU.
- **Board probe** ([rock3a_commands.m](../tests/metal/rock3a_commands.m),
  `python3 -I scripts/build-rock3a-raster.py --metal --out <new>`, SHA-256 `dac89d4a…`):
  - The probe draws through `MTLCreateSystemDefaultDevice()`:
    - a `SimpleColorVertex/SimpleColorFragment` quad;
    - the same quad with premultiplied blending;
    - a scissored quad;
    - a 16x16 `SimpleVertex/SimpleTextureFragment` quad.
  - It then compares all 1920x1080 pixels of the shared BGRA IOSurface (exact; ±1 only where blended)
    and checks a shared event signalled after commit.
  - To get the compositor, a copy of the probe runs under the name `WindowServer` with the opt-in
    file present for that run only.

Board result (2026-12-20, board time 08:29, same boot as the IOMFB install, no reboot):

- The previous bundle is in `/var/root/rock3a/MalumRock3aMetal.bundle.v2` (executable `5069b51b…`).
  The new one is in `/Library/GPUBundles/` (`d9e3ca42…`).
- `rock3a-metal-draws --local` as an ordinary process:
  - the process-local clear/blit checks pass;
  - the system device is `MalumRock3aMTLDevice`, "ROCK 3A software renderer (CPU)";
  - `newDefaultLibrary` returns nil, because outside WindowServer the Pi code passes libraries to
    Metal's own compiler.
- Run as `WindowServer` with the opt-in file: all checks PASS.
  - `malum_composite.log` shows `sl-color/color` (blend 1,5) and `sl-tex/tex` with the declared
    vertex layouts.
  - `malum_ws_mtl.log` shows `bo=0 hw=0` (CPU only).
  - The opt-in file was removed again, and `com.apple.WindowServer` is still disabled.
  - Logs: `build/rock3a-metal-cpu/board/`.
- **Trust cache:** BOOT still lists the previous bundle's CDHashes. Ordinary processes load the new
  bundle anyway; WindowServer needs `build/rock3a-boot-cpu/BOOT-disk0s1.new.img` (SHA-256
  `906d8af3…`).
  - It is the installed BOOT (`776b7fc1…`) with a repacked `malum_mlog.img` (`be645fc3…`) and its
    `SHA256SUMS` line. Only the trust-cache bytes differ; `boot.scr`/`boot.cmd` are byte-identical.
  - Written 2026-12-20 (board time 08:33) after re-checking partition identity, image hash and the
    current BOOT hash; read-back `906d8af3…`. Backup of the previous BOOT:
    `build/rock3a-boot-backup-20261220-cpu/BOOT-disk0s1.img` (`776b7fc1…`).
  - After the reboot (08:34): same boot arguments; `MalumRock3aMobileFramebuffer`,
    `MalumRock3aAccelerator` and `IOAccelerator` each = 1; WindowServer still disabled, opt-in file
    absent. A `shutdownStall` report was written during the reboot, as on earlier reboots.

Not verified: the arm64e slice.

#### WindowServer trial with CPU Metal (2026-12-20, board time 08:37)

Method: the opt-in file was created, then `launchctl load -F` was run and the process watched for
90 s. Afterwards the job was unloaded and removed, the opt-in file was deleted, and the check
confirmed `"com.apple.WindowServer" => disabled`. Logs: `build/rock3a-ws-trial-cpu/`.

- **Metal gate passed.** There was no abort in `__WSSystemCanCompositeWithMetal`.
  - SkyLight logged "Metal compositor activated".
  - WindowServer (PID 384) ran stably from +10 s to +90 s, with 2 IOMFB user clients.
- **Composition runs on the CPU.**
  - `malum-rock3a-ws.log` reports "cpu gpu-off 8 draws 100%".
  - The pipelines were classified as qc-spc and qc-gen. `malum_ws_mtl.log` shows `bo=0 hw=0`.
  - For `fixed_frag_lph_cpf`, the function constants could not be resolved without AIR, so the
    built-in renderer was used.
  - CoreAnimation reported "timed out fence" twice.
- **Display surface format:** WindowServer renders "CA Framebuffer" (sid 3 and 5) as
  1920x1080 `MTLPixelFormatRGBA16Float` (115). The IOSurface format is `0x52476841`
  (`'RGhA'`), with 8 bytes per pixel and a pitch of 15360.
- **Nothing was shown on HDMI.** `present::Source::map` accepts only BGRA8.
  - Each swap logs `[ROCK3A-GUI] layout rejected 1920x1080 pitch=15360 format=0x52476841 bpe=8`
    followed by `[ROCK3A-MFB] swap not shown rc=0xe00002c7` (kIOReturnUnsupported).
  - The first swap was refused earlier, with `rc=0xe00002c2` (kIOReturnBadArgument from
    `decode`/`compose`).
  - Only 4 swaps arrived in 90 s.
- **Other observations:** a new `mobileactivationd` crash report, as on earlier runs.
- **Consequence:** the RGBA16F framebuffer has to be converted to BGRA8.
  - According to the Pi converter (`mfws.c`, `RGBA16F` read), WindowServer stores
    already-encoded extended sRGB. Values are clamped to [0,1] without a gamma step.
  - Half to unorm8 conversion works with integer operations only: sign, exponent and mantissa,
    with rounding. So the kernel composer can do it without an FPU.

#### RGBA16Float desktop in the kernel composer (BOOT written 2026-12-20)

- `present_rk3568.hpp`:
  - `Layout::valid` accepts `'RGhA'` with 8 bytes per pixel for the desktop only. The cursor stays
    BGRA8.
  - `unorm8` converts one half value to 8 bits with integer arithmetic. Negative values and NaN
    give 0; values of 1.0 and above, including +inf, give 255; ties round up.
  - `half_frame` writes the opaque BGRA8 frame; `Composer::compose` takes the desktop format and
    rejects any other format.
- `present_rk3568.cpp`: `Source` keeps the surface format. `draw` logs the conversion time of the
  first 3 RGBA16F frames (`[ROCK3A-GUI] RGBA16F desktop converted in … us`); the cost on the
  board is not yet measured.
- Host test `tests/rock3a_present_driver.cpp` (run by `test_rock3a_display.test_presentation`):
  - all 65536 half values against an IEEE binary16 reference;
  - a padded 1920x1080 RGBA16F frame with negative, NaN, +inf and >1 values;
  - rejection of unknown formats, short buffers and narrow pitches;
  - the new `Layout` cases.
  All 124 ROCK 3A host tests pass.
- Build (kernel compiled with `-mgeneral-regs-only`; code size +560 bytes):
  - `build/work-rock3a-rgha/` from `build/work-rock3a-mlog/` with `build_malum_kext.py --board rock3a`.
  - Packed with the same trust caches, the same CPU Metal bundle and the same boot arguments as
    `build/rock3a-boot-cpu/`.
  - `build/rock3a-boot-rgha/`: `malum_mlog.img` (`b11440b8…`) and `BOOT-disk0s1.new.img`
    (`8e129b21…`). The image is the installed BOOT (`906d8af3…`) with the new `malum_mlog.img`
    and its `SHA256SUMS` line; `boot.scr`/`boot.cmd` are byte-identical.
  - Written 2026-12-20 (board time 08:49) after re-checking partition identity (EFI, UUID
    `8AD4B164…`, 209715200 bytes, KPART512GBC2DVT), image hash and the current BOOT hash
    (`906d8af3…`); read-back `8e129b21…`. Backup of the previous BOOT:
    `build/rock3a-boot-backup-20261220-rgha/BOOT-disk0s1.img` (`906d8af3…`).
  - After the reboot (08:49:59): same boot arguments; `MalumRock3aAccelerator` (IOAccelerator) and
    `MalumRock3aMobileFramebuffer` (AppleCLCD2/IOMobileFramebuffer) are present; WindowServer is
    still disabled and the opt-in file is absent. Another `shutdownStall` report was written.
- WindowServer trial with this BOOT (2026-12-20, board time 08:54:45, 120 s, logs
  `build/rock3a-ws-trial-rgha/`). Same cleanup as before: job removed, opt-in deleted,
  `"com.apple.WindowServer" => disabled`.
  - **The RGBA16F swaps are accepted.** Three desktop frames were converted and flipped
    (`[ROCK3A-GUI] RGBA16F desktop converted in 1360908 / 1382124 / 1235216 us`).
    Only the first swap was refused, as in the previous trial (`rc=0xe00002c2`).
    There were no `layout rejected` lines.
  - **The conversion is far too slow: 1.24–1.38 s per frame.**
    - The loop issues 3 `ldrh` per pixel (`present_rk3568.cpp` is built with `-Os`). That is
      about 6.2 M loads, or roughly 210 ns per load, which is the latency of one uncached DRAM
      access.
    - Inference, not yet measured directly: the kernel's default `kpi_IOMemoryDescriptor_map` of
      WindowServer's framebuffer IOSurface is non-cacheable.
  - **WindowServer's CPU compositor is also slow.**
    - Clearing a 1080p RGBA16F target takes about 205 ms. It takes the same time for the IOSurface
      and for a non-IOSurface texture (`io=0x0`).
    - Full-frame passes take 0.4–2.3 s; for example, `#78` → `#80` took 2.33 s.
    - So this cost is the renderer's per-pixel work, not the surface memory.
  - Only about 3 frames reached the display in 120 s. CoreAnimation logged `Timer delayed by
    5.44s`, one `timed out fence`, and once `display 1 swap_end returned error e00002c1`
    (kIOReturnNotPrivileged from `mfb_rk3568.cpp`; cause not yet found).
  - On the monitor, the user saw a black screen with a mouse pointer, at what looked like a very
    low resolution.

#### Faster RGBA16F read (2026-12-20: first build bricked the boot; fixed build on the board)

- `Source::map` maps the desktop surface as `kIOMapReadOnly | kIOMapCopybackCache` (0x1300).
  - It runs `dc civac` over the alias before each read. This is a write-back alias of a memory
    region the client maps non-cacheable.
  - That is safe only because the kernel never writes through the alias.
  - The cursor keeps the default mapping.
- `half_frame` makes one 64-bit load per pixel and looks each channel up in a 15 KiB table
  (`half_table`). `fast_unorm8` matches `unorm8` for all 65536 values (host test).
- `present_rk3568.cpp` is built with `-O2`. The disassembly shows one `ldr x` and three `ldrb` per
  pixel, and no FP/SIMD instructions.
- Build:
  - Kernel work directory `build/work-rock3a-fast/`; RO data +15 KiB.
  - `build/rock3a-boot-fast/`: `malum_mlog.img` (`892d5b6a…`) and `BOOT-disk0s1.new.img`
    (`eb1450c6…`). It is based on the installed `8e129b21…`; boot scripts are unchanged.
- **Boot failure with `eb1450c6…`** (written 09:10 board time, backup
  `build/rock3a-boot-backup-20261220-fast/`):
  - After the reboot the board no longer answered ping or SSH.
  - Cause, found in the code: with `rock3a_present_test=1`, `exercise` → `make_source` maps its
    own desktop surface through `Source::map`, which now maps read-only. It then writes the test
    pattern into that mapping. This is a kernel data abort during boot, and with
    `debug=0x14a` the board panics and reboots again on every boot.
  - Fix: `Source::map(…, client)`. Only WindowServer's desktop surface (`submit`) gets the cached
    read-only alias; the self-test keeps a writable default mapping.
  - Fixed build: `build/work-rock3a-fast2/`, `build/rock3a-boot-fast2/BOOT-disk0s1.new.img`
    (`f5b88a18…`, `malum_mlog.img` `cf89f70f…`).
  - Recovery on the Mac: `build/ROCK3A-Restore/restore.py` writes back the last good BOOT
    (`8e129b21…`).
    - It finds the partition by GPT UUID, partition size and disk size.
    - It writes only if the current content is the broken `eb1450c6…`, and checks the read-back.
    - sudo is used only for the raw dd calls.
  - Lesson: a host test does not cover `make_source`. Every caller of a changed kernel path,
    including boot-time self-tests, must be checked before writing BOOT.
- **Fixed build on the board** (2026-12-20):
  - After the Mac restore, the board came back with `8e129b21…`. Then `f5b88a18…` was written over
    SSH (read-back verified) and the board rebooted at 09:29:04 with drivers present.
  - WindowServer trial at 09:31:15 (120 s, logs in `build/rock3a-ws-trial-fast/`; cleaned up and
    disabled again):
    - **Kernel RGBA16F conversion: 61.3 / 57.4 / 57.6 ms per frame**, down from 1.24–1.38 s.
    - **WindowServer composited only three 1080p frames in 120 s**, at 09:31:57, 09:31:58 and
      09:32:26. Each pass took 0.4–0.6 s.
      - Between frames WindowServer idles. CoreAnimation logs `timed out fence` at 09:31:46 and
        09:32:16; each is followed about 10 s later by a frame. Which fence this is, is still open.
    - `Language Chooser` (pid 347) runs: loginwindow reports "No local users found", then "Language
      Chooser Launched". It restores its windows.
      - Its Metal compute pipelines fail ("V3D compute back end unavailable"): VideoToolbox
        `VTMTSComputeFunction` and CoreImage `ci_swizzle_rgb1_srgb_noop_swizzle_rgb1`.
      - The CPU Metal device gives non-WindowServer processes neither compute nor the CPU raster.
    - `audiomxd` wrote about 400,000 log lines in the 2 minutes, most likely load on the CPU.
- **First login window on HDMI** (2026-12-20, board time 09:45:21; logs in
  `build/rock3a-ws-trial-login/`):
  - Cause of the black screen before: `Language Chooser` draws with its own Metal shaders
    (`backgroundVertex/backgroundFragment`, `textVertex/textFragment`, CoreImage and mipmap
    compute). Without a GPU or shader back end these pipelines fail, so it draws nothing.
  - Changes on the board, with the user's approval; undo by deleting them:
    - `/var/db/.AppleSetupDone` (root:wheel 0644);
    - `/Library/Preferences/.GlobalPreferences` `AppleLanguages=(de-DE)`, `AppleLocale=de_DE`;
    - local test account `malum` (UID 501, GID 20, "Malum Test", home `/Users/malum`, no password
      and no `AuthenticationAuthority`).
  - The old loginwindow (waiting for the Language Chooser) never asks for WindowServer, so
    `load -F` alone did not start it. During the trial the Language Chooser, Setup Assistant and
    loginwindow were stopped; launchd restarted loginwindow, and that started WindowServer.
  - **Result:** WindowServer 679 and loginwindow 678 ran stably for 180 s; there was no Language
    Chooser and no Setup Assistant.
    - The user saw on the monitor: a grey screen (wallpaper missing), the date "So 20. Dez" at the
      top, the login for "Malum Test", and the mouse pointer top left, at what looks like 1080p.
    - 11 RGBA16F framebuffer passes in 180 s. CPU compositor: about 1600 draws per statistics
      window. Kernel conversion 57.6 ms. `timed out fence` appeared twice.
  - **The mouse does not move.** It is recognized (`RK3568 USB HID Device`, usage 1/2) and
    WindowServer configures pointer acceleration. But the xHCI driver logs `HID xfer cc=36`
    (Split Transaction Error) for slot 3 ep 5, then "giving up after 5 failed recoveries … endpoint
    stays halted until the device is replugged". That points to a low- or full-speed device behind
    a hub's transaction translator. Analysed below.
- **Mouse pointer fix (BOOT `2473603e…`, mlog `e1199727…`, written 2026-12-20, based on the
  installed `f5b88a18…`; backup `build/rock3a-boot-backup-20261220-mouse/`):**
  - Analysis (observed): the mouse is interface 1 of the 2.4 GHz receiver `6080:8060` (slot 2,
    behind the 4-port hub at slot 1). Its reports did arrive (HIDSTAT 151). The halted slot 3 is
    a second device, `32d7:0001` (absolute pointer and a touch-screen interface whose descriptor
    IOHID cannot parse), not the mouse.
  - Actual cause: WindowServer opens **two** IOMobileFramebuffer clients (main thread and the
    CoreAnimation display thread, which also sends the 60 Hz pointer swaps). `mfb_rk3568.cpp` only
    admitted the client that began swapping first, so 520 pointer swaps failed with
    `swap_end returned error e00002c1` (kIOReturnNotPrivileged) as soon as the mouse moved.
  - Fix: swaps belong to the owner **task**, like the Pi (`g_dual_task`). Any client of that task
    may begin and swap; other tasks still get `ExclusiveAccess`. A new `frames` lock serialises
    `present::submit` across those clients and against the console restore in `retire`. The first
    refusals now log `[ROCK3A-MFB] swap refused: owner task …, privileged …`.
  - USB: isolated cc=36 errors of an idle device added up over minutes and abandoned the endpoint.
    `usb::RecoveryBurst` (`usb_protocol.hpp`, compile-time contract) now gives up only after more
    than 5 recoveries less than 2 s apart. `xhci_rp1.cpp` is shared with the Pi.
  - Host tests: `rock3a_mfb_driver.cpp` covers two clients of one task, a foreign task, and
    closing the non-owner. 150 ROCK/USB/layout host tests pass.
  - Trial (240 s, `build/rock3a-ws-trial-mouse/`): no `swap refused`, **0** `swap_end` errors
    (was 520), three IOMFB opens, two `timed out fence`. HIDSTAT: mouse 1272 reports, keyboard 20,
    no errors. The user confirmed: the pointer moves, and the busy cursor and cursor shape changes
    are correct.
- **Keyboard at the login window (2026-12-20, no kernel change):**
  - Observed: the keyboard works end to end. HIDSTAT counts its reports, and WindowServer logs
    `kCGSEventKeyDown` delivered to `<keyboardFocus; SecurityAgent; token: viewbridge-key-window>`
    (101 key events in the second trial). Enter submits the field: loginwindow logs
    `Authentication failure type = 3` (`-14090`) and shows the password hint.
  - Also observed: `user can't login because the password is not allowed: Malum Test (501)`. The
    test account was created without a password, so it cannot log in at all; the user has to set
    one.
  - Not visible: the typed characters (bullets) in the password field.
    - With the CPU Metal device, SecurityAgent's SwiftUI/RenderBox builds its own pipelines
      (`plane__vertex`, hashed fragment names, VideoToolbox `VTMTSComputeFunction*`). They fail
      ("V3D back end unavailable", hundreds of `renderbox precondition failure`).
    - With `launchctl setenv MALUM_NO_METAL_APP 1`, apps other than WindowServer get no device:
      no RenderBox errors, but the bullets are still missing, and `CAMetalLayer ignoring invalid
      setDrawableSize 0x0` appears. The variable was removed again after the trial
      (`build/rock3a-ws-trial-nometal/`).
  - Conclusion (inference): app-side text field content needs app Metal with the apps' own
    shaders. The ROCK needs a CPU execution path for AIR shaders (AIR → NIR → CPU), the
    counterpart of `malum-air2v3d` on the Pi.
- Next bottleneck in WindowServer's CPU compositor: `malum_fill` → `malum_write` runs once per
  pixel, including the half conversion. That is about 100 ns per pixel on a 1080p RGBA16F clear;
  the draws cost even more.

## Offline SSH setup for the diagnostic SSD

The operator confirmed the Mac `LOCAL OK` test, no sshd override and a refused connection.
With the existing boot files and local run-14 logs, `python3 ROCK3A-MLog/ssh.py install --log LOGS-20261220-134842`
checks the external drive, BOOT hashes, partition UUID and APFS group before prompting. Only the
mount commands and the isolated [offline helper](../scripts/rock3a-ssh-helper.py) use sudo. Data is
remounted with ownership enabled for that mount. The helper uses root-owned directories and pinned
file descriptors. It creates a separate key policy and host key under `/private/etc/ssh`, saves the
original launchd overrides there, then sets `com.openssh.sshd` to false in `disabled.plist`.
Like the project image builder it uses `UsePAM no` (no PAM account/session checks). The diagnostic
policy is **root shell access**, public key only from RFC1918 IPv4 sources, forwarding disabled.
Keep the board on a trusted LAN. A listener is not proof of login. The login identity stays on the
Mac in `~/.ssh/malum-rock3a/`; the helper pins the board key offline for `ssh.py login IP` and
`programm.py --board IP`. No BOOT or WindowServer changes; the diagnostic watchdog still resets.

With the SSD back on the Mac use `python3 ROCK3A-MLog/ssh.py undo --log LOGS-20261220-134842`
to remove only matching managed files, restore the previous SSH override and preserve unrelated
changes. It retains the Mac login key. Do not boot a partially configured disk after a failed write.
Linux host tests cover simulated setup, interruption and rollback, not a physical Mac mount or SSH login.

## What to look for on UART2

```text
[ROCK3A-M27] Stage-1 Relocator Online on RK3568!
[ROCK3A-M27] Firmware FDT recorded in /chosen/firmware-fdt
[ROCK3A-M27] Flushing caches & jumping to Pure-EL1 EL2 Stub @ 0x40080000...
[ROCK3A-M27-EL2] MIDR=... MMFR0=... CNTFRQ=0x00000000016e3600
[BREADCRUMB] id=0x0000000000006510 ...      # GICv3 Group 1 setup on a core (one per core)
[EL2 SMP] PSCI_CPU_ON cpu=0x0000000000000001 ...
```

The kext writes short markers directly to UART2. Example only, **not a captured boot**:

```text
[ROCK3A] drivers: rtc+ nvme+ hdmi+ eth+ temp- shutdown+ IOFindBSDRoot
[ROCK3A] root resolved
[ROCK3A] usb+
```

`+` means the initialization function returned success; `-` means disabled, unavailable or failed.
`PD_PIPE-off` blocks NVMe access. `nvme+` is not proof of a matching partition. `root resolved`
means only that the BSD lookup succeeded, not that APFS mounted or userspace started. USB starts
later so a copied partition UUID on USB cannot win root selection. `eth+` does not mean link up;
`hdmi+` indicates hardware frame and PHY lock, not that the monitor displayed them. `temp-` is
expected if firmware did not enable TSADC. When monitoring is active, read `Rock3aCpuMilliC` and
`Rock3aGpuMilliC` as signed 32-bit values on the platform service only if their respective
`Rock3aCpuTempValid` / `Rock3aGpuTempValid` flags are set. Samples are taken every two seconds.

Breadcrumb `0x6500` means a core found no
redistributor for its affinity, `0x6501` a redistributor that stayed asleep, `0x6200` an interrupt that arrived
before AppleARMGICv3 attached. The kext's `[ROCK3A-NVME]` lines go to the kernel log (`log show` once SSH works).

## CPU shader back end (mfcpu)

The RK3568's Mali-G52 has no Metal driver. Application and WindowServer shaders therefore run on
the Cortex-A55 cores: [mfcpu](../malum-metal/rock3a/cpu/) implements the same `mfcs`/`mfrp` interface
([mfcs.h](../malum-air2v3d/runtime/mfcs.h)) as the Pi's V3D back end. AIR goes through `air2nir` to NIR,
and `mfcpu_prepare`/`mfcpu_compile` turn the NIR into lane-batched bytecode for an interpreter. Fragments
run in 4x4 blocks, vertices in batches of 64, and a compute threadgroup runs as one batch. Work is spread
over the CPU threads (`MFCPU_THREADS`):
- Dispatches complete before `mfcs_dispatch` returns. The plug-in uploads their buffer mirrors before it calls.
- `mfrp_draw` only records a draw. It copies the state and setBytes data and takes a pipeline reference.
- The pass runs its draws in order in `mfrp_pass_end`. That is after the plug-in has uploaded the buffer
  mirrors (`rv_mirror_prepare_render`), which is what a GPU reads when the render job executes.
- A pass is complete when `mfrp_pass_end` returns.

Logs go to `/private/tmp/malum-rock3a-cpu.log` on the board (`MFCPU_LOG`), and every line says `CPU`.
- The file belongs to the process that creates it first (WindowServer). The sandbox does not let
  SecurityAgent, MenuBarAgent or VTDecoderXPCService write it.
- So the first 256 lines of each process also go to the unified log as `[malum:cpu] …` (`log show`).

Host build (Linux, system LLVM 23 plus the Mesa 26.3.2 NIR subset):

```bash
python3 scripts/build-rock3a-mesa.py --target host
```

```bash
python3 scripts/build-rock3a-mfcpu.py
```

```bash
python3 -m unittest tests.test_rock3a_mfcpu
```

Checked on the host against macOS 27.2.1 shaders:
- 358 AIR variants translate, compile and run once.
- RenderBox `plane__vertex`/`plane_color_fragment` is checked per pixel: opaque, premultiplied
  blending (no double blend on the shared edge), and 4x MSAA with resolve.
- SkyLight `SimpleVertex`/`SimpleTextureFragment` is checked per pixel: vertex descriptor fetch,
  perspective-correct varyings, texture sampling.
  - The vertex buffer is filled only after `mfrp_draw`, and the setBytes transform is overwritten after it.
  - The pipeline is released before the pass ends.
- Every RenderBox fragment function draws once.

Function constants go up to index 256; RenderBox glass/displacement and VideoToolbox kernels need
more than 128.

Limitations:
- No per-sample coverage: 4x MSAA attachments receive the pixel's value in all four samples, so
  edges are not antialiased.
- Points are squares without `[[point_coord]]`; lines are quads 1 pixel wide.
- Layered passes draw to layer 0.
- Shadow sampling compares once after filtering.
- Helper lanes' buffer stores are not suppressed.
- Dual-source blending is refused.
- `RB::stitch::*` building blocks and `custom_fn` need the plug-in's stitching/linking.

Memory for mfcpu: the plug-in ([MalumV3DMetal.m](../malum-metal/MalumV3DMetal.m)) allocates, maps,
imports and releases its GPU buffers through the V3D user client. On the ROCK,
[`cpu_bo.c`](../malum-metal/rock3a/cpu/cpu_bo.c) answers these requests in the process:
- When the bundle contains mfcpu, [CpuDevice.m](../malum-metal/rock3a/cpu/CpuDevice.m) sets the connection
  to `MALUM_ROCK3A_CPU_CONN`.
- `CREATE_BUFFER` maps zeroed host memory and registers it with mfcpu's registry (`mfcpu_mem.h`).
  `IMPORT_SURFACE` registers the IOSurface's own memory.
- A buffer's handle and address are therefore the ones mfcs/mfrp bind.
- Applications allocate all their buffers this way (no copies). WindowServer keeps host buffers and
  mirrors them when a pipeline binds them.
- V3D jobs, GPU info and the display selectors fail with `kIOReturnUnsupported`. The board log
  `/private/tmp/malum-rock3a-ws.log` gets one `CPU: V3D user-client request N has no CPU equivalent` line per
  selector. The plug-in keeps its CPU paths for those.
- Without mfcpu (`mfcpu_absent.c`) the connection stays 0, as before.

Darwin build (Linux, with the user's macOS 27.3 SDK extracted from `build/MacOSX.sdk.tgz` into
`build/MacOSX.sdk`; deployment target macOS 15.0):

```bash
python3 scripts/build-rock3a-mesa.py --target darwin --sdk build/MacOSX.sdk
```

```bash
python3 scripts/build-rock3a-llvm-darwin.py --sdk build/MacOSX.sdk
```

```bash
python3 scripts/build-rock3a-mfcpu.py --target darwin --sdk build/MacOSX.sdk
```

- [`build-rock3a-llvm-darwin.py`](../scripts/build-rock3a-llvm-darwin.py) builds static LLVM 23.1.7: Core,
  BitReader, Linker, Target and Passes, with no code generator and no tools. It takes about 15 min on 10
  threads and produces 53 archives (90 MiB). The matching `llvm-tblgen` comes from LLVM's own native step.
- With these in `build/mfcpu/darwin`,
  [`build-rock3a-metal-bundle.py`](../scripts/build-rock3a-metal-bundle.py) links mfcpu instead of
  [`mfcpu_absent.c`](../malum-metal/rock3a/cpu/mfcpu_absent.c). It also links libSystem and libc++ from the
  SDK (`-syslibroot`, `-dead_strip`).
  - After the link it checks that the only load commands are the seven system images plus
    `/usr/lib/libc++.1.dylib`.
  - It prints `AIR_BACKEND=mfcpu`. Without the Darwin build it prints `AIR_BACKEND=absent`.
- Bundle of 2026-12-20: 57 MB, executable SHA-256 `89e5347d…`, CDHashes arm64 `0af8d0b6…`, arm64e
  `79dd4b6c…`.
- All imported libSystem/libc++ symbols are long-standing APIs (deployment target 15.0); the SDK is
  newer than the board's 27.2.1.
- At load time the bundle runs 98 initializers (mostly LLVM's `cl::opt`). It also has
  thread-local variables; the arm64e fixup check covers them.

Board probe ([rock3a_mfcpu_probe.m](../tests/metal/rock3a_mfcpu_probe.m), built with
[`build-rock3a-mfcpu-probe.py`](../scripts/build-rock3a-mfcpu-probe.py)):
- It loads an **uninstalled** bundle with `dlopen` and creates its device on the registered accelerator.
  It never calls Metal's device discovery, so the installed bundle stays out of the process.
- It then loads macOS's own `SkyLightShaders.air64.metallib` and builds three pipelines.
- It draws solid, blended, scissored and textured quads into 256x192 BGRA and compares every pixel with
  a CPU reference.

Board result (2026-12-20, bundle in `/private/tmp/mfcpu-test`, nothing installed):
- Every check passes, all 49,152 pixels match.
- The AIR is translated on the board itself (LLVM bitcode reader → NIR → mfcpu).
- Three pipelines take 140 ms (33/9/13 ms each in `cpu.log`). The command buffer takes 19 ms. The whole
  process takes 0.42 s.
- The log says `CPU: Metal compute and render on the CPU back end (mfcpu, 4 threads)`.

BOOT for the installation:
- Verbose variant (not written): `build/rock3a-boot-mfcpu/BOOT-disk0s1.new.img`, SHA-256 `04d0c708…`.
- Logo variant (verbose off), **written** 2026-12-20: `build/rock3a-boot-logo-mfcpu/BOOT-disk0s1.new.img`,
  SHA-256 `3a23a053…`.
  - It is the installed BOOT (`2473603e…`, backup in `build/rock3a-boot-backup-20261220-mfcpu/`). Only
    `malum_mlog.img` (`d0be50ed…`, packed from a copy of `build/work-rock3a-logo/pack`) and its
    `SHA256SUMS` line were replaced.
- `boot.scr` checks the exact size of `malum_mlog.img` (`0x4e69580`). The trust cache therefore always
  carries exactly two extra bundles (4 CDHashes); one more bundle makes the image 64 bytes larger.

Board installation (2026-12-20, logo BOOT, bundle `89e5347d…`):
- The previous bundle `d9e3ca42…` is in `/var/root/rock3a/MalumRock3aMetal.bundle.v3`.
- The opt-in `/private/var/db/malum-rock3a-ws-metal` exists. `launchctl enable system/com.apple.WindowServer`
  makes WindowServer start at boot.
- Rollback:
  - `launchctl disable system/com.apple.WindowServer; rm /private/var/db/malum-rock3a-ws-metal`;
  - put back the `.v3` bundle;
  - `dd` the BOOT backup.
- After the reboot:
  - the boot arguments have no `-v`;
  - WindowServer, loginwindow and SecurityAgent ran with stable PIDs;
  - SSH came back after about 2.5 min;
  - load was about 100 in the first minutes (PerfPowerServices, analyticsd, softwareupdated).
- mfcpu translated WindowServer's QuartzCore pipelines on the board:
  - blur passes and `glass_background_cr_lph`;
  - `fixed_vert_lph_*`/`fixed_frag_lph_cpf` variants; the largest has 50,253 FS instructions and took 13.5 s;
  - the compute kernel `pectin_generate_mip`.
- **Bug found:** every pass logged `0 fragments`.
  - Cause: mfcpu ran each draw inside `mfrp_draw`. WindowServer's buffers are host memory with GPU
    mirrors, and the plug-in uploads those mirrors only when the pass ends (`rv_ws_air_pass_end`).
  - So the draws read zeroed vertex data and every triangle had zero area.
  - Fixed by recording the draws (see above). The new host test covers this.
- `loginwindow` logs "user can't login because the password is not allowed" for `malum` (no password set).
- What HDMI showed has not been reported yet.

Fix build, **installed** 2026-12-20 (board time 13:02):
- Bundle `39cd2629…`, CDHashes arm64 `a9c77a79…`, arm64e `9fb86020…`. It contains the recorded draws and
  the unified-log mirror.
- BOOT `build/rock3a-boot-logo-mfcpu3/BOOT-disk0s1.new.img`, SHA-256 `fbbdb2d3…`.
  - It is the written logo BOOT with `malum_mlog.img` `1702488d…`, same size.
  - Its trust cache has `d9e3ca42…`'s and the new bundle's CDHashes. `89e5347d…` is dropped (it has the bug).
- Before the install, partition UUID, size and the installed BOOT (`3a23a053…`) were checked again.
  The previous bundle `89e5347d…` is in `/var/root/rock3a/MalumRock3aMetal.bundle.mfcpu1`. BOOT read back
  as `fbbdb2d3…`.
- After the reboot (SSH back after about 2.5 min), the logo bar stopped at about 65 % as before. Then
  a second bar appeared, before WindowServer's screen.
- WindowServer passes now draw: 1920x1080 passes with up to 1,568,160 fragments, each taking 1.2–6.8 s.
  The first passes include translation time.
- SecurityAgent renders RenderBox passes (96x128, 1–8 draws, up to 612,352 fragments, 0.1–2.4 s each).
  These are visible in the unified log as `[malum:cpu]`.
- VTDecoderXPCService also loads the CPU back end.

## Not verified on hardware

These are the assumptions most likely to need fixing on the first boots:

- U-Boot leaves PCIe3x2 trained and powered across `booti` (no device removal that resets the controller).
- BL31 leaves each redistributor awake and Group 1 Non-secure enabled in `GICD_CTLR`, and its PSCI accepts
  `core << 8` targets. The shim never touches Group 0; if BL31 does not set `SCR_EL3.FIQ`, nothing changes.
- AppleARMGICv3 works with a 4-frame redistributor region and the other effects of a non-VMApple GIC-600
  (the code paths reviewed were its CPU-interface init and SGI send).
- The `pl031-rtc` and MSI-frame stand-ins (zeroed RAM) are enough for `bsd_init` and AppleARMGICv3. The physical
  RTC is registered later and only after a successful I2C transaction.
- The RK3568 PCIe port DMA reaches all of `[0x42F04000, 0xEF800000)` with identity addresses.
- Cortex-A55 instruction coverage of the userspace shim (the Pi 5 work was done on A76).
