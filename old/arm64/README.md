> [!IMPORTANT]
> **Active Flagship Track (December 2026 — WIP):** Bare-metal **Apple macOS 27.2.1 Golden Gate (`26B131`)** on physical 4-core **Raspberry Pi 5 (`BCM2712`, `HCR_EL2.VM = 0`)** has reached a full, unscrambled 16:9 Aqua desktop with 0 crashes and 0 Metal stubs (Boot 56). See **[macos27-pi5/README.md](macos27-pi5/README.md)**, **[../MACOS-27-PI5-PORTING-GUIDE.md](../MACOS-27-PI5-PORTING-GUIDE.md)**, and **[../ROADMAP.md](../ROADMAP.md)**.
>
> *The sections below preserve the earlier Darwin 19.6 / Big Sur (`11.6` / `20G165`) QEMU bring-up track for historical reference.*

> Historical checkpoint: unmodified Apple Big Sur Bash/echo/ls pass on a PAuth-capable reference CPU. See ARM-BIGSUR.md and logs/bigsur-arm64-userspace-acceptance.json. Pi5 A76 still runs only our diagnostic init; native16KiB Pi3 is not accepted. Earlier checkpoints below are historical.

> Current checkpoint: HFS+ root and own static ARM64 PID 1 pass on Pi5-core. See ARM-RUNTIME.md and logs/pi5-userspace-acceptance.json. Earlier pthread-blocker sections below are historical. Pi3 userspace regression remains open.

# Independent ARM64 Darwin VM track

Updated 2026-10-28. Active work is an independently built Darwin kernel in QEMU. Snapintosh is reference material, not the implementation. The x86-64 VMware backlog is preserved in ../X64-REMAINING.md; its accepted VM images were not modified by this experiment.

## Latest checkpoint: Pi 5 core model, platform attached

The earlier missing-platform panic is resolved. A custom QEMU Cortex-A76/GICv2/PL011 development model now boots the real kernel with 8 GiB and 16 KiB software pages. Normal IOKit platform attachment, device-tree nub publication and real timer IRQ dispatch pass on two cold runs. Four cores exist; Darwin is explicitly limited to one active core. The current stop is the missing real pthread kernel extension during BSD initialization. No root filesystem, shell or macOS ARM apps yet. RP1, native BCM2712 storage, graphics and board firmware are not emulated.

See [PI5-CORE.md](PI5-CORE.md) and logs/pi5-platform-acceptance.json for exact evidence, model fidelity, hashes and reproduction. The Pi 3 control still reaches attachment and the same later dependency panic.

## Earlier first-kernel checkpoint (superseded)

A real ARM64 Darwin 19.6.0 DEVELOPMENT kernel executes on QEMU's emulated Raspberry Pi 3 / BCM2837, Cortex-A53, with TCG. This is a virtual machine under Linux/WSL; it is not a Pi 5 hardware boot and is not native ARM virtualization on the x86 host.

The kernel enables the MMU, uses kernel virtual addresses, initializes real serial kprintf, physical/virtual memory, zones, the scheduler, Mach IPC, kernel threads, logging and the serial debugger, and reaches PE_init_iokit. A timer FIQ enters and returns in the captured trace; that is not full interrupt or timer qualification.

The earlier stop was:

    Error unserializing built-in personalities: OSUnserializeXML: unexpected end of buffer near line 1
    panic: Unable to find driver for this platform: "bcm2837".

There is no root filesystem, shell, graphical desktop, macOS ARM userspace, or Pi 5 support yet. Successful QEMU exit in probe JSON means the harness stopped its own VM, not that Darwin completed boot.

Evidence:

- logs/no-forced-kdp-01-miniuart.raw: genuine kernel banner and initialization transcript, ending in the platform panic.
- logs/no-forced-kdp-01.json: exact QEMU command and input metadata.
- logs/no-forced-kdp-01-registers.txt and -trace.log: CPU state and exceptions.
- images/no-forced-kdp-01/inputs.json: segment layout and artifact hashes.
- Kernel SHA256: a036c68e5b4b1194e12adbeb866a4d78e5740fd8695d3d4745a85439196e94bf.

## Work that got here

