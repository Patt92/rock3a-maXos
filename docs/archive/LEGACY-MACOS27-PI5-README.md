# `arm64/macos27-pi5` — macOS 27.2.1 Golden Gate (`26B131`) Bare-Metal Raspberry Pi 5 Toolchain

> **Status:** Active WIP — **Boot 56 verified** on physical 4-core Raspberry Pi 5 (`BCM2712`, 8 GB, `HCR_EL2.VM = 0`) with full Aqua desktop, 0 crashes, and 0 Metal stubs.

This directory contains the complete open-source pipeline, Pure-EL1 `arm64e` + GICv2 shim, EL2 boot stub, freestanding C++20 Raspberry Pi 5 driver suite (`pi5_kext`), offline Metal AIR → VideoCore VII QPU shader compiler (`air2v3d`), and packaging/boot tools used to run stock Apple **macOS 27.2.1 (`26B131` / `vma2`)** on bare-metal **BCM2712** silicon.

No proprietary Apple binaries, IPSWs, kernelcaches, or TrustCaches are included in this directory.

---

## Directory & File Reference

### 1. IPSW Inspection & Kernelcache Translation
| File | Purpose |
|---|---|
| [`probe_macos27_ipsw.py`](probe_macos27_ipsw.py) | Range-downloads `kernelcache.release.vma2`, DeviceTrees, Restore RAMDisk, and TrustCaches from Apple's official CDN (or inspects a local IPSW). |
| [`fetch_macos27_rootfs.py`](fetch_macos27_rootfs.py) | Extracts and unpacks the macOS 27.2.1 OS rootfs (`141-12228-174.dmg.aea`) and `Cryptex1,SystemOS` (`141-12293-176.dmg.aea`). |
| [`dmg_to_raw.py`](dmg_to_raw.py) | Converts Apple UDIF `.dmg` images (ZLIB / LZFSE / RAW / ZERO) to raw GPT/APFS disk images. |
| [`audit_vma2.py`](audit_vma2.py) | Automated ISA / PAC / SPTM / TXM / sysreg census across `vma2`, `mac13g` (M1), `mac17p` (Neo), and `mac18g` (M6). |
| [`xlate_vma2_kc.py`](xlate_vma2_kc.py) | Statically rewrites all **538,696** `arm64e` / ARMv8.3+ instructions in `vma2`'s `__TEXT_EXEC` 1-to-1 in place to ARMv8.2-A (~1.5 s) plus `corecrypto` FIPS hash & `FairPlayIOKit` init patches. |

### 2. Pure-EL1 `arm64e` + GICv2 Shim & Boot Patchers (`HCR_EL2.VM = 0`)
| File | Purpose |
|---|---|
| [`ravyn_arm64e_el1_shim.c`](ravyn_arm64e_el1_shim.c) | **5.1 KiB** pure-RX EL1 shim injected into disabled `FairPlayIOKit` space: Tier-1 page-once userspace `arm64e` / `FEAT_ECV` / `FEAT_DIT` rewriter, Tier-3 `LDRAA`/`LDRAB` (with PAC-bit stripping), `LDAPUR`/`STLUR`, `FEAT_SHA3`, `FEAT_JSCVT`, and all 5 `AppleARMGICv2` runtime fixes. |
| [`inject_el1_shim.py`](inject_el1_shim.py) | Compiles and injects `ravyn_arm64e_el1_shim.c` into `vma2`, hooks `sleh_synchronous` (`ESR_EC == 0`) & `sleh_irq` / `sleh_fiq`, and applies the portable non-Apple ARM64 patches (GICv2m `MSI_TYPER`, `IOPCIFamily` cap-walk, unauthenticated APFS root, `AppleImage4` ignition `ENOENT`, `cs_validate_page` shared-page pass). |
| [`patch_boot12_tc.py`](patch_boot12_tc.py) | TrustCache v2 unconstrained merger & custom CDHash injector helper. |
| [`patch_boot26_full.py`](patch_boot26_full.py) | SEP-less `AppleKeyStore` / `AppleVPKeyStore` / `xART` bring-up patches enabling `loginwindow`, `WindowServer`, and `gui/501` agents without physical SEP/OTP silicon. |

### 3. Bare-Metal Pi 5 EL2 Boot Stub & Netboot Packer
| File | Purpose |
|---|---|
| [`vma2_el2.S`](vma2_el2.S) / [`vma2_el2.c`](vma2_el2.c) | **9.8 KB** 4-core SMP EL2 boot stub (`HCR_EL2.VM = 0`): secondary-CPU Non-Cacheable handoff PoC flush, BCM2712 Aff1 (`target << 8`) `PSCI_CPU_ON` relay to `atf@0`, SMP-safe `WFx` IRQ/SGI wake relay, and the 3 Apple `vma2` boot HVCs (`0xc1000000/1/f0`). |
| [`pack_pi5_vma2.py`](pack_pi5_vma2.py) | Builds the bare-metal Raspberry Pi 5 TFTP image (`kernel_2712.img` with 64-byte `ARM\x64` header), flattens the Apple DeviceTree (`54 MHz` timer, `ARM,gicv2`, RP1 PL011 UART, `pl031-rtc` → `SYS_TIMER`), and merges 1-module TrustCache v2 (`--extra-bins` supports thin + universal Mach-O slices). |
| [`config.pi5.txt`](config.pi5.txt) | Verified Raspberry Pi 5 `config.txt` (RP1 UART0, PCIe Gen 3 ready, quiet `30°C–48°C` Active Cooler curve, `2.7 GHz` ARM / `1.0 GHz` V3D clocks). |

