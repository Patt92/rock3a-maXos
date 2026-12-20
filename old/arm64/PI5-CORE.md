> Current: unmodified Apple Big Sur Bash/echo/ls pass on a PAuth-capable reference CPU. See ARM-BIGSUR.md and logs/bigsur-arm64-userspace-acceptance.json. Pi5 A76 still runs only our diagnostic init; native16KiB Pi3 is not accepted. Earlier checkpoints below are historical.

> Current checkpoint: HFS+ root and own static ARM64 PID 1 pass on Pi5-core. See ARM-RUNTIME.md and logs/pi5-userspace-acceptance.json. Earlier pthread-blocker sections below are historical. Pi3 userspace regression remains open.

# Pi 5 core development model and Darwin platform attachment

2026-10-28. The platform now attaches on both the preserved QEMU Pi 3 control and a custom Cortex-A76 model with Pi 5 core interface addresses. The latter is a development approximation, not a complete BCM2712/Pi 5 emulator.

## Verified result

Two independent cold QEMU runs, `pi5-core-03-cold-b` and `pi5-core-03-cold-c`, run the same real ARM64 kernel and reach:

    RavynBCMPlatform: published CPU and SoC device-tree nubs
    RavynBCMPlatform: attached to ravyn,pi5-core
    RavynBCMPlatform: finalized 1 discovered/capped CPUs
    ...
    bsd_init: calling psem_lock_init
    panic: pthread kernel extension not loaded (function table is NULL).

The missing-platform panic and empty built-in-personality parsing error are gone. The new platform class uses normal IOKit matching and IODTPlatformExpert's real device-tree nub publication. It does not bypass IOPanicPlatform or fabricate hardware-driver success. CPU count initialization happens after platform setup, releasing the commpage wait only when the platform is ready.

Live kernel variables in both runs report `mem_size`, `gPhysSize`, and `max_mem` = `0x200000000` (8 GiB), `page_size` = `0x4000`, `page_shift` = 14 (16 KiB software pages). Free-page counts in the serial log therefore must not be multiplied by 4096. Hardware bootstrap tables still use the build's 4 KiB translation granule.

The new GICv2 handler receives actual non-secure physical timer PPI30 interrupts, acknowledges them, dispatches XNU's real timer handler, and sends EOI. Kernel counters reached 247 and 246 respectively before the later pthread panic. Traces show IRQ entry and exception return. These are bounded boot checks, not sustained timer/preemption stress acceptance.

A separate own-code model control first verifies actual GICv2 PPI30 exception delivery and EOI, then prints an explicitly non-Darwin success marker and exits via semihosting. The Darwin runs do not enable semihosting.

Authoritative evidence: `logs/pi5-platform-acceptance.json`, `logs/pi5-core-03-cold-{b,c}.json`, matching `-miniuart.raw`, `-trace.log`, `-memory-tree.txt`, `logs/pi5-gic-control.json`, and `images/pi5-core-03/inputs.json`.

## What matches the Pi 5, and what does not

| Component | Development model |
| --- | --- |
| CPU | Four emulated Cortex-A76 cores; MPIDR affinities 0, 0x100, 0x200, 0x300 |
| Active Darwin CPUs | One, explicitly capped by `cpus=1`; SMP startup remains unimplemented |
| RAM | 8 GiB mapped at physical 0; kernel independently confirms the full size |
| GIC | GICv2, 512 interrupt IDs; distributor 0x107fff9000, CPU interface 0x107fffa000 |
| Debug UART10 | Actual PL011 emulation at 0x107d001000, SPI121 |
| Architectural timer | 54 MHz configured counter, actual PPI30 delivery verified |
| Boot | Our EL2-to-EL1 handoff and Apple-format boot arguments/device tree; no Pi EEPROM/VideoCore firmware chain |
| PCIe, storage and RP1 | Unimplemented BCM2712/RP1 devices; inherited virtual-only peripherals are not Pi hardware |
| Graphics | No VideoCore VII, HDMI or hardware acceleration |
| Timing and clocks | Functional TCG CPU model; a 2.4 GHz device-tree value does not imply cycle-accurate CPU timing |
| Board power, reset, GPIO, USB, Ethernet | No claim of native Pi 5 implementation |

QEMU upstream 11.1.2 provides Pi boards through Pi 4, but no Pi 5 machine. We added the explicitly named `ravyn-pi5-core` machine to a local pinned source checkout. It inherits QEMU's virtual platform infrastructure, moves virtual-only MMIO out of low RAM, and overrides the core interfaces above. It is useful for portable A76/GIC/PL011 kernel development; it cannot validate an RP1, SD controller, PCIe or graphics driver that has no emulated counterpart.

The 54 MHz counter is explicit and captured through CPU QOM properties. Real hardware firmware state must be read and validated on the eventual board; the kernel should not assume a frequency solely from this model.