1. Isolated ARM object directories and helpers from the accepted x64 artifacts. The source tree is shared, with architecture-specific changes recorded in docs/*.patch.
2. Used host LLVM's AArch64 compiler and dsymutil because the bundled compiler supports only x86. Retained the Mach-O linker and compatible SDK content.
3. Added ARM-only public header and TargetConditionals overlays, fixed target selection in MIG, and kept genassym's legacy inline-assembly output compatible with its extractor.
4. Built actual ARM firehose and profile runtimes. Added a real bounded CXA destructor registry and ARM lifecycle hooks; host semantic tests passed earlier, while full kernel module lifecycle testing remains open.
5. Guarded Intel-only diagnostic registers, corrected an invalid named-memory-entry field assertion, and derived ARM constant segment bounds from the Mach-O header.
6. Loaded all Mach-O segments with zero-filled BSS, constructed Apple's flattened device tree and the ARM64 boot_args structure, and entered EL1 from the QEMU loader's EL2 state.
7. Placed boot arguments inside the initial mapped kernel region. Explicitly rebuilt every ARM object and support runtime for Cortex-A53 after modern Clang's default target emitted unsupported LSE instructions.
8. Supplied 64 bytes of host OS random entropy for the kernel's mandatory boot seed, corrected UART register tuple widths, and supplied the required /defaults device-tree node. These fixed real loader contract failures; entropy checks and memory assertions were retained.
9. Disabled the source's hard-coded KDP startup halt only for BCM2837, letting the debug boot argument control that board. Existing x64 behavior was preserved.

The loader's initial RAVYN LOADER message is explicitly separate from real Darwin output. The later Darwin Kernel Version banner and bootstrap messages are generated by the kernel itself.

## Next phases and acceptance gates

1. Platform attachment: inspect the empty built-in personality table and provide a real BCM2837 IOKit platform expert. Register and test the actual timer/interrupt controller rather than bypassing the platform panic. Gate: IOKit platform attachment and continued bootstrap with a working console.
2. Minimal Darwin system: choose a supported virtual storage transport or a deliberately implemented RAM root, supply compatible ARM64 user binaries and loader, mount root, execute PID 1 and reach an interactive serial shell. Gate: repeatable cold boot and observable userspace syscalls.
3. VM correctness: timer/preemption, exceptions, allocator stress, SMP startup, interrupt routing, console input, filesystem writes, shutdown and repeatability. Four vCPUs exist in the VM but secondary CPUs are deliberately parked by the loader; SMP is not implemented by this checkpoint.
4. macOS userspace compatibility: separately inventory ABI/framework/security and arm64e pointer-authentication requirements. An old open Darwin ARM kernel reaching a shell does not imply modern Apple Silicon macOS applications will run. Gate: concrete unchanged test binaries and verified service behavior.
5. Pi 5 hardware: a separate BCM2712/Cortex-A76 platform, firmware handoff, memory/MMIO, interrupt controller, RP1, storage and debug transport project after VM fundamentals work. QEMU raspi3b is not a Pi 5 model.
6. Alternative desktop while running macOS apps remains last priority.

## Reproducing this checkpoint

Linux workspace: /mnt/build/ravynOS/arm64. Windows mirror: C:\Users\Whoever\Documents\ravynOS\arm64. Tools assume this project's existing SDK, sources and Mach-O toolchain; a fully fresh checkout/bootstrap is still a deliverable.

Use the tools with Python 3 from /mnt/build/ravynOS. The core kernel target is `build`; ancillary KEXT packaging in `all` still hits an ARM-incompatible symbol-set tool. Do not claim the complete `all` target passes.

    python3 arm64/tools/stage-arm-headers.py
    python3 arm64/tools/build-kernel.py installhdrs
    python3 arm64/tools/build-profile-runtime.py
    python3 arm64/tools/build-firehose.py
    python3 arm64/tools/build-cxa-runtime.py
    python3 arm64/tools/build-kernel.py build
    python3 arm64/tools/prepare-pi3-kernel.py --name UNIQUE_INPUT_NAME
    python3 arm64/tools/run-pi3-probe.py --name UNIQUE_PROBE_NAME --image-dir /mnt/build/ravynOS/arm64/images/UNIQUE_INPUT_NAME --handoff handoff.img --boot-args boot-args.bin --seconds 2

`prepare-pi3-kernel.py` refuses an existing image directory. Inputs include a new random boot seed. `run-pi3-probe.py` captures bounded traces and shuts down only its own QEMU process. The first-kernel handoff assembly remains the reviewed template used by the input generator; keep it with the tools. Changing compiler CPU flags requires rebuilding ARM objects, not simply relinking old ones.