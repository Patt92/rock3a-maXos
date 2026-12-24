# Radxa ROCK 3A (RK3568) port

> [!WARNING]
> **Experimental port.** It boots and runs on one ROCK 3A (4 GB) in the configuration below. Other boards,
> RAM sizes and firmware are untested. Keep a known-good boot medium and use an SSD with no important data:
> the storage driver can write. The [upstream security limitations](../README.md#security) also apply.

## Status (2026-12-21)

Verified on the board (ROCK 3A, 4 GB, NVMe, U-Boot 2026.04 in SPI flash, macOS 27.2.1 `26B131`). Each item
names its evidence; the dated sections further down are the chronological log behind it. Since 2026-12-22
macOS 27.3.1 `26C91` is the base and 27.3 `26C62` is also validated on the board (user report; the table's
evidence predates it); 27.2.1 stays supported.

| Area | State on hardware | Evidence |
|---|---|---|
| Boot | XNU reaches userspace from NVMe, 4 CPUs, stays up for hours (no watchdog in the live profile). | Runs 7–14 (2026-12-20), daily use since |
| Ethernet | DHCP lease, SSH (root, key only); all deployments go over SSH. | `192.168.255.25` |
| HDMI | 1920x1080, 60 Hz by default, 50 Hz with `rock3a_hdmi_hz=50` (VIC 31). Set up once at boot; no hotplug or EDID. | Monitor (run 8); PiKVM V3 at 50 Hz (2026-12-21) |
| Display service | IOMobileFramebuffer for WindowServer, two-client swaps, RGBA16F desktop converted in the kernel. | Login window on screen, pointer moves |
| Input | USB HID keyboard and mouse on the USB 3 host port; the OTG port in host mode with `rock3a_usb_otg=1`. | 2.4 GHz receiver; PiKVM USB gadget on OTG (2026-12-21) |
| Login | Login window, password entry and login as `malum`. | User reports 2026-12-20/21 |
| Metal | CPU back end (mfcpu) for WindowServer and apps; WindowServer passes on the Mali-G52 when the GPU path is on. | `GPU: … passes on the Mali-G52` lines; framebuffer dumps |
| Mali-G52 | Power-up, MMU, compute and render jobs from WindowServer's own shaders (M1–M10). Since bundle mali36 (compiler given the G52 r1 model) 0 of 2800 WindowServer passes failed on the login screen. | [Mali-G52](#mali-g52-experimental-boot-arg-rock3a_mali1-default-off) |
| Login wallpaper | Full screen after the cached `Wallpaper.png` was created on the board. | PiKVM and framebuffer dump, 2026-12-21 |

Not working or not checked: HDMI hotplug/EDID, USB SuperSpeed,
the black USB 2.0 ports, Wi-Fi, Bluetooth, audio, LEDs, 8 GB boards.

Running configuration (2026-12-21): BOOT `build/rock3a-boot-mali51/BOOT-disk0s1.new.img` (`3b68b653…`, kernel
`build/work-rock3a-gpufault`), Metal bundle `build/rock3a-metal-mali33` (`d7555e21…`), boot arguments
`malum_rock3a=1 rock3a_bootfb=1 rock3a_present=1 rock3a_metal=1 rock3a_mfb=1 rock3a_mali=1 rock3a_hdmi_hz=50
rock3a_usb_otg=1`. The GPU path is on only while `/private/tmp/malum_mali_on` exists (wiped at every boot);
`/private/var/db/malum_mali_off` overrides it.

## What the ROCK 3A build contains

| Component | Implemented path and limits |
|---|---|
| U-Boot / EL2 | A55 affinity, UART2, 24 MHz check, firmware FDT and Group 1 GICv3 timer path. No XNU serial tty. |
| NVMe | Polled PCIe3x2 on a link already trained by U-Boot. Checks power, clocks, reset, endpoint class and BAR0. Not a cold PCIe PHY initializer. |
| Ethernet | [GMAC1](../malum-kext/rock3a/eth_dwmac_rk3568.cpp) in RGMII-ID mode with RTL8211F/VD at address 0. Polled BSD en0 with DHCP and SSH. |
| USB | [DWC3 host](../malum-kext/rock3a/xhci_host_rk3568.cpp) and shared xHCI HID and bulk-only mass storage after root selection; SuperSpeed only when U-Boot left the combphy locked. The OTG controller only with `rock3a_usb_otg=1`. Live port state in `ioreg` (`UsbXhciN*`). No EHCI/OHCI or UASP. |
| HDMI | [VOP2 Smart0 → VP0 → DW-HDMI](../malum-kext/rock3a/display_rk3568.cpp), 1080p60 or 1080p50 (`rock3a_hdmi_hz`). No hotplug, audio or EDID mode selection. |
| Display service | [IOMobileFramebuffer](../malum-kext/rock3a/mfb_rk3568.cpp) (`rock3a_mfb=1`) for WindowServer, with the kernel's RGBA16F conversion. |
| Metal | Plug-in with the [CPU shader back end](#cpu-shader-back-end-mfcpu) and the [Mali-G52 path](#mali-g52-experimental-boot-arg-rock3a_mali1-default-off) (`rock3a_metal=1`, `rock3a_mali=1`). |
| Clock | [HYM8563](../malum-kext/rock3a/rtc_hym8563.cpp) at I2C5 address 0x51 via IORTC. No wake alarms. Invalid battery-backed dates use the existing time floor; this is not accurate wall time. |
| Thermal | [TSADC](../malum-kext/rock3a/tsadc_rk3568.cpp): firmware leaves it off on this board, so the kext sets it up as Linux does and publishes CPU/GPU temperatures (`rock3a_tsadc=0` keeps it off). No hardware over-temperature shutdown (TSHUT is not routed), no throttling or fan control. See [Temperature sensors](#temperature-sensors-tsadc). |
| Halt/restart | The shared halt action requests GMAC and xHCI DMA stop and NVMe normal shutdown. Check logs for timeouts. |

### Background pictures (System Settings > Hintergrundbild)

The pane is an ExtensionKit extension (`Wallpaper.appex`, `com.apple.Wallpaper-Settings.extension`) that asks
`com.apple.wallpaper.agent` for the picture list. With that label disabled in
`/private/var/db/com.apple.xpc.launchd/disabled.501.plist` the agent is not in the gui domain at all, the
extension exits while System Settings hosts it and the pane stays empty ("Extension process
`Hintergrundbild` exited", `com.apple.extensionKit.errorDomain` 15). Observed on 26C91 on 2026-12-23.

`build_nvme_image.py` no longer disables it (`IDLE_AGENTS`). On an image built before that:

```
sudo bash scripts/malum-quiet.sh --undo com.apple.wallpaper.agent --uid 501
```

then log out and in. On the board it is enabled since 2026-12-23 (`"com.apple.wallpaper.agent" => false`).
The agent then reads `/System/Library/Desktop Pictures` (63 `.madesktop` bundles plus HEIC files and their
thumbnails, 500 MB) and downloads aerial videos under
`~/Library/Application Support/com.apple.wallpaper/aerials`. That download (604 MB, and one 4K HEVC decode)
is what keeps the load high for minutes after a login. Its errors in the agent log (`NSCocoaErrorDomain 4099`,
`WallpaperExtensionError 3` on the aerials provider) come with the videos still being fetched; the picture
list does not depend on them.

No Wi-Fi, Bluetooth, onboard audio or LED driver is included in this target.
USB Bluetooth dongles (e.g. CSR `0a12:0001`) stay unused: the shared xHCI driver sets their
configuration but binds no interface. `bluetoothd` (26B131) finds dongles only as `IOUSBHostDevice`
nubs of Apple's USB stack (`bm3_usb`: class 0xE0/0xEF/0xFF, vendor 0x0a12 or 0x0a5c), which this
target does not run, so it stays on the virtual `HIDShim` controller (`kern.hv_vmm_present=1`,
transport PCIe). Its `Server.Coex` "ReTry Timer to ensure WiFi is up" lines every ~11 s come from the
missing Wi-Fi, not from a dongle (same rate over every boot since 08:20, board log 2026-12-20).

## Local driver checks (Linux, no Git or Apple downloads needed)

From the project directory, with Python 3, Clang/Clang++, LLD, llvm-objcopy and llvm-nm:

```bash
bash scripts/check-rock3a.sh
```

This runs board and shared-driver tests, then cross-compiles and links the ROCK 3A and Pi 5 suites
with synthetic KPIs and `-Werror` in temporary directories. It never writes a deployable image.

## Hardware

- ROCK 3A with **4 GB or 8 GB** RAM. XNU gets one contiguous range, `[0x02F04000, 0xEF800000)`
  (about 3.70 GiB), because RK3568 maps MMIO at `0xF0000000..0xFFFFFFFF`. RAM above 4 GiB is unused.
  The top 8 MiB below the hole are reserved for scanout. See [Physical memory layout](#physical-memory-layout). **Do not try on a 2 GB board**: this fixed
  layout would address absent memory. Verify actual RAM and reserved regions in U-Boot before testing.
- An NVMe SSD in the M.2 M-key slot (PCIe 3.0 x2).
- U-Boot (mainline, `rock-3a-rk3568_defconfig`, with TF-A BL31) on microSD, eMMC or SPI flash, with
  PCIe, NVMe, `part uuid` and `fdt` commands. It must boot at EL2.
- Optional: a 3.3 V USB serial adapter on the debug header at **1500000 8N1** (UART2, the U-Boot console).
  Day-to-day work goes over SSH; the RAM boot log covers boots without a network.

## Firmware prerequisites

- Use a single NVMe namespace, BOOT on `nvme 0:1` and APFS on `nvme 0:2`. The U-Boot control FDT
  must identify both `radxa,rock3a` and `rockchip,rk3568`. The kext refuses fixed board MMIO if
  either string is missing. This check is later than the stage-1 copies, not a RAM-size guard.
- Connect the display **before** power-on (1080p60, or 1080p50 with `rock3a_hdmi_hz=50` for capture devices
  such as a PiKVM V1–V3, which stop at 50 Hz). Firmware must leave the display unused, both VOP
  IOMMUs in direct mode, and the HDMI supplies and parent clocks available. A live or incompatible
  pipeline is rejected. The console producer needs a DMA-visible mapping of the reserved memory.
- GMAC1 needs a powered PHY, external 125 MHz and correct I/O voltage. Supply a valid MAC via the
  firmware FDT (`/aliases/ethernet0` or `/ethernet@fe010000`). With no MAC the driver uses a unique
  board serial to derive a local address; with neither it skips registration. There is no automatic
  recovery from a fatal DMA fault.
- Use the dedicated USB 3 host connector for a keyboard, mouse or hub. Start with USB 2 devices.
  SuperSpeed requires an already configured and locked combphy. Do not leave a U-Boot USB stack
  doing DMA at handoff. The OTG port is disabled by default; `rock3a_usb_otg=1` puts it in host mode
  (verified with a PiKVM's USB keyboard/mouse gadget). **Never enable it with a second host connected**,
  because it drives VBUS. The black EHCI/OHCI ports are outside this driver.
- With `--extra-args`, keep `malum_rock3a=1` in the string. For isolation, the switches
  `rock3a_hdmi=0`, `malum_eth=0`, `malum_eth_phyreset=0` and `rock3a_usb=0` are documented in the
  [driver table](../malum-kext/README.md). These are XNU arguments, not U-Boot `bootargs`.

## Build

See [ROCK3A-INSTALL.md](../ROCK3A-INSTALL.md) for the current profile wizard, preflight,
read-only log collection and known Mac image limitations. The historical steps below describe
individual experiments, not a verified installation procedure for a fresh checkout.

Current BOOT layout (2026-12-21), produced by `./rock3a-image boot`: one flat FAT32 partition with
`rock-boot.img` (kernel image), `boot.scr`/`boot.cmd` rendered from the only boot script,
[`config/rock3a-boot.cmd`](../config/rock3a-boot.cmd) (the script the board runs; formerly
`rock3a-malum.cmd`), the board DTB `rk3568-rock-3a.dtb` from `downloads/` (in Git, see
[THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md)), `MLOGLAYOUT.JSON`, `INFO.TXT`, `SHA256SUMS`, and for a
logged run `R3ID.TXT` with an empty `R3LOG/`. A fresh checkout needs only the IPSW in `downloads/`; the
public SSH keys and the DTB are committed. The Armbian, probe, trace and power-test scripts are gone; boards
installed before this change keep their `malum_*.img` names until their BOOT is rewritten.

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
| `boot.scr` / `boot.cmd` | `config/rock3a-malum.cmd` (now `config/rock3a-boot.cmd`) rendered with the real file sizes; byte-identical to `mkimage -A arm64 -O linux -T script -C none -n boot.scr` |
| `rk3568-rock-3a.dtb` | Armbian 26.11.3 ROCK 3A DTB, 125,536 bytes, the tree the running Debian 6.18.65 kernel used |
| `R3ID.TXT`, `INFO.TXT`, `SHA256SUMS` | 32-byte token (hex `20`) for optional U-Boot checkpoints, notes, digests |

`boot.scr` loads the image at `0x10080000` and the firmware DTB at `0x01000000` (stage 1 only
records an FDT that ends below `0x02000000`), sets `root=PARTUUID=` from partition 2 and calls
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

## Temperature sensors (TSADC)

The firmware on this board leaves the RK3568 TSADC off. Before 2026-12-22 the read-only driver therefore
reported `temp-`. [tsadc_rk3568.hpp](../malum-kext/rock3a/tsadc_rk3568.hpp) now sets it up in the order of
Linux 6.18 `rockchip_thermal.c` (`rk3568_tsadc_data`, `rk_tsadcv7_initialize`):

1. Clocks: `clk_tsadc_tsen` = gpll_100m / 6 and `clk_tsadc` = tsen / 24, about 16.5 MHz and 687 kHz. These
   are the rates that Linux and U-Boot derive from the DT's 17 MHz / 700 kHz. The kext refuses with no write
   at all unless GPLL is in normal mode, locked and powered, and gpll_100m is ungated.
2. Ungates `pclk_tsadc`, `clk_tsadc_tsen` and `clk_tsadc`, then holds the three TSADC resets for 15 µs.
3. Sets controller timing (2.5 ms auto period, debounce 4) and the GRF analog enable, with the TRM's waits
   of at least 10 µs and 90 µs.
4. Enables the sources of channel 0 (CPU) and channel 1 (GPU), waits 5 ms, then starts auto mode with
   Q_SEL. The code table is Linux's `rk3568_code_table`, -40 to 125 °C. The 5 ms are not in the TRM or in
   Linux's code; see the board results below.

The kext then waits up to 50 ms for a conversion. A first reading outside -20…105 °C stops the sensor
instead of publishing it, because that points to a wrong clock or analog setup. Results go to the kernel
log as `[ROCK3A-TSADC] Malum setup: CPU … mC, GPU … mC`, and to the platform service as
`Rock3aCpuMilliC`/`Rock3aGpuMilliC` with `Rock3aCpuTempValid`/`Rock3aGpuTempValid`, refreshed every 2 s.
To read them: `ioreg -l -w0 | grep "Rock3aTsadc\|MilliC\|TempValid"`.

The boot's kernel log lines are not readable later (they have left `dmesg` within minutes and do not reach
the unified log), so the outcome is a property too: `Rock3aTsadcState` is 0 running, 1 off by boot
argument, 2 gpll_100m not running, 3 no conversion within 50 ms, 4 implausible first reading, 5 reader
thread not started. Next to it: `Rock3aTsadcClksel51`, `Gate26`, `Softrst24`, `Softrst29`, `GrfCon` as read
at that moment and `Rock3aTsadcAutoCon`, `Data0`, `Data1` (raw, refreshed with the temperatures).

**Deliberately not enabled:** TSHUT. `INT_EN` stays 0, so the 95 °C comparator is set but routed neither to
the PMIC GPIO (`hw-tshut-mode = 1` in the ROCK 3A DTS) nor to the CRU. There is no hardware
over-temperature shutdown. There was none before either, since firmware leaves the TSADC off. There is no
throttling and no fan control.

Decision (user, 2026-12-22): TSHUT is not part of the default build; the sensors only report. A wrongly
routed or mis-set TSHUT resets the board at every boot, and with no UART only a rescue from the Mac gets
it back. Whoever adds it must keep it off by default behind its own boot argument. It needs the
`tsadc_shutorg` pin mux (GPIO mode to the RK809) or CRU mode, and a check that the first reading is well
below the threshold. Watch the temperature yourself under sustained load (see the board results below).

Host test: `tests/rock3a_board_driver.cpp` `tsadc_setup` checks:
- the exact write sequence and the waits, including the 5 ms before auto mode;
- that every CRU/GRF write is hi-word masked to TSADC fields;
- that `INT_EN` is never set;
- that a clock source that is off leads to no write at all;
- the readings after setup.

**Board results (2026-12-22, macOS 27.3.1, one-shot A/B boots of the kernel with only this change):**

- The setup as first written (the two `AUTO_CON` writes of step 4 back to back, as in Linux's code) gave
  `temp-` on three boots in a row: auto mode ran (`AUTO_CON` = `0x10033`, bit 16), both `DATA` registers
  stayed 0 for as long as it ran (checked for two minutes). Clocks, gates, resets and the GRF bits read back
  as written; RK809 LDO7 (`vcca_1v8`) was on at 1.8 V. A warm reboot resets CRU, GRF and TSADC, so every
  boot starts from the same state.
- Counted in the kernel at boot, each try from a switched-off sensor (auto mode off, GRF analog bits
  cleared, resets held, clocks gated for 10 to 28 ms):

  | Variant | Tries without a conversion within 50 ms |
  |---|---|
  | As first written | 29 of 40, 9 of 30 |
  | 1 ms after the clock select and ungate | 10 of 30 |
  | 1 ms reset pulse | 14 of 30 |
  | 1 ms after the reset release | 12 of 30 |
  | 5 ms between the source enables and auto mode | 0 of 30 |
  | All four waits | 0 of 40, 0 of 30 |
  | `bring_up` as it is now | 0 of 200 |

  A try that works has both values within 1 ms. A try that failed did not recover by switching auto mode
  off and on (0 of 29); a controller reset with the analog part left on recovered 10 of them.
- With the 5 ms wait the driver reports `temp+`, `Rock3aTsadcState` 0 and both values valid on every boot
  since (three boots). The values follow the load: 83 to 87.5 °C (CPU) while WindowServer builds the login
  window on the CPU after a boot (load 80 to 110), 77 to 80 °C at the login window with the Mali path on
  (WindowServer at about 75 % of one core), the GPU sensor 1 to 3 °C below the CPU sensor. Debian on the
  same board read 58 to 62 °C when idle (2026-12-19).

The kernel with this driver is `rock-boot.img` on the board's BOOT since 2026-12-22 (written without a
reboot; the same kernel was running as the one-shot test). A boot from that BOOT image has not been tried.

**Not verified:** the accuracy of the values (no second thermometer), the cause inside the TSADC, behaviour
after a cold power-on (all tests were warm reboots), and the cooling of this board: 87.5 °C is 7.5 °C below
Linux's shutdown threshold, and this kernel has neither a shutdown nor throttling.

## CPU clock and thermal levels

Firmware leaves ARMCLK at 816 MHz (814 MHz measured with a dependent-add loop) and macOS has no cpufreq driver
for this SoC. The kext (`malum-kext/rock3a/cpufreq_rk3568.{hpp,cpp}`) changes it the way Linux does:

- **Clock:** through the firmware's SCMI clock protocol (`<&scmi_clk 0>`, `arm,scmi-smc` 0x82000010, channel at
  0x10f000, outside XNU's RAM). EL2 traps SMC, so the kext asks EL2 with HVC `0x7777000A`
  (`malum-xlate/rock3a_scmi.h`, `malum_el2.c`); TF-A switches the PLL and the core dividers. The firmware takes
  only its own rates (1104, 1416, 1608, 1800, 1992 MHz; it refused 1333) and makes the faster ones with its
  voltage-tracking oscillator: asked for 1992 MHz at 1.15 V it ran at 1814 MHz measured, for 1416 MHz at 1.025 V
  at 1481 MHz.
- **Voltage:** vdd_cpu is a TCS4525 on I2C0 (address 0x1c, VSEL0 0x11, 600 mV + 6.25 mV steps, DT maximum
  1.150 V), set to the board DTB's voltage for each level. Going faster sets the voltage first, going slower the
  clock first; the voltage is lowered only after the read-back rate confirms the slower clock.
- **Levels** (temperature monitor, every 2 s, one level per reading): 1992 MHz (down at 75 °C), 1608 MHz (down
  at 83 °C, up to 1992 at 65 °C), 1416 MHz (down at 89 °C, up at 75 °C), 1104 MHz (up at 83 °C). Boot starts
  at 1416 MHz. `rock3a_cpu_mhz` caps the levels (`816` leaves the boot rate). A refused faster level is not
  tried again; a refused 1104 MHz falls to 816 MHz.
- **Heat:** without a heatsink the board idled near 80 °C at 816 MHz, and all four cores at 1416 MHz went from
  87 °C to 95.6 °C (DT critical: 95 °C). The TSADC's hardware shutdown is not routed
  ([Temperature sensors](#temperature-sensors-tsadc)), so the levels are the only limit. With cooling
  (2026-12-24): 62.8 °C idle at the top level; a three-minute four-core load stepped down to 1608 MHz at 75 °C
  and held 74.4 °C.
- Changes were tried as one-shot A/B boots (the A/B script checks each kernel against its own size, since the
  EL2 change made the kernel 448 bytes larger) and then made the default.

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

## Physical memory layout

`board_rock3a.py` is authoritative; `rock3a_layout.h`, `rock3a_mlog.h`, `config/rock3a-boot.cmd` and the
kext's `kXnuDramBase` follow it (`tests/test_rock3a.py` checks them). XNU addresses kernel memory as
`VIRT_BASE + (PA - PHYS_BASE)`. The ROCK 3A moves `PHYS_BASE` and every kernel-side address of the Pi 5
layout down by 1 GiB and keeps `VIRT_BASE = 0xfffffe0006F04000`, so no translated kernel address changes.
1 GiB is a multiple of the 32 MiB L2 block, so VA and PA stay congruent for block mappings.

| Range | Use |
|---|---|
| `0x00000000..0x00200000` | TF-A BL31 (`0x40000..`, rkbin v1.44) and SCMI shmem (`0x10f000`); mainline U-Boot starts DRAM at 2 MiB. No OP-TEE. |
| `0x01000000` (≤ 1 MiB) | Firmware FDT (`malum_fdt`), read by the kext after XNU is up |
| `0x01800000..0x01841000` | RAM boot log (MLOG) |
| `0x02000000..0x02020000` | Scratch: `pl031-rtc` and MSI-frame stand-ins (`/arm-io` `ranges` start here) |
| `0x0206f000..0x0207f000` | EL2 stacks, 16 KiB per CPU |
| `0x02080000` | EL2 stub (linked there through `--defsym=MALUM_EL2_BASE`) |
| `0x02F04000` | `PHYS_BASE`, TrustCache; XNU RAM starts here |
| `0x03004000` | Kernelcache (VA `0xfffffe0007004000`) |
| `0x08200000`, `0x08280000` | DeviceTree, boot_args |
| `0x08300000..0x08320000` | Panic region (`/pram`), below topOfKernelData |
| `0x10080000` | Packed image from U-Boot; stage 1 copies downwards, XNU reuses it |
| `0xEF800000..0xF0000000` | Scanout (8 MiB), outside XNU RAM |

Before the shift (up to 2026-12-22) XNU had `[0x42F04000, 0xEF800000)`, 2.70 GiB, and the old
addresses (EL2 `0x40080000`, MLOG `0x30000000`, FDT `0x0a000000`) appear in the run notes below.
A logged run saves MLOG, the panic region and XNU's message buffer after a warm reset, so they must
avoid what SPL and U-Boot write on restart (`board_rock3a.UBOOT_RESET_RAM`: their FIT staging,
text, script address, stacks, malloc and BSS).

On hardware (27.3, 2026-12-22): `hw.memsize` 3 968 843 776 (3.70 GB) instead of 2 895 101 952, firmware
FDT found at `0x01000000`, Ethernet, NVMe root and WindowServer up. The first run (RAM1) lost the SSD after
about 20 minutes (`apfs_vnop_read` error 22, NVMe offline; the driver messages had rolled out of the
buffer). The one-shot A/B rerun (RAM1AB, below) ran 15 minutes, 11 of them under a `tar` read load, with no
NVMe error before the watchdog brought the old kernel back. RAM1 has been the board's BOOT since 08:55:
30 minutes checked every 30 s, 2.42 GB read by `tar`, same boot throughout, no NVMe, APFS or watchdog
messages. The cause of the first failure is still open, and runs longer than 30 minutes and idle sleep
are not covered yet.

## Boot contract

1. U-Boot must discover the SSD before it can read `boot.scr` from it. The base script loads
   `malum_rock3a.img` at `0x10080000` and copies its control DT to `0x01000000`. The alternative
   Armbian profile loads the external DTB there instead (Fix 1 uses `R3FIX1.IMG` at the same image
   address). Both use `fdt_high=0xffffffffffffffff` and `booti` with x0 = FDT, entering at EL2.
2. Stage 1 logs on UART2, zeroes the RTC/MSI scratch and reserved scanout regions, copies the
   EL2 stub, TrustCache, DeviceTree, boot_args and kernelcache to the ROCK 3A layout, records the FDT in
   `/chosen/firmware-fdt` (only if it ends below `0x02000000`) and jumps to EL2 at `0x02080000`.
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

## Risky boot changes: one-shot A/B boot

Use this for any BOOT change that may hang the board or lose the SSD later in the run (memory layout,
NVMe/PCIe, EL2, early kext code). A kernel that fails after userspace is up can leave no working tool
on the board (2026-12-22: RAM1 lost the NVMe after about 20 minutes; `dd`, `reboot` and `diskutil`
could no longer load), and then only a rescue from the Mac helps. The A/B boot avoids that:

- **BOOT keeps the known-good set.** `rock-boot.img` and its DTB stay the default. The candidate
  goes next to it as `RAMTEST.IMG` with an armed marker `RAMTEST.TXT` (32 bytes).
- **The marker is consumed before the test boots.** `boot.scr` boots the candidate only if the
  marker is 32 bytes, it could `fatwrite` the marker to 16 bytes and reading it back gives 16. Any
  later reset (hang, watchdog, power cut) therefore starts the known-good kernel. At most one test
  boot per armed marker.
- **Every other case is the normal boot:** marker missing or consumed, write failed or did not
  stick, candidate missing or of the wrong size. Per-kernel settings that differ (here `malum_fdt`,
  `0x01000000` vs `0x0a000000`) are chosen in the same branch as the kernel.
- **Watchdog only on the test path.** `boot.scr` arms the `snps,dw-wdt` (`0xFE600000`, TOP 15,
  interrupt then reset, about 3 minutes); the candidate is built with `rock3a_wdt_keep_min=N`, so the
  kext feeds it for N minutes without touching the disk. A hang or a dead SSD resets the board within
  N + 3 minutes, and it comes back on the known-good kernel by itself.
- **Simulate the script before writing it.** Bash stand-ins for `load`, `fatwrite`, `setenv`,
  `booti` and `mw.l` run the rendered `boot.cmd` for each case above (7 cases for RAM1AB). The real
  boot then only has to confirm what the simulation showed.
- **Write and observe from the host.** Write BOOT only if its SHA-256 is the expected known-good
  image, read it back, reboot. Identify the running kernel by a value that differs between the two
  (`hw.memsize` for the RAM test), copy `dmesg` every 5 seconds to the host (the board's ring buffer
  rolls over and may be unreadable after a failure), and start a load phase (a `tar` read over
  `/System/Library/Frameworks` and `/usr/share`) after a quiet phase, so spontaneous and load-triggered
  failures can be told apart.
- **Cut the power after a test that ended in a watchdog reset.** The `snps,dw-wdt` stays enabled across its
  own reset and software cannot switch it off; only a power cut clears it. After RAM1AB the normal kernel's
  kext found it enabled, fed it for its keep-alive time and then let it expire, so the board reset again
  every few minutes until the power was cut (2026-12-22 02:08; 20 minutes without a reset afterwards).
  Diagnostic boots never showed this because U-Boot powers the board off after saving the logs.
- **Keep a rescue package anyway** for a broken known-good path; it must accept the A/B BOOT as a
  known state. After the test the A/B BOOT can stay: with the marker consumed it boots exactly like
  the known-good set.

RAM1AB used it: 15 minutes on the candidate, automatic return, no Mac rescue.

Costs: one extra reboot, about N + 5 minutes of board time, and the SSD's BOOT partition must have
room for a second kernel (about 80 MiB). The reference set for RAM1AB (rendered `boot.cmd`,
simulation, host monitor) was built in `build/rock3a-ram1ab/` (`boot.cmd.rendered`, `sim.sh`,
`run.sh`; local, not in Git).

## RAM boot log (no UART)

With the 32-byte `R3ID.TXT` token, `config/rock3a-malum.cmd` keeps a boot log in RAM and gets it
back after a reset, without a serial cable (`malum-xlate/rock3a_mlog.h`):

- Before `booti` U-Boot clears `0x01800000..0x01841000`, writes a stamp at `+0x10` and arms the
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
  Before a logged reset EL2 cleans the kernelcache (`0x03004000`) up to the boot_args page to PoC.
- Run 4 (2026-12-20): the msgbuf is complete. `cpu_start()` runs for CPUs 0, 1 and 2, then
  `DebuggerXCallEnter: cpu_signal failed` (ret 5), `ApplePSCI` reports the unhandled
  `PE_halt_restart` type 7 (`kPEPanicBegin`) and then `system reset`: a panic, which now restarts.
  Its text was not recorded, because arm64 XNU has no static panic buffer.
- Panic region: `board_rock3a.patch_devicetree` sets the stock empty `/pram` `reg` to
  `0x08300000`/`0x20000` (`0x48300000` before the layout shift) and `/chosen` `embedded-panic-log-size`. U-Boot saves it as `PANIC.BIN`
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
- The Pi [accelerator](../old/malum-kext/malum_v3d_service.cpp) publishes the plug-in name and device class.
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
[malum_v3d_service.cpp](../old/malum-kext/malum_v3d_service.cpp)) needs three parts:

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
- **Second pointer next to the real one (2026-12-22/23, bundle mali54, Mali path on):**
  - Observed in the user session over the PiKVM (old kernel `019b45ef…`): a second, narrower pointer
    exactly 116 px to the right of the real one. It moved with the pointer, at five positions. The
    user also saw it more often during the busy cursor, sometimes three pointers.
  - The pointer is a 128×128 BGRA IOSurface; the kernel blends it into the frame (`Composer`).
    Near the right edge WindowServer clamps the destination to x = 1792 and draws the arrow at
    columns 101–127 of the surface instead of 2–16 (pointer diagnostic, see below). The ghost is
    an arrow from such an edge frame that the kernel still read after WindowServer had redrawn
    the surface.
  - Observed with a diagnostic kernel that read the pointer through the old, uncached default
    mapping and published each pointer surface as a platform property: two fresh pointer surfaces
    right after the WindowServer start contained memory from an earlier owner in rows the arrow
    does not cover (strings such as `com.apple.menubar-statusItem…`, RGBA16F rows).
  - Cause (inference, consistent with both observations, not isolated directly): the pointer was
    the only client surface the kernel read uncached. The A55 caches do not snoop uncached reads,
    so lines still dirty in a CPU cache (the client's writes, or the kernel's zero fill of fresh
    pages) were invisible, and the read returned older RAM contents.
  - Fix (`present_rk3568.cpp` `Source::map`, `map_options`): pointer surfaces of a client are read
    like the desktop, through a read-only write-back alias that is cleaned and invalidated first
    (64 KiB per pointer update). Host check in `rock3a_present_driver.cpp`.
  - Board check, diagnostic kernel `a9e8e21d…` (fix plus a comparison of the uncached read, the
    alias before the clean and the result), user session 00:14–00:25: about 1100 pointer updates,
    edge round trips and the busy cursor (System Settings stopped with `kill -STOP`). No second
    pointer in the KVM picture. All comparisons were identical. That is expected: the first clean
    of a surface already brings the RAM up to date, so the comparison cannot show the state before
    the fix.
  - The kernel without diagnostics (`d9835109…`, trust cache switched to bundle mali55: `f08b0b97…`) booted
    as one-shot on 2026-12-23 01:04; in the user session afterwards an edge round trip again showed one
    pointer. Since 01:35 it is `rock-boot.img` on BOOT (`7d8bbb52…`, standard boot scripts, no A/B files),
    written without a reboot; a boot from that BOOT is not tested yet.
  - Not verified: whether the ghost also stays away over hours.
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
[ROCK3A-M27] Flushing caches & jumping to Pure-EL1 EL2 Stub @ 0x2080000...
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
`hdmi+` indicates hardware frame and PHY lock, not that the monitor displayed them. `temp+` means a
plausible first reading from both sensors ([Temperature sensors](#temperature-sensors-tsadc)). When monitoring is active, read `Rock3aCpuMilliC` and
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
- Later the same day (load 300–400):
  - the password "test" logged `malum` in, and Setup Assistant appeared;
  - 1080p passes with 2,082,496 fragments took 10–12 s;
  - the screen froze, and moving the mouse turned it black with a second pointer.

Board settings, 2026-12-20:
- For `malum`: `com.apple.universalaccess reduceTransparency=1 reduceMotion=1`.
- Screen saver `idleTime 0` (`-currentHost`) and `pmset -a displaysleep 0 sleep 0`.
- Backup: `/var/root/rock3a/prefs-backup-20261220`. They take effect after the next login.

Faster ALU build, **installed** 2026-12-20 (board time 14:02):
- `mfcpu_alu.c` runs the 8- and 16-bit ops and `flrp` that the board's shaders use natively, instead of
  through NIR's constant evaluator.
- `mfcpu_alu_census` lists which ops still go through the evaluator (survey `EVAL` lines). Only 8-bit
  `ineg`, `unpack_32_2x16` and `bitfield_reverse` are left.
- `tests/mfcpu/alu_equiv_test.c` checks 64 op cases bit for bit against NIR's evaluator. Float→int is
  compared only inside the destination range, because NIR leaves it undefined and mfcpu saturates like Metal.
- The test found a bug in the evaluator fallback: it took the bit size from the last unsized source. Now it
  takes the first source whose type has no size, which was wrong for 8/16-bit shifts before.
- The raster setup computes `1/area` once per triangle.
- Bundle `4c427b77…`, CDHashes arm64 `0bb2c587…`, arm64e `4827f436…`.
- BOOT `build/rock3a-boot-logo-mfcpu4/BOOT-disk0s1.new.img`, SHA-256 `8a0b54b7…`.
  - It is `fbbdb2d3…` with `malum_mlog.img` `2538a834…`, same size `0x4e69580`.
  - Trust cache: `d9e3ca42…`'s CDHashes (`bbfb5f59…`/`af6b44e5…`) and the new bundle's. `39cd2629…` is dropped.
  - Rollback: write `fbbdb2d3…` and put `39cd2629…` back (`/var/root/rock3a/MalumRock3aMetal.bundle.mfcpu2`).
- Before writing, partition UUID, size, BOOT (`fbbdb2d3…`) and bundle (`39cd2629…`) were checked; BOOT read
  back as `8a0b54b7…`.
- First board numbers after the reboot (login screen, load about 60):
  - `SimpleVertex`/`InPlaceSover` over 1920x1080 (2,082,240 fragments): 0.82–0.90 s per pass;
  - 3-draw passes with 6,246,720 fragments: 14.5–22.8 s.
  - These are other shaders than the 10–12 s passes measured before, so they are no before/after comparison.

## Mali-G52 (experimental, boot-arg `rock3a_mali=1`, default off)

Overview of the design, current state and tools: [GPU.md](GPU.md). This section is the bring-up log.

**Current state (2026-12-21):**
- M1–M10 reached on the board. WindowServer's render passes run on the GPU when `/private/tmp/malum_mali_on`
  exists; anything the GPU cannot take or that fails is drawn on the CPU with the reason in
  `/private/tmp/malum-rock3a-cpu.log`.
- GPU programs of WindowServer's pipelines compile on a background thread. Shaders above 10 000 NIR
  instructions (QuartzCore's `fixed_vert_lph_gen` uber shader) stay on the CPU.
- Fixed (bundle mali36, BOOT mali53): the 0x5b/0x51 failures of the `glass_background_cr_lph` and
  `fixed_frag_lph_cpf` passes. Mesa's compiler was given no GPU model, so it assumed arch v7.0 and emitted
  `CLPER_OLD` for cross-lane operations (derivatives), which the G52 r1 (GPU_ID 0x74021000, v7.4) rejects.
  `mfmali_gpu_model()` now passes `pan_get_model(0x74021000)` to every compile, blend shaders included.
  Afterwards: 2800 GPU passes, 0 failures, picture correct (framebuffer dump). Details in the M10f notes.
- Diagnostics: letters in `/private/tmp/malum_mali_knobs` (`mfmali_dev.h`), pass dumps
  `/private/tmp/mfmali-fail-N.bin` (with each draw's buffers), framebuffer dumps via `touch
  /private/tmp/malum_shot` (`scripts/rock3a-shot-to-png.py`).

The milestones below are the log of how this was reached, starting with M1.

[`gpu_mali_rk3568.hpp`](../malum-kext/rock3a/gpu_mali_rk3568.hpp) and `gpu_mali_rk3568.cpp`. Milestone M1:
power and identify the GPU, nothing is submitted yet. Sources: Linux panfrost (`panfrost_regs.h`,
`panfrost_gpu.c`, `panfrost_features.h`), `pm-domains.c` (`DOMAIN_RK3568("gpu", BIT(0), BIT(1))`) and
`clk-rk3568.c`. Order:
1. Refuse when `CLKSEL_CON(6)` bit 11 selects the PVTPLL (its oscillator is not checked). Rates, muxes and
   `vdd_gpu` stay as BL31/U-Boot set them; the "gpu" clock is BL31's SCMI clock.
2. Ungate `clk_gpu_src`/`clk_gpu` (`CLKGATE_CON(2)` bits 0, 3) and release `SRST_GPU`/`A_GPU_NIU`/`P_GPU_NIU`
   (`SOFTRST_CON(2)` bits 0–2); refuse if they do not read back.
3. Power PD_GPU with the shared `power_on_domain` (the PD_VO code, now parametrised).
4. Only then read `GPU_ID`; refuse anything but a G52 (`(id >> 16) & 0xf00f == 0x7002`).
5. Soft reset (hard reset as fallback), the G52 JM quirk (IDVS group size), then L2, shader and tiler
   power-on with 10–20 ms polls. Interrupts stay masked; the ROCK has no GIC SPI path yet.
6. Log `[ROCK3A-MALI]` with the feature registers; publish `Rock3aMaliGpuId`, `Rock3aMaliShaderPresent`,
   `Rock3aMaliPowered` on the platform expert.

Host test: `tests/rock3a_gpu_driver.cpp` (`test_rock3a.test_mali_bring_up`) models CRU, PMU and GPU: the ready
path, no GPU access before clock/reset/domain are confirmed, a non-G52 ID, soft-reset fallback and timeout,
a shader power timeout, and an already-on domain.

Build: kext `build/work-rock3a-mali1/` (only the Mali files changed since the logo kext), BOOT
`build/rock3a-boot-mali1/BOOT-disk0s1.new.img` `91795b21…` = `8a0b54b7…` with `malum_mlog.img` `4a82b6a8…`
and `rock3a_mali=1`. Rollback: write `8a0b54b7…` (`build/rock3a-boot-logo-mfcpu4/`).

**Written** 2026-12-20 (board time 14:24) after checking UUID, size and the current BOOT (`8a0b54b7…`);
read back `91795b21…`. Result after the reboot (SSH after about 2.5 min):
- Boot arguments include `rock3a_mali=1`; the boot did not hang.
- Platform expert: `Rock3aMaliGpuId = 0x74021000` (Mali-G52, revision r1p0), `Rock3aMaliShaderPresent = 1`,
  `Rock3aMaliPowered = Yes`. So clocks, PD_GPU, reset and L2/shader/tiler power-on all completed.
- WindowServer, loginwindow and SecurityAgent run; mfcpu still renders (`CPU:` lines). No new crash report.
- The `[ROCK3A-MALI]` feature-register line is in the kext log ring (MLOG), which is only saved after a
  reset; it has not been read yet. `temp-` is unchanged from before.
- Nothing runs on the GPU yet. Next: MMU address space and a WRITE_VALUE job (M2).

### M2: GPU MMU and a WRITE_VALUE job

[`gpu_mali_job_rk3568.hpp`](../malum-kext/rock3a/gpu_mali_job_rk3568.hpp), run once after M1 when M1 succeeded.
- Memory: 5 contiguous uncached pages from `UncachedDmaRegion` (below 4 GiB, checked): page tables for levels
  0–3 and one data page.
- Page tables in Linux's `ARM_MALI_LPAE` format, which panfrost uses on the RK3568 (no forced AArch64 tables):
  always 4 levels, table entries type 3, leaves type 1, read/write in bits 6–7, outer-shareable, attribute
  index 0. `TRANSTAB` = level-0 table | READ_INNER | ADRMODE_TABLE, `MEMATTR` 0x888d88, `TRANSCFG` legacy.
- AS0 is programmed as `panfrost_mmu_enable` does: lock the whole space, `FLUSH_MEM`, write the registers,
  `UPDATE`, each command after `AS_ACTIVE` clears (100 ms bound).
- GPU VA 0x01000000 maps the data page. It holds a v7 "Write Value Job" (Mesa `genxml/v7.xml`: header,
  type 2, index 1, payload at +32: address VA+0x100, "Immediate 32", value 0x4d414c49).
- Job slot 1, `JS_CONFIG` = AS0, priority 8, cache clean+invalidate at start and end, no flush reduction.
  Interrupts stay masked; `JOB_INT_RAWSTAT` is polled for 100 ms. On a timeout the slot gets `HARD_STOP`.
- Pass = the value is in memory and the GPU wrote exception code `DONE` (0x01) back into the job header.
- Afterwards AS0 is set to `UNMAPPED` and the pages are freed, unless the slot could not be stopped.
- Log: `[ROCK3A-MALI] M2 …` with JS/MMU status and fault address; property `Rock3aMaliWriteValue`
  (and `Rock3aMaliMmuFeatures`). The boot line reports `mali+` only when M2 passed.

Host test `tests/rock3a_gpu_job_driver.cpp` (`test_rock3a.test_mali_write_value_job`): a model walks the page
tables as the MMU does and runs the job; also MMU write faults, a wrong value type, timeout with hard stop,
a busy slot, a stuck AS and the final unmapping. Changing the leaf type to 3 or pointing a table entry at the
wrong page makes it fail.

Build: kext `build/work-rock3a-mali2/` (of the 25 objects only `gpu_mali_rk3568.o` differs from M1), BOOT
`build/rock3a-boot-mali2/BOOT-disk0s1.new.img` `836afa89…` = `91795b21…` with `malum_mlog.img` `bbfa6490…`.

Written 2026-12-20 23:43. **Result: crash.** The operator saw the present test pattern, the Apple logo for a
moment, then a restart; boot.scr then saved `/R3LOG` and switched the board off. Cause not yet known.
Rescue package `build/ROCK3A-Rettung-M2/` (`.tar.gz` `d8d2ac41…`): on the Mac `python3 rettung.py` checks
that BOOT holds the M2 files, copies `/R3LOG` to `LOGS-<time>` (decoded by `reader.py`), then after `JA` writes
the M1 BOOT `91795b21…` and reads it back. Do not write M2 again before the logs are read.

Restored to M1 on the Mac; `/R3LOG` was empty because logging was not armed: `R3ID.TXT` held the 20-byte ID
`ROCK3A-MALUM-26B131`, while `boot.scr` only logs with the 32-byte token `ROCK3A-MALUM-26B131-BOOT-V2-LOG`.

M2b: `job::run` now calls a step callback before each hardware stage, and the kext logs `[ROCK3A-MALI] M2 step: …`
into the MLOG ring, so a crash log shows the last stage reached. BOOT `build/rock3a-boot-mali3/BOOT-disk0s1.new.img`
`1e6d0683…` = M1 + `malum_mlog.img` `b77a84b8…` (without `rock3a_present_test`) + armed `R3ID.TXT`.
Staged on the board in `/private/tmp/malum-mali3`. Rescue package `build/ROCK3A-Rettung-M2b/`.

Written 2026-12-21 00:01, **crash again**, logs `build/mlog-runs/LOGS-20261221-000441`. All saved RAM regions
(MLOG including the U-Boot stamp, panic region, message buffer) hold decayed bit patterns of former text,
although `U7RAMOK` was written. That points to a hard power or PMIC reset rather than a panic or watchdog
reset; the step markers were lost with the RAM. Board restored to M1 on the Mac.

### M2 on demand

At boot only M1 runs. When it passes, the kext registers `MalumRock3aMali`
([`gpu_mali_client_rk3568.cpp`](../malum-kext/rock3a/gpu_mali_client_rk3568.cpp), root only, scalar selectors:
0 status, 1 next stage, 2 lower the GPU clock). The stages in
[`gpu_mali_steps_rk3568.hpp`](../malum-kext/rock3a/gpu_mali_steps_rk3568.hpp): 1 allocate and build, 2 mask
interrupts and map AS0, 3 submit and poll, 4 unmap AS0, 5 free the pages (pages stay held while a slot did
not stop).
Selector 2 sets the `clk_gpu_src` divider to 16 and leaves parent, pre mux and `vdd_gpu` alone.

Board tool [`rock3a-mali.c`](../malum-kext/tools/rock3a-mali.c), built with
`python3 scripts/build-rock3a-mali-tool.py --out <dir>/rock3a-mali`: `rock3a-mali status|step|slow`. It prints
each stage before calling it, so a hard reset in a stage still leaves the stage in the SSH output. A crash
in a stage reboots into the same image, which only runs M1; with `R3ID.TXT` unarmed no Mac rescue is needed.

BOOT `build/rock3a-boot-mali4/BOOT-disk0s1.new.img` `2e55af01…` = M1 + `malum_mlog.img` (only the two Mali
objects differ from M2b; boot arguments without `rock3a_present_test`), log unarmed. Staged with the tool in
`/private/tmp/malum-mali4` on the board. The tool ran there under M1 and reported the service absent.

Written 2026-12-21 00:19, boot fine: `MalumRock3aMali` registered, `Rock3aMaliClkselCon6` = 0x4191 (parent 2,
divider 2). Run with the tool from `/var/root/malum-mali` (`/private/tmp` is cleared at boot):
`slow` → 0x419f (divider 16); stage 1 ok (pages 0x4f87c000); stage 2 ok; stage 3 **ok: the GPU wrote
0x4d414c49 and DONE (exception 0x01), MMU_RAWSTAT 0, no AS0 fault**; the board stayed up. The following call
(old combined stage 4: unmap AS0 + free the pages) printed nothing and the board restarted by itself.
So the job works at divider 16 and the reset comes from the cleanup; the two boot crashes ran the same
cleanup right after the job. Stage 4 is now split into unmap (4) and free (5).

Split run (BOOT mali5): stages 1–4 fine, at divider 16 and at the original divider 2, so the clock was never
the cause; stage 5 (free) reset the board. `UncachedDmaRegion::release()` returns the memory to the VM while
its `ml_io_map()` Device alias stays mapped (there is no unmap KPI). The pool now uses `CachedDmaRegion`
([`malum_platform.hpp`](../malum-kext/malum_platform.hpp)): only the normal cacheable kernel mapping,
clean+invalidate after CPU writes and before CPU reads. A write-combining `IOMemoryDescriptor::map()` alias was
tried first (mali6/7): freeing worked, but the job sometimes faulted with a level-3 translation fault at the job
header (AS0 fault status 0x7c1002c3) although DRAM held the right entry; a stale line of the cacheable alias
is the likely reason (not proven). With `CachedDmaRegion` (mali8) `rock3a-mali run 100` passed: 100 rounds of
allocate, map, job, unmap, free, no fault and no reset.

### M3: compute job

The pool has 16 data pages at GPU VA 0x01000000 (`map_pool`). Client selectors 4/5/6 upload a data page,
run a job chain at a pool offset (map AS0, submit, sync, unmap) and read a page back; all three need the pool
idle (after stage 1, before stage 2) and work on whole 4096-byte pages.

[`mali_m3_compute.c`](../malum-metal/rock3a/mali/mali_m3_compute.c) (host, built and run by
`python3 scripts/build-rock3a-mali-m3.py --out <image>`, which needs `scripts/build-rock3a-mesa.py --target host`
first): a NIR kernel `out[i] = i * 3 + 0x1000` for 64 invocations, output address as a 64-bit push constant,
compiled by Mesa 26.3.2's Bifrost compiler for arch 7 (128-byte binary); Compute Job, renderer state and local
storage packed with genxml v7 as `pan_precomp.c` does. The driver must reserve the push words
(`pan_compile_inputs.fau.reserved = 2`), otherwise the RSD preloads no uniforms; pandecode reported that on
the host. The generator prints the disassembly and pandecode's decoding before writing the image.
`rock3a-mali m3 FILE` uploads it, runs it and compares.

Result 2026-12-21 (BOOT mali9): `chain ok exception=0x00000001 … MMU_RAWSTAT=0x0`, **64 of 64 words correct**.
The first GPU-compiled shader ran on the ROCK 3A's Mali-G52.

### M4: IOSurfaces as GPU buffers

Address space 1 holds buffers imported from IOSurfaces of the calling process
([`gpu_mali_bo_rk3568.cpp`](../malum-kext/rock3a/gpu_mali_bo_rk3568.cpp)): selector 7 (surface ID, writable)
retains the surface, wires it (`prepare`), maps every 4 KiB page into the 1 GiB window at GPU VA 0x40000000
([`gpu_mali_vm_rk3568.hpp`](../malum-kext/rock3a/gpu_mali_vm_rk3568.hpp): level-3 tables on demand, first-fit
VA runs; host test `tests/rock3a_gpu_vm_driver.cpp`) and returns a handle and the GPU VA; selector 8 releases
it; selector 9 runs a chain at a GPU VA inside one of the caller's buffers. Before and after the chain every
buffer of that client is cleaned and invalidated through a kernel mapping of the surface; AS1 is enabled only
for the chain. Buffers belong to the client object and go with it. A chain whose slot cannot be stopped marks
the driver wedged: nothing is unmapped or freed afterwards (leak instead of use-after-free) until reboot.
Limits: 64 buffers, 64 MiB each, whole surfaces. The state (≈30 KiB) is allocated on first import because the
kext's static data segment is 24 KiB.

The M3 image format (v2) carries a relocation list (pointer fields of the job, renderer state and push words,
checked against the packed bytes by the generator). `rock3a-mali m4 FILE` creates an IOSurface, imports it,
relocates the image to the returned VA, writes it through `IOSurfaceGetBaseAddress`, runs it and checks the
result in the surface itself.

Result 2026-12-21 (BOOT mali10): surface imported at 0x40000000 (16 KiB), **64 of 64 words correct** in the
IOSurface; 50 import/run/release cycles in a row passed, the VA was reused each time.

### M5: Metal compute kernels from AIR

[`mfmali_nir.c`](../malum-metal/rock3a/mali/mfmali_nir.c) lowers air2nir's buffer access for Bifrost: each
`[[buffer(n)]]` (ubo/ssbo with a constant slot) becomes a global access at a 64-bit address taken from the
push uniforms (slot n at byte 8n, at most 16 slots); a dynamic slot or `get_ssbo_size` fails with a reason.
[`mfmali_job.c`](../malum-metal/rock3a/mali/mfmali_job.c) packs the compute job, renderer state and local
storage (genxml v7, shared with the M3 generator; a v7 Compute Job is 192 bytes). Image files:
[`mali_image.h`](../malum-metal/rock3a/mali/mali_image.h) format 3 (expected output bytes instead of words,
up to 24 relocations).

[`mali_m5_air.c`](../malum-metal/rock3a/mali/mali_m5_air.c), via
`python3 scripts/build-rock3a-mali-m3.py --out IMG m5 FILE.bc FUNCTION GX GY GZ PARAMS_HEX` (needs the host
`libmfcpu.a`): air2nir → `mfmali_lower_buffers` → Bifrost; one page per used slot (slot 0 = parameters, the
others pseudo-random); the expected output is what mfcpu computes on the host for the same kernel and
buffers, so the board compares GPU against CPU over every byte of every slot.

Results 2026-12-21 on BOOT mali10/12 (AIR from the macOS frameworks in build/mfcpu/air), pool and IOSurface:
- CoreImage `convert_rgb8_to_rgba8_buffer` (624-byte shader, 3 slots, 1×4×1 groups of 64): 12288 of 12288 bytes.
- CoreImage `fbs_pcg_iter3` (736 bytes, 7 slots): 28672 of 28672 bytes.
- CoreImage `slm_shiftmap_calcminmax0` (176 bytes): 4096 of 4096 bytes.
- VideoToolbox `VTMTSComputeDirect_btp2_to_btp2` (1712 bytes) with the generator's random parameters reads
  far outside its buffers (AS fault at 0xee242020); mfcpu returns 0 for such reads, the GPU faults. Not a
  usable comparison; Metal leaves out-of-bounds access undefined.
- Several other `fbs_*` kernels loop on the random parameters in the CPU reference (timeouts), not tried.

That fault exposed missing recovery: the stalled job never finished and the next submit timed out.
`job::submit` now treats a page or bus fault of its address space like panfrost's MMU IRQ thread (clear,
disable the space, the job then ends with a fault, outcome `kMmuFault`); a slot that still does not stop
triggers `core::recover()` (soft reset and core power-up through `bring_up`, as `panfrost_device_reset`),
after which the pool and the imported buffers may be released again. Host model: a fault stalls the job until
the space is disabled.

Result (BOOT mali13): the VideoToolbox kernel now ends as `MMU fault` (job status 0x48 on AS1, 0x5b on AS0,
fault address reported) and every following job on AS0 and AS1 passes again (`convert_rgb8_to_rgba8_buffer`
and `fbs_pcg_iter3` byte-exact). The AS fault registers keep their last values, so they are now reported only
for a job that faulted.

### M6: first render pass (clear)

[`mfmali_frag.c`](../malum-metal/rock3a/mali/mfmali_frag.c) packs a framebuffer descriptor (128 bytes on v7,
with padding), one linear render target (64 bytes, formats and inverted swizzle from Mesa's blendable-format
table) and a fragment job, as `pan_emit_fbd`/`pan_emit_rt`/`pan_emit_fragment_job_payload` do, without
`pan_image_view`. Tile size from the G52 r1 tile buffer (8 KiB, half used on v7: 16×16 tiles, 1 KiB colour
allocation for 4-byte pixels). A pass without draws has no tiler context (FBD tiler pointer 0, as panfrost's
JM path); the cleared target needs `clean_tile_write_enable`, otherwise tiles without primitives are not
written. Fragment jobs run on job slot 0, everything else on slot 1: the kext now picks the slot from the
first job header's type (`job::slot_for_job`), in the pool and in the IOSurface path.

[`mali_m6_clear.c`](../malum-metal/rock3a/mali/mali_m6_clear.c) (`build-rock3a-mali-m3.py --out IMG m6`):
64×64 `B8G8R8A8_UNORM`, clear R 0x11 G 0x22 B 0x33 A 0xff packed for the R8G8B8A8 tile buffer.
Result 2026-12-21 (BOOT mali14): `JOB_RAWSTAT=0x1` (slot 0), **16384 of 16384 bytes** = 33 22 11 ff per pixel,
in the pool and in an IOSurface; compute regression passed.

`scripts/build-rock3a-mali-darwin.py --sdk build/MacOSX.sdk` builds `build/mali/darwin/libmfmali.a` (the
panfrost compiler and mfmali for arm64 macOS, 1.5 MiB; only libSystem symbols stay undefined). Meson cannot
cross-build Mesa with `-Dtools=panfrost`, so the script compiles the compiler's sources directly with the
include paths and generated files of build/mesa-pan-host and the defines of the Darwin NIR build.

### M7: first draw (vertex, tiler and fragment jobs)

[`mali_m7_draw.c`](../malum-metal/rock3a/mali/mali_m7_draw.c) (`build-rock3a-mali-m3.py --out IMG m7`; IOSurface
path only, the image needs more than the pool's 16 pages): a vertex shader (position from the vertex ID) and a
fragment shader (constant colour) compiled without IDVS; a vertex job writes the position varying through one
ATTRIBUTE descriptor (`SNAP_4`, buffer 0) and a tiler job (dependent on it, slot 1) bins two triangles over the left
half of a 64×64 BGRA8 target; the fragment job (slot 0) of the clear pass (M6) then shades the tiles. The fragment
renderer state carries one opaque fixed-function blend descriptor (`panfrost_emit_blend`), sample mask 0xffff and
`ALWAYS` depth/stencil functions. Driver sysvals the compiler leaves (`load_viewport_scale/offset` from
`nir_lower_viewport_transform`, `load_raw_vertex_offset` from the vertex-ID lowering) are replaced with constants.
Image format 5 ([`mali_image.h`](../malum-metal/rock3a/mali/mali_image.h)): a second chain (`head2_offset`, run after
the first) and `zero_pages` that follow the image in GPU memory without being stored (the tiler heap).
`rock3a-mali m4 FILE [HEXOFF HEXLEN]` prints every job's header status after the run and can dump memory.

Bring-up on BOOT mali14 (2026-12-21): the vertex job wrote the window-space positions correctly at once. The tiler
job first failed with `DATA_INVALID_FAULT` (0x58) pointing at the tiler context: hierarchy masks 0xff and 0xaa
fail, 0x80 and 0x88 work. Then it failed with `OUT_OF_MEMORY` (0x60) with 64 and 160 KiB heaps; 2 and 8 MiB work.
Result: **16384 of 16384 bytes** (x < 32 shader colour B 0x80 G 0xff R 0x00, x ≥ 32 clear colour) with masks 0x80 and
0x88 and both heap sizes. BOOT mali16 publishes the feature registers (`Rock3aMaliTilerFeatures` 0x209,
`Rock3aMaliCoreFeatures` 0x2, `Rock3aMaliL2Features` 0x7110206): 0x209 means at most 2 hierarchy levels, which
explains the masks; panfrost's mask for 2 levels, 0x82, is now the generator's default (heap 2 MiB).

### M8: textured quad with source-over blending

[`mali_m8_texture.c`](../malum-metal/rock3a/mali/mali_m8_texture.c) (`build-rock3a-mali-m3.py --out IMG m8`):
the draw WindowServer issues for window contents (SkyLight's SimpleTextureFragment). Over M7 it adds a generic
varying (texture coordinate: VS and FS ATTRIBUTE descriptors over one general varying buffer, position in
buffer 1, as `panfrost_bi_emit_varying_descs`; store/load bases set to the layout's slot indices), one linear
BGRA8 texture (TEXTURE + SURFACE_WITH_STRIDE, identity swizzle) with a nearest sampler, and fixed-function
premultiplied source-over blending (A = src, B = dest, C = 1 − src alpha, loading the destination). The fragment
shader compiles to `TEXS_2D` → `ATEST` → `BLEND`. A full-target quad maps a 64×64 texture 1:1; texels are opaque
or fully transparent in an 8×8 checker, so the expected image is exact. Image format 6 (up to 32 relocations).

Result 2026-12-21 (BOOT mali16): vertex, tiler and fragment jobs `DONE`, **16384 of 16384 bytes**.

### M9: SkyLight's own shaders, checked against the CPU renderer

[`mali_m9_skylight.c`](../malum-metal/rock3a/mali/mali_m9_skylight.c)
(`build-rock3a-mali-m3.py --out IMG m9 $PWD/build/mfcpu/air/skylight`, needs the host `libmfcpu.a`): SkyLight's
`SimpleVertex` + `SimpleTextureFragment` from the macOS AIR go through air2nir, the IO lowering of `mfcpu_prepare`
([[attribute(n)]] at base n, other inputs/outputs numbered in order), `mfmali_lower_buffers` and the Bifrost
compiler, and draw the scene of `tests/mfcpu/mfcpu_render_test.c` (indexed quad, 4 vertices / 6 u16 indices,
float2 position + float2 texture coordinate at stride 16, float4x4 transform in buffer 1, 2×1 BGRA8 texture red |
green, nearest, cleared blue, 64×48 BGRA8). The expected image is rendered by mfcpu through `mfrp_*` on the host
(2304 blue, 384 red, 384 green pixels). New over M8: vertex ATTRIBUTE/ATTRIBUTE_BUFFER descriptors over the
vertex buffer, an index buffer in the primitive descriptor, uniforms through the push address table, Metal's
viewport (scale (W/2, −H/2, 1), offset (W/2, H/2, 0)), and the sysval `load_noperspective_varyings_pan` (0).
Image format 7 (48 relocations).

Two findings on the board (BOOT mali16): air2nir reports texture/sampler bindings in `mf_air_info`, not in the NIR
shader info, so the fragment renderer state said 0 textures/samplers and the fragment job ended with an address
range fault at the sampler (0x5a); and on v7 a fragment shader indexes its own ATTRIBUTE array (its own varying
layout), so remapping its input bases to the vertex layout made it read descriptor 1 of 1. Result 2026-12-21:
all three jobs `DONE`, **12288 of 12288 bytes identical to the CPU renderer**.

### M10: the Metal plug-in renders passes on the Mali-G52

**M10a – process memory as GPU buffers.**
- The client ([`gpu_mali_client_rk3568.cpp`](../malum-kext/rock3a/gpu_mali_client_rk3568.cpp)) gains two selectors:
  - 10 imports an address range of the calling task (`IOMemoryDescriptor::withAddressRange`, new KPI, wired by
    `prepare` until release);
  - 11 runs a chain like 9, but cleans and invalidates only the first job's 64-byte header. The caller
    maintains every other range itself.
- WindowServer (uid 88, process name checked as in the present client) may open the client and call 0 and 7–11.
  These only reach AS1 and the caller's own memory. The diagnostic AS0 stages stay root-only.
- 256 buffers in total (was 64).
- Board tool `rock3a-mali m10 FILE` runs an image from `mmap`ed memory through selectors 10/11.
  - Finding: macOS's `sys_dcache_flush` is not enough. With it the 3-page m3 image ended in DATA_INVALID: its
    descriptors were still only in the CPU cache.
  - EL0 `DC CIVAC` (SCTLR_EL1.UCI) works: m9, m8 and m3 passed 20 of 20 runs each (BOOT mali20, kext
    `build/work-rock3a-mali20`).

**M10b/c – render path** ([`malum-metal/rock3a/mali/`](../malum-metal/rock3a/mali/), `mfmali.h`; built into the
bundle with `MFCPU_WITH_MALI`):
- `mfmali_pipe.c`: at translation, each pipeline's vertex and fragment functions are compiled together for
  Bifrost.
  - Draw sysvals (viewport scale/offset, vertex offset) and the compiler's FAU constants come from the push
    uniforms.
  - The fragment function's noperspective mask is passed to the vertex function.
- `mfmali_draw.c`: at `mfrp_pass_end`, the recorded draws become one vertex+tiler chain, each tiler job
  depending on the previous one, plus a fragment job.
  - Load (and don't care) is a first draw that copies the attachment into the tile buffer (a builder-made
    `txf` preload program). Clear uses the tile buffer clear.
  - The CPU path now clears at pass end (it did at pass begin). Nothing reads the attachments in between.
- `mfmali_dev.c`: all GPU-visible memory is process memory imported once.
  - Regions: 4 MiB shader code, 8 MiB per-pass descriptors, 4 MiB tiler heap.
  - The plug-in's objects are imported on first use and evicted LRU when the kernel runs out of slots or
    address space; `mfcpu_mem_unregister` releases them.
- `mfmali_desc.c`: formats, 2D linear textures (base and row stride 64-byte aligned, the v7 rule in
  `pan_mod.c`), samplers, and fixed-function blending (`pan_blend_can_fixed_function`, no blend constants).
- A pass goes to the GPU only if every draw is supported. Otherwise the CPU draws it and the reason is logged
  (`CPU: pass … on the CPU: GPU: …`).
- Supported:
  - colour attachment 0 only, (B|R)GBA8 unorm/sRGB, no depth/stencil, no MSAA;
  - triangle lists and strips, one instance, no culling.
- GPU path switch:
  - on only for `MALUM_MALI=1` or while `/private/tmp/malum_mali_on` exists; `/private/tmp` is emptied at
    boot, so a GPU problem cannot outlive a reboot;
  - `/private/var/db/malum_mali_off` overrides both.
- Board probe ([rock3a_mfcpu_probe.m](../tests/metal/rock3a_mfcpu_probe.m), now with a second pass that loads the
  target and draws an indexed quad from `MTLBuffer`s), bundle `build/rock3a-metal-mali2`, 2026-12-21:
  - `MALUM_MALI=0`: every check passes; the first command buffer takes 38–67 ms.
  - `MALUM_MALI=1`: every check passes, all 49,152 pixels, both passes. The log shows
    `GPU: first pass on the Mali-G52: 256x192, 4 draws, 2088 us` and no CPU fallback. The command buffer takes
    6.7–8.8 ms.
  - Pipeline creation grows from about 120 to about 340 ms (Bifrost compile).
- Limitation: shader code is never freed (bump region). Pipelines created after it is full stay on the CPU.

**M10e – WindowServer on the GPU (2026-12-21).** Installed in `/Library/GPUBundles`:
- bundle `build/rock3a-metal-mali11` (`414f5e29…`, CDHashes `7f9e26a9…`/`f6481b81…`);
- BOOT mali28. Its trust cache has mfcpu4 (`0bb2c587…`/`4827f436…`, backup
  `/var/root/rock3a/MalumRock3aMetal.bundle.mfcpu4`) and mali11.

Findings, in order:
1. **Sandbox.** WindowServer's sandbox (`com.apple.WindowServer.sb`) opens only user-client classes with allowed
   prefixes. The client is now `IOAccelMalumRock3aMaliClient`; `MalumRock3aMaliClient` was denied with
   `0xe00002e2`.
2. **Bifrost compile crash.** A QuartzCore blur shader crashed WindowServer inside Bifrost (`bi_emit_alu`,
   UNREACHABLE trap).
   - Cause: the NIR still carried air2nir's compiler options, so Bifrost's own `nir_opt_algebraic` formed `fsub`,
     which Bifrost cannot emit.
   - Fix: `pan_get_nir_shader_compiler_options` is set on each shader.
   - Additionally, compiles run guarded (`mfmali_guarded`): a trap, abort or fault on the compiling thread
     returns to the caller, and the pipeline stays on the CPU. `glass_background_cr_lph` still faults the
     compiler (signal 11) and stays on the CPU.
   - Host reproduction: `build-rock3a-mali-m3.py --out REPORT survey AIRDIR VS FS…` with
     `malum-metal/tools/metallib.py extract-all` output.
3. **RGBA16Float.** WindowServer composites in RGBA16Float, which v7 cannot blend in fixed function.
   - Such targets are raw in the tile buffer (RAW64, as `pan_desc.c`).
   - Opaque draws convert in the blend descriptor.
   - Blending uses Mesa's blend shaders (`mfmali_blend.c`: `pan_blend_create_shader`, compiled with
     `is_blend`, cached).
   - The probe now also checks RGBA16Float clear/solid/blend, load + blend, and a downsample into mip level 1
     of the sampled texture. All pass on the GPU.
4. **Zeroed descriptors.** Unused texture/sampler slots, attribute holes and empty varying-layout slots were
   zeroed descriptors. The fragment job then ended in IMPRECISE_FAULT (0x5b).
   - Found in pass dumps: `/private/tmp/mfmali-fail-N.bin` is decoded on the host with `mali_decode`
     (`build-rock3a-mali-m3.py … decode DUMP [VA:BYTES]`).
   - They now hold valid placeholders.

State after 6 min with the GPU path on:
- 3188 passes on the Mali-G52, 3212 on the CPU, 85 GPU failures. Each failure is redrawn on the CPU, logged
  with pass, pipeline and texture.
- Load average about 5; it was 40–100 with everything on the CPU.

Remaining CPU reasons:
- framebuffer fetch (`fixed_frag_lph_cpf` variants, `InPlaceSover`);
- a 3D texture;
- the `glass_background` compiler fault.

Still open:
- IMPRECISE_FAULT (0x5b) in some load passes into RGBA16Float (`variable_blur_downsample`,
  `fixed_frag_lph_cpf`). The dumped descriptors decode cleanly and the probe's downsample passes, so the cause
  is unknown.
- The screen itself has not been checked yet.

**M10e, second round (2026-12-21, bundle `build/rock3a-metal-mali17` `36eb34bb…`, BOOT mali33):**
- Why the login screen updated in bursts: single CPU passes held WindowServer for 3–13 s:
  - jump-flood passes into RG16Uint;
  - `glass_background`/`brim_outline` (compiler fault);
  - framebuffer fetch (`fixed_frag_lph_cpf`).
- Fixes, all now on the GPU:
  - **Texture queries:** v7 lowers only sampling texture ops, so `txs`/`query_levels` come from the push uniforms
    (bytes 160–415). This fixed the `glass_background`/`brim` compiler fault.
  - **Fragment position:** an FS reading `[[position]]` gets a valid varying entry.
  - **Integer targets:** raw tile buffer, integer register formats, integer clears, uint/sint preload variants.
  - **Framebuffer fetch:** `load_tlb_color_brcm` becomes `nir_load_tile_pan` with the attachment's conversion
    (`pan_blend_get_internal_desc`). The probe compares an `InPlaceSover` pass from the CPU and GPU runs:
    0 differing bytes.
  - **Unbound buffer slots:** they read a zeroed page, as on the CPU path.
  - **3D textures:** QuartzCore's wallpaper colour LUT. After this the login wallpaper appeared (user report).
  - **Constexpr samplers:** moved from air2nir's slots 16+ to free slots below 16. Mesa sizes the sampler
    table by the textures used (`pan_compiler.c`), so sampler 16 lay outside it. That ended the
    `variable_blur_downsample` IMPRECISE_FAULTs.
- Diagnostics: letters in `/private/tmp/malum_mali_knobs` (`P` no preload, `K` no forward pixel kill, `L` late
  pixel kill). With each of them the 0x5b failures stayed, so they come from the draw, not the preload.
- State after 3 min:
  - 1534 passes on the GPU, 2 on the CPU;
  - 553 GPU failures (IMPRECISE_FAULT 0x5b in `glass_background_cr_lph` and `fixed_frag_lph_cpf` load
    passes), redrawn on the CPU;
  - the longest CPU pass about 0.2 s (it was 13 s).
- Open:
  - those 0x5b failures;
  - `fixed_vert_lph_gen/fixed_frag_lph_cpf` (3D LUT variant) still faults the compiler.

**M10f, the large QuartzCore shaders (2026-12-21, bundles `rock3a-metal-mali21`/`mali22`, BOOT mali37/38):**
- Observed: the `fixed_vert_lph_*` "empty draws" (all vertices one y) come that way from QuartzCore's own vertex
  data (`vs_diff` and the dumped buffers: every vertex has y = 99); the vertex function only passes it through.
  They are not a translation error.
- `fixed_vert_lph_gen/fixed_frag_lph_cpf` (QuartzCore's uber shader: about 1000 runtime flag loads, 50 253 mfcpu
  instructions) now compiles for the Mali-G52. Two causes of the compiler fault:
  - `[[point_coord]]` arrives as an input at `VARYING_SLOT_PNTC`; v7 has no such vertex output and
    `pan_varying_collect_formats` hit `UNREACHABLE`. It is now `load_point_coord` (LD_VAR_SPECIAL), as panfrost
    reads it.
  - An input the backend removed later leaves an empty slot with location 0 in front of POS;
    `pan_varying_layout_find_slot` stops at it, so `pan_nir_resize_varying_io` dereferenced NULL. A fragment
    `[[position]]` input now always gets index 0.
- The result is 396 KB of code with 76 bytes of register spills per thread. Spills use a 4 MiB stack region
  (`mfmali_dev.h`: 8192 threads × 512 bytes; `pan_get_stack_shift` in the pass's LOCAL_STORAGE).
- Compile cost: 19 s and 520 MB on the host. On the board (mali37) WindowServer stood still for more than
  15 min inside `bi_register_allocate` on the drawing thread; the GPU path was switched off by hand.
- Fix (mali22): WindowServer's deferred pipelines get their GPU program from one background thread (utility
  QoS, now `mfcpu_pipeline.c` `queue_job`); until it is stored (release/acquire) those draws stay on the CPU. The
  compiler guard (`mfmali_guarded`) is now per thread, so the drawing thread's blend/preload compiles do not
  wait for it.
- Dump finding: the glass draws do have their textures (slots 3 and 4); the first two slots are placeholders.
- mali22 + background compile: the board became unreachable while the uber shader compiled (orderly shutdown
  05:03 board time, cause not proven; memory is the suspect). mali23 (`9ce8b844…`/`a0c1bd35…`, BOOT mali39)
  refuses shaders above 10 000 NIR instructions for the GPU (`kMaxNirInstructions`, the uber shader has 62 210);
  WindowServer then stays at about 300 MB and 33 % CPU.
- The wallpaper draw is `fixed_vert_lph_spc/fixed_frag_lph_cpf` with a YCbCr image (slot 3 R8 and slot 5 RG8,
  both 3840x2160) into the 1920x1080 framebuffer.
- HDMI to a PiKVM: the output is fixed 1080p60 and set up only at boot (HPD within 1 s, no EDID, no hotplug);
  PiKVM V1–V3 capture 1080p at most at 50 Hz.
- 1080p50 (BOOT mali40, kernel `build/work-rock3a-hdmi50`): boot-arg `rock3a_hdmi_hz=50` selects CTA VIC 31 —
  front porch 528, 2640 per line, same 148.5 MHz pixel clock and PHY settings (`rk3568_vo_soc.hpp`
  `hdmi_timing`). VOP, HDMI composer, AVI VIC, `linked()` and the IOMFB mode (`DisplayRefreshMHz` 50000) follow
  it. Without the argument the output stays 1080p60. Host test: `rock3a_display_driver.cpp scanout`. Deploy:
  `ARGS="… rock3a_hdmi_hz=50" build/mali-deploy.sh N`.
  Result: the PiKVM (Geekworm A3, Pi 4B, PiKVM V3) shows the picture (user, 2026-12-21).
- Framebuffer screenshots (bundle mali26, BOOT mali42): `touch /private/tmp/malum_shot` makes the next
  output pass log its draws and write `/private/tmp/malum-shot.raw`; `scripts/rock3a-shot-to-png.py` converts it.
  Findings:
  - CPU and GPU paths give the same picture, so the grey login background is not a GPU bug. The GPU path draws
    the date and clock without the dark boxes the CPU path leaves.
  - CoreAnimation redraws only the damaged region each frame (for example the 2x16 cursor), with the wallpaper
    drawn straight from its YCbCr planes (R8 Y and RG8 CbCr, 3840x2160) underneath. About 3 min after a
    WindowServer start only the hull of the changing elements showed the wallpaper and the rest was grey; about
    4 min later the whole framebuffer held it. Why the full redraw comes that late is open.
- OTG port in host mode (BOOT mali43/44, `rock3a_usb_otg=1`): the xHCI driver now publishes its live port
  state on the platform expert (`UsbXhciN` online, `UsbXhciNPortM` = PORTSC, `UsbXhciNEnumerated`; refreshed
  about every 4 s; `ioreg -l | grep UsbXhci`). With the PiKVM's USB cable in the OTG port: xHCI0 port 1
  PORTSC 0xe03 (connected, enabled, high speed), enumerated; its keyboard and mouse gadget (1d6b:0104) are the
  two HID devices. xHCI1 (host port) had nothing connected.
- 0x5b/0x51 in the glass and `fixed_frag_lph_cpf` load passes (bundles mali27–29, knobs in
  `/private/tmp/malum_mali_knobs`, 150 s per WindowServer run): the failure share stays about 36 % with M (no
  message preloads), T (placeholder textures only), N (level 0 only), S (default samplers), B (no blending) and
  with buffer slots 1, 6 or 9 alone on the zero page. With Z (every buffer slot, vertex buffers included) there
  were no failures, but then the vertices collapse and the fragment shaders do not run, so that run proves
  nothing. No buffer address was misaligned. The glass shader's buffer loads do not depend on loaded data. Failure dumps
  now carry each draw's bound buffers (64 KiB each). Cause still open.
- Fault registers (BOOT mali50, kernel `build/work-rock3a-gpufault`): selector 11 now also returns
  GPU_IRQ_RAWSTAT, GPU_FAULTSTATUS/ADDRESS and the AS fault status of every light chain (15 outputs; plug-in and
  `rock3a-mali` updated with it). For the failing passes: MMU_RAWSTAT 0, GPU_FAULTSTATUS 0, AS1 FAULTSTATUS 0,
  GPU_IRQ_RAWSTAT 0x600 (power bits only). So 0x5b/0x51 come from shader execution, not from a memory access.
- Knobs I (job headers invalidate the GPU caches) and D (passes alternate between the two halves of the pass
  region) are in bundle mali33 (BOOT mali51) but have not been measured yet.
- Grey login background, timeline (16 screenshots, every 30 s for 8 min after a WindowServer start): 96 % of the
  framebuffer stays the grey of the first frame. Only regions redrawn later (date and clock boxes, the password
  field) show the wallpaper beneath. CoreAnimation logs `timed out fence` about 24 s after the start, then
  `Render::Server callback delayed by 25 s`. The full-screen update with the wallpaper is never applied until a
  user action damages the whole screen. Next: which fence or IOSurface update is missing.
- Cause of the grey login background (bundle mali31, wallpaper-pass log and automatic framebuffer dumps):
  - SecurityAgent draws the lock screen. It first loads `/var/db/Wallpapers/<user GeneratedUID>/Wallpaper.png`.
    That cache was missing, so it decoded `DefaultDesktop.heic` (3840x2160 HEVC) through VTDecoderXPCService in
    software; `sips` needs 69 s for the same file on the board.
  - The only full-screen pass with the wallpaper ran before the decode finished. Its two opaque draws of the
    YCbCr planes produced uniform grey (dumped right after the pass). The decoded picture only appears where
    CoreAnimation redraws later (`timed out fence` fits: the fence the decoder signals comes too late).
  - Fix on the board (data, not code): `sips -s format png DefaultDesktop.heic --out
    /var/db/Wallpapers/572443D6-5DF8-4368-AD5D-7E484C5959CD/Wallpaper.png` (root:wheel 0644, directories
    0755). After a WindowServer restart the full wallpaper is on screen within 2.5 min, and its full-screen pass
    ran on the Mali-G52. Undo: delete `/var/db/Wallpapers`.
  - 27.3 (2026-12-22): the same on a fresh image (grey with the picture only behind the clock and the
    password field; the first full-screen pass drew `tex3 3840x2160/10 tex5 3840x2160/30`, the undecoded
    planes). With the PNG under the new account's UUID the pass draws `tex3 3840x2160/80` and the whole
    wallpaper is on screen (seen through the PiKVM). The image builder now creates the file for the
    profile's account (`build_nvme_image.py --login-wallpaper`, `sips` on the Mac; passed by
    `rock3a-image` whenever it creates the account). Not run on a Mac yet.
  - Still open: a late in-place update of a layer's IOSurface is never redrawn in full here; on a Mac the
    hardware decoder finishes before the fence times out.
- 0x5b, further evidence (BOOT mali50/51, bundles mali32/33):
  - Selector 11 now also returns GPU_IRQ_RAWSTAT, GPU_FAULTSTATUS/ADDRESS and the AS1 fault status (15
    outputs; plug-in and `rock3a-mali` updated). On 0x5b and 0x51 all of them are zero (GPU_IRQ_RAWSTAT 0x600
    = power bits only). So these are shader-core exceptions, not memory faults.
  - The knobs I (Invalidate Cache in every job header) and D (the pass region alternates halves) change
    nothing, so stale GPU caches are ruled out.
  - L (late pixel kill) alone 35 %; LK (late kill and no forward pixel kill) gave 18 failures in 707 GPU passes,
    all within the first 195. The user logged in during that run (no more login-screen glass passes), so it
    has to be repeated on the login screen. Mesa itself picks WEAK_EARLY for both without depth/stencil (we
    use FORCE_EARLY).
  - Repeated on the login screen: LK 34 % (no effect); G (glass fragment shaders replaced by a constant
    colour) removed the glass failures, so the fault is in the fragment shader. Both failing shaders contain
    `CLPER_OLD`: with `model = NULL` Mesa applies `BIFROST_LIMITED_CLPER` (`bi_quirks.h`, arch < 7.2). With the
    G52 r1 model the compiler emits `CLPER.i32.xor.subgroup4` (host survey, `MFMALI_DISASM=FILE`), and on the
    board 2800 passes ran with 0 failures.
- Shader cache for QuartzCore's uber shader (27.3, bundle mali39, 2026-12-22):
  - Load before: with the Mali path off (27.3 images default to `graphics.autostart: false`), WindowServer
    used 107 % CPU and iconservicesagent 167 % (2-minute delta, logged in); load average 300-500. The CPU
    pipeline `fixed_vert_lph_gen/fixed_frag_lph_cpf` has 50 301 interpreter instructions per fragment;
    a 1080p pass with 21 408 of its fragments took 13.9 s.
  - That specialisation has 62 210 NIR instructions and stays above `kMaxNirInstructions`. It is now taken
    from precompiled programs (`malum-metal/rock3a/mali/mfmali_cache.{h,c}`): BLAKE3 over the compile inputs
    and the serialized NIR right before the Bifrost back end, files in
    `Contents/Resources/mali-cache/<key>.bin`. Resources are not sealed, so the cache files do not change
    the CDHashes and can be replaced on the board without a BOOT.
  - Producing them: the plug-in dumps the constants of refused pipelines (`/private/tmp/mfmali-pipe-N.bin`,
    up to 32) and, for a cache miss, the key material (`/private/tmp/mfmali-key-XXXXXXXX.bin`). On the host:
    `MFMALI_NIR_LIMIT=1000000 MFMALI_CACHE_OUT=DIR build/mali-m3/mali_pipe_survey AIRDIR PIPE.bin REPORT`
    (20 s per program) with AIR from the board's own `QuartzCore.framework/.../default.metallib` (27.3
    differs from 27.2.1). `mali_pipe_survey --print-key KEY.bin OUT.txt` prints the NIR of a key dump.
  - Keys only match if the host's NIR library is built with clang: GCC evaluates nested `nir_builder`
    arguments in another order, so the same shader got its instructions in another order (seen with
    `--print-key` and diff). `build-rock3a-mesa.py --target host` and `build-rock3a-mali-m3.py` now force
    clang. After that the board's and the host's key material were byte-identical.
  - On the board: the program is loaded in 4.7 s instead of being refused; at the login window 733 passes ran
    on the Mali-G52, 35 on the CPU (all before the programs were ready), 0 GPU failures; load average 5-9;
    all processes together 216 % CPU instead of 360 %.
  - Idle load at the login window after that (2-minute delta, 2026-12-22): WindowServer 83 %, audiomxd
    72 %, configd 40 %, SecurityAgent 22 %; everything else under 6 %. audiomxd loops about 70 times a
    second on `BTAudioRoutingRequest ... UpdateAudioState failed to start XPC: kUnexpectedErr (No user logged
    in)` followed by `audioaccessoryd died` and a new attempt (`log stream`, 12 s: 822 rounds). With a user
    logged in it was not among the busy processes. Not changed.
  - Background services and sleep (profile `services.disabled`, `power.sleep`): the 45 labels of the
    template are disabled on the board through `launchctl disable` (backup of the override files in
    `/var/root/malum-services-20261222-092647`), Spotlight indexing and automatic software update checks are
    off there too (board only, not in the image builder). Processes at the login window: 190 (193 before);
    no effect on the idle load there, as the agents only start with a login. The effect in a session is not
    measured yet. `pmset` had `sleep 1`; the builder's `com.apple.PowerManagement.plist` (three keys) was put
    on the board and read back after a reboot as `sleep 0`, `disksleep 0`, `powernap 0`.
  - Display sleep (2026-12-22): `pmset -g log` has `Display is turned off` at 09:52:52, ten minutes after
    the boot, and `turned on` at 10:23:12 with the user's first key press. In between the login window
    stood still (cursor not blinking), the waking key was swallowed and a wait cursor showed before input
    worked. HDMI stays on with the last frame, so it looks like a freeze. The board stayed reachable for
    those 31 idle minutes with system sleep off, where it froze hard the night before with `sleep 1`.
    `displaysleep 0` is now set on the board and part of `power.sleep: false`.
  - In a session (2026-12-22, 12 minutes after the login, desktop idle): load average 1.7, 356 processes,
    all processes 114 % CPU, of that WindowServer 96 %, everything else under 2 % (audiomxd and configd
    included). The first minutes after the login peak at a load of 300 (iconservicesagent 109 %,
    softwareupdated 55 %). No like-for-like measurement without the disabled services exists.
  - Where WindowServer's 96 % goes (`sample WindowServer 4`): 430 of 466 samples of its drawing thread are in
    `rv_raster_tri`, `malum_write`, `malum_read_alpha`, `rv_sample_h4`, `rv_sample` and `rv_blend`, reached
    from `CA::OGL::MetalContext::draw` through `-[MalumV3DRenderCommandEncoder _rvDraw:...]`, mostly under
    `capture_backdrop` and `create_variable_blur`. That is the Pi plug-in's hand-written rasteriser
    (`MalumV3DMetal.m`, the path a draw takes when it is not drawn from its AIR), not mfcpu and not a wait
    for the GPU: the system spends 23 % in user and 10 % in kernel time. The Mali counters do not see these
    draws (512 Mali passes in 20 s in the same state). Which pipelines take it is not determined yet.
  - A second `fixed_vert_lph_gen/fixed_frag_lph_cpf` variant missed the cache in the session (key
    `a56493a3…`): same constants, but another render target format (the tile conversion constant in
    `load_tile_pan` is `0x010ed000` instead of `0x010df000`). The pipeline dump does not record the target
    formats yet, and the survey assumes format 115.
  - WindowServer on the AIR path for every pipeline (bundle mali40, 2026-12-22): with the Mali path on,
    `CpuDevice.m` sets the plug-in's AIR level to "2m" (`MALUM_WS_AIR`), so no draw takes the hand-written
    rasteriser any more: 12 294 draws in 4096 passes with 0 on the hand path, 44 pipelines translated; the
    login window with the wallpaper is correct (PiKVM). `/private/tmp/malum_ws_air1` keeps the old level
    for comparisons. WindowServer still uses 85 % CPU at the login window (51.3 s in 60 s, 38 passes per
    second), because the time moved: `rv_ws_air_pass_end` copies a 33 177 600-byte host buffer (the 4K
    BGRA wallpaper, a no-copy buffer) to its GPU mirror for every pass that binds it (84 of 193 samples in
    `memmove`, 33 in `mfmali_cache_flush`).
  - Removing that copy (kernel gpuro2, bundle mali43, 2026-12-22):
    - `useHwBo` for WindowServer (bundle mali41) changed nothing measurable and is not in the tree: the
      wallpaper is not a buffer the plug-in allocates.
    - No-copy buffers are now bound in place: `rv_buf_gpu` registers the memory with `mfcpu_mem`
      (`rock3a_bo_adopt`, hooks `MALUM_HOST_BUFFER_ADOPT/DISOWN` that only `rock3a/cpu/cpu_bo.h` defines)
      instead of making a mirror. With the old kernel that made things worse (bundle mali42): the import
      wired memory with `kIODirectionInOut`, the wallpaper's memory is read-only, the import failed after
      evicting every other import and 410 of 2300 passes ran on the CPU.
    - Kernel: a range imported read-only is wired with `kIODirectionOut`, mapped read-only in the kernel
      (`kIOMapReadOnly`; without it the first test kernel still refused) and read-only for the GPU
      (`gpu_mali_bo_rk3568.cpp`). `mfmali_dev.c` asks for a writable import first and falls back to
      read-only; an object refused with everything else evicted is remembered until it is forgotten.
      The refusal's step is in the kernel log: three writable imports refused at `prepare` (33 177 600,
      180 224 and 49 152 bytes), no read-only import refused.
    - Tested as two one-shot A/B boots (`GPUTEST.IMG` next to `rock-boot.img`, marker consumed by U-Boot,
      no watchdog; 8 cases simulated), then written as `rock-boot.img` without a reboot.
    - Session idle, 12 minutes after the login, 2-minute delta: all processes 13.8 s CPU (12 % of one
      core, before 114 %), WindowServer 0.34 s (before 115.5 s), load average 0.87; 256 Mali passes in
      120 s (before about 25 per second), no pass on the CPU in that time. System Settings and the
      App Store drew correctly (PiKVM).
    - A boot from the promoted BOOT image: `malum_tag=gpuro2` in `kern.bootargs`, the autostart put
      WindowServer on the Mali-G52 with bundle mali43 at AIR level 2, the login window with the wallpaper
      is complete, no GPU failure and no refused read-only import in the first six minutes.
    - The login window is not idle like the session: 2236 Mali passes and 68 CPU passes in 60 s (37 per
      second), WindowServer 49.2 s CPU in 60 s, audiomxd 67 % and configd 41 % as before.
  - What redraws at the login window, and passes bounded to what they change (bundle mali45, 2026-12-22):
    - The draw list of the 1920x1080 pass (`touch /private/tmp/malum_shot`) has 11 draws, nine of them with
      the scissor `893,973 2x16`: the text caret of the password field, which macOS fades in and out. The
      first and the last draw have a full-screen scissor but small geometry.
    - Every such pass loaded, drew and wrote back all 8160 tiles and cleaned the CPU cache for the whole
      16.6 MB target twice. Now `pass_bounds` (`mfmali_draw.c`) takes the union over the draws of the
      scissor cut to where the triangles lie (`mfcpu_draw_extent` shades the vertices on the CPU; 2-pixel
      margin; unknown for points, lines, more than 1024 vertices or 16 instances, or a vertex at or behind
      w = 0), widened to 16-pixel tiles. A pass that loads its target hands these bounds to the framebuffer
      parameters and the fragment job (as Mesa's `draw_extent`), scissors the load to them and cleans only
      those rows; a clear covers the target. Knob F restores full-target passes. Host tests:
      `mali_frag_test` (bounds in descriptor and job) and the extent of a known rectangle in
      `mfcpu_render_test`.
    - The scissor alone (bundle mali44) changed nothing: 2283 passes in 60 s, 47.9 s CPU. With the
      triangle extents: 4587 passes in 60 s for 49.3 s CPU, so a pass costs 10.7 ms instead of 21 ms and
      the animation gets twice the frames; WindowServer is still busy there as long as the caret
      animates. No GPU failure in the first nine minutes.
    - In a session (System Settings and App Store open, then idle): windows drawn correctly (PiKVM),
      no pass at all in 120 s, WindowServer 0.29 s CPU.
    - Left per pass: the 33 MB wallpaper is cleaned from the CPU cache whenever a draw binds it
      (21 of 98 samples of pass end), and the kernel polls for the job.
  - audiomxd and configd at the login window (27.3.1, 2026-12-22):
    - With nobody logged in, audiomxd repeats `BTAudioRoutingRequest ... UpdateAudioState failed to start
      XPC: kUnexpectedErr (No user logged in)` / `audioaccessoryd died` about 70 times a second. The
      service it asks for, `audioaccessoryd` (launchd label `com.apple.BTServer.cloudpairing`), has
      `LimitLoadToSessionType: Aqua`, so it only exists in a user session. With a user logged in both
      daemons use no CPU (0.00 s and 0.01 s in 20 s).
    - With the feature flag `BluetoothFeatures/SmartRoutingMacOS` off
      (`/Library/Preferences/FeatureFlags/Domain/BluetoothFeatures.plist`, `SmartRoutingMacOS: {Enabled:
      false}`) audiomxd is not started at the login window at all and configd uses 0.0 s in 60 s, so
      configd's 40 % was the answer to audiomxd's requests. All processes: 110 % of one core instead of
      about 230 %. The profile key `services.feature_flags_off` writes the override into new images.
    - Not checked: what a session loses without Smart Routing (the board has no Bluetooth controller:
      `APPLE_VIRTUAL`, state off).
  - Every process on the GPU, with its own GPU address space (kernel of 2026-12-22):
    - Until now `MalumRock3aMali` took root and WindowServer only; every other process drew on the CPU
      (`CPU: MalumRock3aMali refused this process (0xe00002c1)`; at the login window all 499 plug-in log
      lines of SecurityAgent were CPU passes). All clients also shared one set of page tables in AS1.
    - `gpu_mali_bo_rk3568.cpp` keeps page tables per client (`ClientVm`, made with the client's first
      import, freed with it); a chain enables AS1 with its client's `TRANSTAB`, and `enable_as` before every
      submit drops the TLB. Limits: 48 address spaces, 256 buffers per client, 1024 buffers and 1 GiB of
      wired memory for all clients; an import beyond them is refused and that process stays on the CPU.
      `gpu_mali_client_rk3568.cpp`: any process may open the client for itself and call 0 and 7..11; the
      stages, the clock divider and the M3 page pool stay root-only.
    - Board test `rock3a-mali iso m3-v7.img` (two clients of one process): on the old kernel it fails
      ("the two clients got GPU VAs 0x41551000 and 0x4157d000: they share one address space"). On the new
      one both get `0x40000000`; the chain in the client's own memory gives 256 of 256 output bytes with
      0 bytes of the other client changed; the chain relocated to the other client's addresses ends in an
      MMU fault (`AS1 fault=0x4002c3 at 0x40003180`) with 0 bytes changed.
    - Tested as a one-shot A/B boot, then written as `rock-boot.img` without a reboot. WindowServer:
      5323 passes on the Mali-G52, 53 on the CPU. SecurityAgent now compiles pipelines for the Mali-G52;
      its passes still run on the CPU for what the GPU path does not draw yet: pipelines "with MSAA /
      depth" and passes with "more targets" (RenderBox). Not checked: a session with many clients, the
      limits, a boot from the promoted BOOT image.
  - The Mac-built BOOT of the 27.3.1 image carried 27.3's kernel and TrustCaches (LC_UUID `7ac4bf2a...`,
    TrustCache names `...-086/-088/-089`): `rock3a-image boot` reused the IPSW data extracted for 27.3.
    On the board the dyld shared cache files were `not in trust cache`. `build_boot` now reuses extracted
    data only if the kernelcache is the profile's build and every TrustCache the IPSW names is there, and
    packs only those TrustCaches. The kernel written above is 26C91's with 26C91's TrustCaches; the
    message is gone.
  - 10-bit targets and textures (bundle mali46): `mfmali_pixel_format` knows MTLPixelFormat 90 and 94
    (`R10G10B10A2`/`B10G10R10A2`, blendable in `pan_format.c`). The clock digits' passes sampled format 94
    and ran on the CPU (65 passes after a start, then a trickle). With mali46 no pass of the login window
    runs on the CPU for a format any more (47 CPU passes, all while pipelines compiled), and the clock is
    drawn correctly (PiKVM).
    - Not checked: long runs, a target on read-only memory (it would fault in the GPU and fail the pass).
  - Pipeline dumps now carry the colour target formats ("MFPIPE02"): the session's second uber-shader
    variant renders to format 80 (BGRA8) instead of 115; both are in the cache of bundle mali40.
  - Passes that still run on the CPU in steady state: textures of format 94 (BGR10A2Unorm) are not in
    `mfmali_pixel_format` (36 passes at the login window).
  - Still open: the kernel waits for every job with `kpi_IODelay` steps (`rk3568_vo::poll`), so a CPU core
    busy-waits while the GPU renders (WindowServer 81 % at the login window). The first
    `fixed_vert_lph_spc/fixed_frag_lph_cpf` 1080p pass after boot failed once with exception 0x04 on two of
    three boots.

## macOS 27.3 (26C62)

**Boots on the ROCK to the login window (2026-12-21); validated on the board (user report, 2026-12-22).** What a further release needs:
[NEW-MACOS-RELEASE.md](NEW-MACOS-RELEASE.md).

The kernel-side toolchain supports 26C62 alongside 26B131. Everything version-specific lives in
[`malum-xlate/kernel_builds.py`](../malum-xlate/kernel_builds.py); each entry carries the
instruction expected at every site, so a mismatched kernel is refused instead of patched.

Derivation (from the shipped kernelcache, no guessing):
- `__TEXT_EXEC` 0xFB0000/0x28F8000 identifies the build; 26B131 uses 0xF94000/0x28D0000.
- Exported and local symbols gave the anchors: `_corecrypto_kext_start` (+0x6c/0x41c/0x430),
  `com_apple_driver_FairPlayIOKit::start` (+8), `_hw_crypt`, the `_aes_*` routines used by
  `_hw_crypt`, `_IOFindBSDRoot` (the `bsd_init` call), and the per-kext Apple/GIC entry points.
- Unexported sites were located by instruction neighbourhoods with PC-relative fields masked:
  `sleh_synchronous` (hook, fallback and return blocks), `sleh_fiq`, `sleh_irq`,
  `pe_fiq_init`, and the CSR bootstrap (`/chosen/asmb/lp-sip0` reference). The CSR global is the
  ADRP target of the bootstrap's `str wzr` (`0x7956858` in 26C62).
- The kext suite moved into free FairPlayIOKit cipher space after its live support functions
  and around the EL1 shim: RO `0x8d29000` (0x57000), RX `0x8db5b90` (0x6f000),
  RW `0xad8e270` (0x6000). FairPlay is still disabled through its start patch, so its cipher
  bodies are dead; no live symbol starts inside these slots (host test).

Host result for 26C62 (macOS 27.3 IPSW): 539,372 instructions translated (FIPS=3, FairPlay=1),
the shim and 390 KPIs inject, the ROCK suite links with 67,705 B RO / 127,456 B RX / 9,552 B RW,
and `malum_pack.py` emits a 78.87 MiB image from 10 TrustCaches (19,941 entries). The boot logo
is the 26C62 `applelogo@2x~mac-USBc.im4p` (152x186, SHA-256 `0c927d54…`). The diagnostic BOOT
profile uses the 32-byte token `ROCK3A-MALUM-26C62-BOOT-V2-LOG\n\n`.

Deliberate behavior: for every supported build the image builder replaces
`/usr/libexec/cc_fips_test` with `/usr/bin/true` and keeps the original as `cc_fips_test.orig`.
The self-test hashes code pages that Malum translated, and launchd restarts when it fails, so the
replacement is part of the port and not a limitation.

First boot on the ROCK needed four fixes the host checks could not see: per-build EL1 shim and EL2
addresses (`77b976a`), the `R3ID.TXT` file on BOOT (`d55e651`), the WindowServer Metal opt-in in the image
(`4f9184d`), and the larger `IOMobileFramebufferLegacy` plus the 0x830-byte swap records (`b7c946c`).
Details in [NEW-MACOS-RELEASE.md](NEW-MACOS-RELEASE.md).

Limitations:
- Plaintext digests for the decrypted 26C62 images are not pinned yet. The AEA archives are
  authenticated through the manifest and `/usr/bin/aea`, and the computed digest is stamped for reruns.
- `mobileactivationd` is force-enabled on 27.3 and aborts without a SEP (`Failed to retrieve OIC: 2`);
  images since this change replace it with `/usr/bin/true`. `DumpPanic` aborts once per boot because no
  NVMe panic-log namespace service exists. `lsd` runs at high load after boot.

## macOS 27.3.1 (26C91)

The 26C91 kernelcache is 26C62's XNU (`xnu-13432.61.2`, built Nov 14): segments, entry and every pinned
site are identical; 316 words differ, all in `LC_UUID` and in the base64 code-signature hashes of the kext
plists in `__PRELINK_INFO`. `kernel_builds.B26C91` therefore copies 26C62 and `detect()` decides between
builds with the same layout by `LC_UUID`. Host BOOT build on Linux (2026-12-22) completed for 26C91.
**27.3.1 is the base for new images and validated on the board (user report, 2026-12-22)**; no board log of
that run is in the project yet.

## Hardware assumptions: what the boots showed

Assumptions made before the first boot, and what the boots since 2026-12-20 (26B131) showed:

| Assumption | Result |
|---|---|
| U-Boot leaves PCIe3x2 trained and powered across `booti`. | Holds: the root file system comes from NVMe on every boot. |
| BL31 leaves the redistributors awake and Group 1 Non-secure enabled, and its PSCI accepts `core << 8` targets. | Holds: all 4 CPUs come up (after the reset-vector fix of run 6, `and x0, x15, #0xff00`). |
| AppleARMGICv3 works with a 4-frame redistributor region on the GIC-600. | Holds for timers and SGIs. Device interrupts are not used: every driver polls. |
| The `pl031-rtc` and MSI-frame stand-ins are enough for `bsd_init` and AppleARMGICv3. | Holds: userspace starts; the HYM8563 registers later (`rtc+`). |
| RK3568 PCIe DMA reaches all of `[0x02F04000, 0xEF800000)` with identity addresses. | No failure seen, but not tested across the whole range. |
| The userspace shim covers the Cortex-A55 instructions (the Pi 5 work was done on A76). | WindowServer, loginwindow, SecurityAgent and the login run; no fault has been traced to it. Not a complete coverage proof. |

Still not tried on hardware: 8 GB boards, other U-Boot builds, long-term stability
beyond hours.