### 4. Freestanding C++20 Raspberry Pi 5 Kernel Driver Suite (`pi5_kext/`)
Compiled with `-std=c++20 -O2 -Wall -Wextra -Werror` and injected cleanly into dead `FairPlayIOKit` space (`ravyn_pi5=1` boot-arg activates hardware init):
- [`pi5_kext/gen_vma2_kpi.py`](pi5_kext/gen_vma2_kpi.py) & [`pi5_kext/vma2_kpi.hpp`](pi5_kext/vma2_kpi.hpp) — Auto-resolves 50 macOS 27.2.1 XNU KPIs and 38 IOKit vtable layouts directly from `vma2`.
- [`pi5_kext/build_pi5_kext.py`](pi5_kext/build_pi5_kext.py) & [`pi5_kext/ravyn_pi5_entry.cpp`](pi5_kext/ravyn_pi5_entry.cpp) — Builds and injects the driver suite right before `_IOFindBSDRoot`.
- [`pi5_kext/vc_mailbox.hpp`](pi5_kext/vc_mailbox.hpp) / [`vc_mailbox.cpp`](pi5_kext/vc_mailbox.cpp) — BCM2712 VideoCore Property Mailbox (clocks, board revision, temperature, framebuffer allocation) + `82°C`/`72°C` thermal protection watchdog.
- [`pi5_kext/sdhci_bcm2712.hpp`](pi5_kext/sdhci_bcm2712.hpp) / [`sdhci_bcm2712.cpp`](pi5_kext/sdhci_bcm2712.cpp) — `RavynPi5SDHCI` `IOBlockStorageDevice` (`50 MHz` 4-bit High-Speed microSDXC, `ravyn_sdhci_rw=1` for read-write APFS).
- [`pi5_kext/v3d71_hw.hpp`](pi5_kext/v3d71_hw.hpp) / [`v3d71_hw.cpp`](pi5_kext/v3d71_hw.cpp) — Broadcom VideoCore VII (`V3D 7.1.7`) power/reset, 4 GiB flat MMU, BO allocator, TFU (`3.4 GB/s`), CLE (`CT0`/`CT1`), and CSD (`246.4 GFLOPS` FP32).
- [`pi5_kext/ravyn_v3d_service.hpp`](pi5_kext/ravyn_v3d_service.hpp) / [`ravyn_v3d_service.cpp`](pi5_kext/ravyn_v3d_service.cpp) — `RavynV3DAccelerator` (`IOGPU` subclass) and `IOAccelV3DUserClient`.
- [`pi5_kext/display_bcm2712.hpp`](pi5_kext/display_bcm2712.hpp) / [`display_bcm2712.cpp`](pi5_kext/display_bcm2712.cpp) — `RavynPi5Display` + `IOBootFramebuffer` scanout & zero-copy user mapping.

### 5. Metal Bundle, Shader Compiler (`air2v3d/`), QEMU Harnesses & On-Target Tools
| File / Directory | Purpose |
|---|---|
| [`build_metal_bundle.py`](build_metal_bundle.py) / [`build_metal_v3.py`](build_metal_v3.py) | Cross-compiles [`../../pico-pi5-bmc/host/RavynV3DMetal.m`](../../pico-pi5-bmc/host/RavynV3DMetal.m) into a Universal Fat (`arm64` + `arm64e`) ad-hoc-signed `RavynV3DMetal.bundle`. |
| [`air2v3d/`](air2v3d/) | Clean-room C++20 Apple Metal AIR (`.metallib` `MTLB` / LLVM bitcode) → Mesa NIR → Broadcom VideoCore VII **V3D 7.1.7 QPU** shader compiler (`33/33` `SkyLightShaders.air64.metallib` shaders compiled offline at 4× occupancy, 0 spills). Build with `MESA_SRC_DIR=/path/to/mesa` via CMake (`air2v3d/CMakeLists.txt`). |
| [`boot_vma2_qemu.py`](boot_vma2_qemu.py) / [`boot_vma2_pcie.py`](boot_vma2_pcie.py) | Reproducible QEMU `-cpu cortex-a76` (`--gicv2` or GICv3, with PCIe ECAM + VirtIO-blk) bring-up harnesses for rapid iteration before deploying to physical Pi 5 hardware. |
| [`apfs_grow.c`](apfs_grow.c) | On-target macOS tool for online APFS container resizing (`APFSContainerResize`). |
| [`fb_inspect.c`](fb_inspect.c) / [`metal_probe.m`](metal_probe.m) | On-target framebuffer and `MTLCreateSystemDefaultDevice()` verification probes. |

---

## Building `air2v3d` (Standalone Offline Shader Compiler)

Requires LLVM (development headers + `llvm-config`) and a built Mesa tree (`broadcom` / `v3d` Gallium/Vulkan compiler archives):

```bash
cd arm64/macos27-pi5/air2v3d
cmake -B build \
  -DMESA_SRC_DIR=/path/to/mesa \
  -DMESA_BUILD_DIR=/path/to/mesa/build
cmake --build build -j
ctest --test-dir build --output-on-failure
```

---

## See Also
- **[../../MACOS-27-PI5-PORTING-GUIDE.md](../../MACOS-27-PI5-PORTING-GUIDE.md)** — Full milestone-by-milestone architecture, hardware discoveries, and Boot 56 verification log.
- **[../../ROADMAP.md](../../ROADMAP.md)** — What's left (P0–P3 WIP roadmap).
- **[../../pico-pi5-bmc/README.md](../../pico-pi5-bmc/README.md)** — Automated Pico WH BMC wiring & Gigabit TFTP netboot server.
