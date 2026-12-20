# Raspberry Pi 5 emulation and firmware research

**Research date:** 2026-10-30  
**Target:** Raspberry Pi 5 Model B, 8 GB (BCM2712 + RP1)  
**Question:** How closely can QEMU simulate this board for ravynOS/Darwin work, and can the official Pi firmware run?

## Executive finding

Upstream QEMU currently documents Raspberry Pi machines only through Pi 4. Our local machine named **ravyn-pi5-core** is a useful development approximation built on QEMU’s generic Arm virtual platform. It models four Cortex-A76 CPU objects, 8 GiB RAM, GICv2, a PL011 debug UART and a working architectural timer. The accepted Darwin profile still uses one CPU and direct kernel loading. It does not emulate the Pi EEPROM boot flow, BCM2712 storage, PCIe/RP1, USB, Ethernet, VideoCore VII, HDMI or board power controls. It is a kernel-core test target, not a full Pi 5 simulator or hardware boot. [QEMU’s current Raspberry Pi board list](https://gitlab.com/qemu-project/qemu/-/raw/master/docs/system/arm/raspi.rst); local detail: [PI5-CORE.md](PI5-CORE.md).

**Running the published Pi 5 EEPROM firmware is possible in principle, but it is not a drop-in BIOS setting.** Raspberry Pi publishes precompiled EEPROM images; the first-stage Boot ROM is mask ROM embedded in the SoC and the public documentation describes its boot contract rather than providing its source/binary. A meaningful firmware run needs the right reset state and enough hardware for firmware to initialize memory, clocks, boot media, PCIe/RP1 and the kernel handoff. [Pi boot flow](https://www.raspberrypi.com/documentation/computers/raspberry-pi.html), [Pi security architecture](https://www.raspberrypi.com/documentation/security/security-architecture.html), [rpi-eeprom repository](https://github.com/raspberrypi/rpi-eeprom).

**Recommendation:** keep the existing core profile stable; build a separate BCM2712/RP1 machine; validate it first with upstream Raspberry Pi Linux; then try the official EEPROM image in an isolated firmware profile. This separates kernel progress, hardware-model progress and firmware execution.

## What “as close to 1:1” can mean

Cycle-accurate equivalence would require the exact Cortex-A76/DSU implementation, LPDDR4X controller and timings, board revision, PMIC, EEPROM, PCIe fabric, RP1, VideoCore VII, PHYs, thermal and power behavior. QEMU TCG is functional system emulation rather than timing-accurate simulation. Exact electrical/analog behavior and manufacturing variation are impractical goals.

A useful target is **driver-visible functional fidelity**: CPU feature IDs and MPIDR layout; boot-time memory map and reservations; exact MMIO/interrupt/DMA topology; device IDs and register semantics; boot arguments and device tree; firmware behavior visible to the kernel. For devices outside scope, model absence honestly instead of returning fake success. A physical Pi 5 is still the reference for silicon-specific values.

## Hardware map that matters

| Block | Real Pi 5 | Local ravyn-pi5-core |
|---|---|---|
| CPU | BCM2712, four Cortex-A76 cores, up to 2.4 GHz | Four QEMU A76 CPU objects; Darwin is capped at one active CPU. TCG does not reproduce real frequency, cache timing or DSU behavior. |
| CPU features | A76 implements Armv8.2-A plus selected later extensions | Local A76 CPU model lacks PAuth. Current Apple arm64e tests instead use a Neoverse-V1 reference profile with PAuth. |
| Memory | 8 GB LPDDR4X in this target; firmware fills memory data in the Pi DT | 8 GiB is mapped at physical zero for direct kernel experiments. No modeled LPDDR controller, board initialization or firmware-created reservation map. |
| Interrupts/UART | BCM2712 DT identifies GIC-400; Pi 5 debug UART is UART10 | GICv2, PL011 at 0x107d001000/SPI 121 and architectural timer IRQ delivery are implemented and tested. Other device IRQs are absent. |
| Boot | Boot ROM + SPI EEPROM bootloader; Pi 5 loads the kernel directly and does not use a boot-partition start.elf | Our loader enters the Darwin kernel directly. No ROM/EEPROM execution, SPI flash, OTP or stock bootloader state. |
| PCIe | BCM2712 has multiple root complexes; the internal RP1 path uses four lanes, while the external connector is one lane | No real BCM2712 PCIe host or RP1 endpoint. |
| RP1 | Separate southbridge with GPIO, USB, Ethernet, low-speed buses, CSI/DSI, DMA, clocks, SRAM and two Cortex-M3 management cores | Not present. |
| Display/GPU | VideoCore VII, display/HDMI blocks and firmware-managed hardware | No VideoCore VII, HDMI or hardware acceleration; currently serial-first. |

The four-lane RP1 connection and one-lane external connector are separate interfaces. The RP1 datasheet describes a PCIe endpoint, two M3 management processors, shared SRAM and bus-master access, plus the external I/O controllers. Treating RP1 as a single GPIO register block would not be adequate. [BCM2712 DTS](https://github.com/raspberrypi/linux/blob/rpi-6.18.y/arch/arm64/boot/dts/broadcom/bcm2712.dtsi), [Pi 5 board DTS](https://github.com/raspberrypi/linux/blob/rpi-6.18.y/arch/arm64/boot/dts/broadcom/bcm2712-rpi-5-b.dts), [RP1 DTS](https://github.com/raspberrypi/linux/blob/rpi-6.18.y/arch/arm64/boot/dts/broadcom/rp1.dtsi), [RP1 peripherals datasheet](https://datasheets.raspberrypi.com/rp1/rp1-peripherals.pdf).

The upstream Pi 5 DT marks its memory node as filled by the bootloader. It enables the RP1 target through PCIe and describes the relevant address/DMA windows. Recent 2712 firmware notes also describe separate D0 stepping DT handling. The selected 8 GB board revision, EEPROM version and DTB must be pinned; “Pi 5” alone is not one stable machine profile. [Pi 5 DTS](https://github.com/raspberrypi/linux/blob/rpi-6.18.y/arch/arm64/boot/dts/broadcom/bcm2712-rpi-5-b.dts), [2712 EEPROM release notes](https://github.com/raspberrypi/rpi-eeprom/blob/master/firmware-2712/release-notes.md).

## Firmware feasibility

### Boot ROM

The BCM2712 first-stage ROM is burned into the SoC. There is no public ROM image to pass to QEMU. Model its documented contract: reset path, OTP/board values, recovery/EEPROM selection, signature decision and handoff. Call this a behavioral ROM model; do not claim to execute the physical silicon ROM.

### EEPROM bootloader

The official rpi-eeprom repository supplies precompiled BCM2712 EEPROM images and tools to inspect/configure/sign them. Pi 5 uses EEPROM firmware and loads a kernel; it does not load start.elf from the boot partition. [Raspberry Pi configuration docs](https://www.raspberrypi.com/documentation/configuration/computers/raspberry-pi.html), [rpi-eeprom repository](https://github.com/raspberrypi/rpi-eeprom), [official software sources](https://www.raspberrypi.com/documentation/computers/software-sources.html).

Static inspection for this research:

- Downloaded the official current-tree 2026-10-29 image, 2,097,152 bytes. SHA256: 9bfcde315d1ad1fb4592de52c785f9c5f365481ee5fa660eb208f06561ed919a.
- Source URL, retrieval timestamp and handling are in downloads/pi5-emulation-research-20261030/manifest.json. The image was inspected as data only; it was not executed or flashed.
- Parsed the EEPROM container structure using the official rpi-eeprom-config source. The allowlisted bootcode.bin and bootsys payloads were extracted, along with version metadata. bootcode.bin SHA256: 8c626ccc330c891a52c0ace0e71396743fe940e0b7aa01f157b5c5f7b9bf2884. bootsys SHA256: 33804892a1aa15224fea37143ed33f06971053f11a4c8dcfde58dc2831d8c306.
- The payload files are raw binary data rather than standard ELF files; this does not establish their instruction set or execution domain. The EEPROM also contains compressed sections and recognizable boot-error strings. We have not disassembled or run any firmware component.

A later experiment should first identify which core executes each payload and what reset, OTP and peripheral assumptions it makes. The current model begins at a custom A76 kernel handoff and has no EEPROM SPI device. Adding a firmware file to that machine would not make it boot firmware.

### VideoCore and RP1

Raspberry Pi’s documentation classifies its firmware repository as closed source. The RP1 hardware has its own management-core boot path and peripheral fabric. Before attempting to execute these firmware components, identify the blob formats and required core state. Otherwise implement the documented register behavior in QEMU and keep any firmware-execution claim for a later, independently measured milestone. [RP1 datasheet](https://datasheets.raspberrypi.com/rp1/rp1-peripherals.pdf), [Raspberry Pi software sources](https://www.raspberrypi.com/documentation/computers/software-sources.html), [2712 firmware notes](https://github.com/raspberrypi/rpi-eeprom/blob/master/firmware-2712/release-notes.md).

## CPU-feature conflict with Apple arm64e

Arm’s Cortex-A76 TRM lists Armv8.2-A and selected later extensions, but does not list Pointer Authentication. The local QEMU Cortex-A76 feature model also reports PAuth absent. Our Big Sur Apple userspace result uses a Neoverse-V1 PAuth reference CPU, not a strict A76 profile. [Arm Cortex-A76 TRM](https://documentation-service.arm.com/static/5f562083235b3560a01e03bc).

QEMU documents a TCG PAuth feature. Enabling it could help run Apple arm64e while retaining the Pi-like peripheral model, but it creates a deliberate CPU extension beyond the modeled A76. For physical Pi 5 work, read ID_AA64ISAR1_EL1 on the actual board before deciding. If the CPU lacks PAuth, options include software emulation of PAC instructions and key semantics, translation, or targeting software that does not require arm64e. This needs a separate ABI/security design and performance test. It is a serious compatibility gate, not proof the whole project is impossible. [QEMU TCG CPU features](https://www.qemu.org/docs/master/system/arm/cpu-features).

## Recommended model structure

Keep explicit profiles:

1. **ravyn-pi5-core:** preserve the current fast, direct-kernel development model and its limitations.
2. **ravyn-bcm2712:** new dedicated QEMU board model for exact Pi physical addresses, CPU topology, memory/FDT, BCM2712 controllers, PCIe and RP1.
3. **ravyn-bcm2712-pauth:** optional reference CPU profile with PAuth enabled under TCG. Label the CPU feature mismatch in every manifest.

The dedicated board should live in QEMU’s Arm board sources rather than growing the existing generic virt machine into a collection of Pi-specific conditions. Do not rewrite accepted direct-boot profiles while bringing up firmware.

## Phased implementation

### Phase 0 — Pin the exact board profile

Record 8 GB board revision/stepping, EEPROM hash/version, official DTB and kernel revision. If hardware is available, capture its live device tree, memory map, CPU ID registers, PCIe topology, UART/interrupt assignments, SD path and RP1 identity. Otherwise use upstream DTS/Linux as provisional ground truth.

**Gate:** a machine-readable profile ties each CPU, memory, IRQ, MMIO and boot value to a source.

### Phase 1 — Make the core model structurally honest

Create a separate board type, move only real Pi address windows into it, model FDT from the devices that exist, preserve the current reference target, then add CPU startup one core at a time.

**Gate:** CPU model/feature IDs, MPIDR, memory/FDT, UART, GIC and timer agree with the pinned profile. Darwin SMP remains a separate acceptance test.

### Phase 2 — Boot-media and behavioral ROM path

Implement reset/OTP state, EEPROM selection, supported boot-order branches, SPI flash reads, FAT/config parsing, kernel selection, memory reservations, DT edits and boot arguments. Begin with a behavioral ROM so boot logic is inspectable.

**Gate:** an upstream Pi 5 Linux kernel and root image boot through the model’s firmware contract and see the expected DT/hardware. This validates the board model, not Darwin compatibility.

### Phase 3 — BCM2712 devices

Implement exact GIC-400 routing, UART10, timers, clocks/resets, mailbox, SD/eMMC, GPIO/interrupt aggregation and the three PCIe root-complex paths/MSI as needed. Use upstream Linux drivers and DTS as executable references.

**Gate:** Linux sees the expected devices; serial, storage, interrupts, DMA and cold reset work with no virtio substitution in the strict profile.

### Phase 4 — RP1

Implement internal PCIe x4, endpoint config space/BARs, address translation, bus mastering/DMA and MSI; then model management-core boot and the peripherals needed by the target. Prioritize USB/input, storage, Ethernet, GPIO and low-speed buses before camera/display.

**Gate:** Linux enumerates RP1, drivers bind, DMA/interrupts work and device controls pass.

### Phase 5 — Run real EEPROM components

After identifying the executable format and required entry state, run the pinned official EEPROM image in its own profile. Model SPI/OTP/security/clock/memory and all demanded hardware; keep the behavioral-boot profile available for A/B diagnosis.

**Gate:** the official image selects and loads the intended kernel, and its output DT/boot args/memory ranges match the behavioral model. Until then, firmware execution is exploratory.

### Phase 6 — Graphics

Start with a documented software framebuffer/display path. Treat that as display compatibility, not VideoCore VII emulation. Add VideoCore/HDMI acceleration only if the firmware/register contracts and effort justify it.

**Gate:** profile states whether it uses software framebuffer, virtual GPU or actual VideoCore emulation; desktop interaction is measured.

### Phase 7 — Darwin and applications

Track PAuth, SMP, storage, filesystems, launchd/services, trust/Sandbox, networking, input, WindowServer and GUI applications independently. Only run Apple binaries on a profile whose CPU features are supported or whose missing features are explicitly emulated.

## Work estimate and practical ceiling

Planning order of magnitude: weeks to make a solid board/boot-media model from the current core; multi-week to multi-month work for a credible BCM2712 Linux control; a separate multi-month effort for RP1 PCIe, management cores and useful peripherals. Real EEPROM execution adds unknown reverse-engineering and hardware-compatibility work. VideoCore acceleration and cycle-accurate SDRAM/power behavior are the longest and least certain pieces. Complete 1:1 equivalence is not a realistic acceptance claim.

The feasible target is a functional BCM2712/RP1 model sufficient for one pinned Darwin configuration, with a behavioral ROM first and the official EEPROM image as a separate milestone. The current core model is a real foundation, but the accepted evidence does not yet show native Pi 5 firmware boot, real Pi peripherals, Apple launchd on A76, multi-core Darwin, a desktop or a physical Pi 5 run.

## Local evidence

- Existing model report: arm64/PI5-CORE.md
- Existing QEMU patch: arm64/docs/qemu-pi5-core.patch
- Pinned QEMU 11.1.2 commit: 4fc49f46dc95d4a27de2509e7fceb2931e91faeb
- Patched source: arm64/tools/qemu-source/hw/arm/virt.c
- EEPROM manifest: downloads/pi5-emulation-research-20261030/manifest.json
- EEPROM image and extracted blobs: downloads/pi5-emulation-research-20261030/
- No source, kernel, VM image or QEMU model code changed during this research. No guest tests or firmware execution were performed.