## Fixes needed beyond platform attachment

- Increased this bring-up target's bootstrap page-table reservation from eight to 32 hardware pages. Eight GiB exceeded the old allowance and table allocation overwrote live bootstrap mappings. Corrected the associated check to compare pages with pages, preserving the assertion.
- Restricted the Pi 3's hard-coded local timer-router write to Cortex-A53; on the A76 model that old physical address is RAM.
- Added a polled PL011 console selected by the supplied device tree, retaining the Pi 3 mini-UART control. Corrected the Pi 3 GPIO function-select read to read the register value.
- Added early GICv2 mapping/initialization and timer dispatch. Other interrupt sources remain disabled until they have real driver ownership; this is not a general peripheral interrupt-controller port yet.
- Corrected the custom QEMU GIC PPI connection indices after enlarging its interrupt count. A standalone exception-delivery control caught this bug; Darwin subsequently recorded real timer IRQs.
- Fixed a QMP socket-listen race in the evidence runner. Failed harness attempts were preserved; accepted runs include complete command, memory and CPU state captures.

No accepted x64 kernel, cache, VMware executable or VM disk was rebuilt or modified for these ARM experiments. Shared source changes are reviewable in `docs/*.patch` and architecture/board guards preserve x64 behavior; no new x64 runtime regression claim is made.

## Reproduction and provenance

- QEMU repository: https://github.com/qemu/qemu
- Tag v11.1.2; actual checked-out commit `4fc49f46dc95d4a27de2509e7fceb2931e91faeb`.
- Final patch: `docs/qemu-pi5-core.patch`; SHA256 in the acceptance JSON.
- Built executable: `build/qemu-pi5-core/qemu-system-aarch64`; SHA256 `2844d5943c32910de7c2b3bf1778819c4fce4f8e65f3605e6a33bda96f4b5a79`.
- Kernel: `images/pi5-core-03/kernel.arm64.macho`; SHA256 `542ee8937d097ba0f631895820303eb1f28111b13dd0db9a7473b3aac224892d`.
- Kernel source patches preserve the earlier ARM portability fixes described in README.md.

The QEMU source is under `tools/qemu-source`, with the separate output under `build/qemu-pi5-core`. Configure from that build directory using the source's `configure`:

    --target-list=aarch64-softmmu --disable-werror --disable-docs --disable-gtk --disable-sdl --disable-vnc --disable-opengl --disable-curl --disable-slirp --disable-capstone --disable-debug-info

Then, from `/mnt/build/ravynOS`:

    python3 arm64/tools/build-qemu-pi5.py
    python3 arm64/tools/build-kernel.py build
    python3 arm64/tools/test-pi5-uart.py
    python3 arm64/tools/test-pi5-gic.py
    python3 arm64/tools/prepare-pi3-kernel.py --board pi5-core --name NEW_INPUT
    python3 arm64/tools/run-pi3-probe.py --name NEW_PROBE --image-dir /mnt/build/ravynOS/arm64/images/NEW_INPUT --handoff handoff.img --boot-args boot-args.bin --seconds 5

The historical generator name is retained because the Pi 3 control remains supported. For Pi5-core, it supplies four real core nodes but caps active Darwin execution to one, uses 8 GiB boot memory, PL011/GIC tuples and the model's counter frequency. The runner uses QEMU's generic loader for our raw handoff, avoiding Linux image autodetection, and keeps QEMU's own FDT away from loader/kernel addresses. It captures actual QOM properties and physical kernel state before quitting only its own QEMU instance.

`validate-pi5-platform.py` checks the saved accepted runs. It explicitly requires the real next pthread panic; it does not label a shell or successful OS boot as achieved.

Primary references used for model design:

- https://www.qemu.org/docs/master/system/arm/raspi.html
- https://www.qemu.org/docs/master/system/arm/virt.html
- https://github.com/raspberrypi/linux/blob/rpi-6.12.y/arch/arm64/boot/dts/broadcom/bcm2712.dtsi
- https://www.raspberrypi.com/documentation/computers/processors.html
- https://github.com/rsta2/circle/blob/master/lib/timer.cpp

## Next concrete work

The next stop is the real `pthread_init` check in BSD initialization. Source is present under `src/ravynos/Kernel/Extensions/pthread`: `kern_init.c`, `kern_support.c`, `kern_synch.c`; `pthread_start` calls `pthread_kext_register` with the real function table. Build and register the actual ARM runtime through a correct static-component/KEXT startup path. Do not replace that check with a fake table or suppress the panic. Then inspect the next dependency before adding storage/root filesystem and compatible ARM PID1/userspace.

Separately, native SMP, sustained timer tests and the real Pi 5 firmware/memory reservation/device path remain gates. A serial shell, when reached, will not establish macOS arm64e userspace compatibility.