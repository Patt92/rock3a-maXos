# Future ARM64 feasibility assessment

This is a future assessment requested by the user, not an added completion gate for the current Intel project. No ARM boot or Apple ARM userspace compatibility has been demonstrated here.

The present result establishes a useful architecture: genuine Apple userspace can run through the source-built ravynOS/XNU kernel and platform stack. Service startup, IOKit matching, security components, filesystem assembly and functional validation experience should transfer. Architecture-specific drivers and ABI assumptions require new implementation and testing.

## Difficulty by target

| Target | Assessment |
| --- | --- |
| ARM64 ravynOS kernel shell in a controlled VM | Substantial but bounded bring-up |
| Genuine ARM macOS command-line programs | Major newer-kernel/ABI/userspace milestone |
| ARM macOS desktop with software graphics | Large R&D project |
| Broad non-Apple ARM PC support with accelerated graphics | Much larger hardware/driver project, potentially multi-year team work |

These are planning judgments, not delivery promises. A narrowly supported prototype could warrant many months of team effort; a dependable estimate needs a real ARM kernel/CLI milestone first. The existing XNU tree includes ARM/ARM64 source, but ravynOS's top-level Makefile currently selects ARCH_CONFIGS=X86_64. Existing APIC/PS2/CMOS and parts of EFI handoff are Intel-specific.

## Necessary stages

1. Select one controlled ARM machine model and boot interface. Establish exception levels, MMU/page tables, interrupts, timers, SMP, memory allocation and serial diagnostics. Bring up storage and a real root filesystem.
2. Select a matched newer Darwin/Apple ARM macOS userspace pair. The verified Catalina setup predates the shipping Apple-silicon Mac stack; Big Sur introduced that transition. Audit Mach traps/MIG, syscalls, thread state, Apple ARM calling conventions, VM/page-size assumptions, code signing and arm64e/pointer-authentication requirements. Presence of ARM kernel code alone does not supply a shipping ARM macOS environment.
3. Execute unchanged ARM Mach-O CLI programs, then launchd/XPC/security services. Retain failures and reject fake version/resource/signature success.
4. Bring up framebuffer/input/WindowServer and a real account session; test downloaded GUI apps with software rendering first. Current Intel Grapher3D failure shows why desktop appearance cannot substitute for graphics compatibility tests.
5. Address accelerated graphics and specific physical ARM PC hardware. Matching the ARM instruction set does not supply Apple's device interfaces or drivers for arbitrary GPU/IOMMU/storage/USB/Wi-Fi/audio/power hardware. A graphics bridge/driver project needs its own measured milestones.

A future ARM desktop on ordinary non-Apple ARM hardware would be a major result. The current Intel proof supports investigating that direction; it does not establish generic ARM support or a revived general-purpose Hackintosh platform by itself. This would evolve a replacement kernel/platform compatibility route, rather than merely adding a boot-manager configuration.

The current i7 host cannot hardware-virtualize an ARM guest by changing VMX settings. Development would need CPU emulation or an ARM host. A controlled virtual platform is a more tractable first target than many physical ARM PCs.

## Specific candidate: Raspberry Pi 5 8GB + Pico WH

This is a credible physical target for a separate ravynOS ARM64 kernel and shell bring-up. Raspberry Pi 5's BCM2712 has four Cortex-A76 cores, up to 2.4 GHz, with an Armv8-A ISA; an 8GB model is available. That gives us real ARM hardware for testing, but it does not make the existing Intel kernel or Apple Silicon platform drivers portable. Use the Linux workstation as the cross-build host and the Pi as the execution target.

The current source still selects X86_64 in its top-level build configuration. ARM64 work needs a real platform path: the Pi boot/firmware handoff and device tree, exception state and page tables, timers and interrupts, CPU startup/SMP, console, storage and USB, then network and display. The Raspberry Pi VideoCore VII GPU and RP1 I/O bridge are their own driver projects. The Apple ARM kernelcache found in Monterey is Apple-platform-specific; it is not a Pi kernel image.

Running genuine Apple ARM userspace is a harder and uncertain goal than running an ARM64 ravynOS shell. The extracted Monterey dynamic linker has an arm64e slice, and the Apple update asset includes an arm64e shared-cache path. Apple documents arm64e's use of pointer authentication and says Apple-silicon Macs support that architecture. Arm's official Cortex-A76 feature table lists Armv8.3 LDAPR support but does not list pointer authentication for that core. That is a serious compatibility risk for the Pi 5: test the exact Apple binaries and their CPU-feature checks before treating this as a target that can run Monterey userspace. Apple's IOKit, WindowServer, graphics and service expectations also target Apple hardware. A userland-only Mac app test is not enough if the system dyld and core libraries cannot start.

The Pico WH is useful as an always-on lab controller: USB serial to the host, UART logging/control to the Pi, GPIO signals for reset/button/status, and scripted recovery can make boot loops and repeat tests observable. It has two UARTs, 26 multifunction GPIO pins, 264KB SRAM and 2MB flash; that is enough for a small serial and GPIO controller, not a second general-purpose computer. Keep power control separate from ordinary GPIO logic. For normal button tests, use the Pi 5's power-button/J2 interface as a momentary button input. For actual hard power cuts, use a properly rated external load switch or relay with the Pico powered independently; do not switch the Pi's 5V load directly from a Pico GPIO pin.

A workable autonomous lab loop would build on the workstation, place a known image on the Pi's boot/storage media, power/reset it through the controller, capture UART output, wait for boot markers, run a test over SSH or serial, record results, and recover from a deliberate power-cut test. This can be highly automated once the board and wiring are physically connected and accessible. The current workspace has no confirmed Pi 5 or Pico WH attached, so code and emulation work can proceed here, but real power, GPIO, UART and board-boot validation cannot be claimed yet.

| Goal on this hardware | Feasibility |
| --- | --- |
| ravynOS ARM64 kernel and serial shell | Credible, substantial platform port |
| Genuine Monterey ARM userspace and CLI apps | High risk; arm64e/PAC and Apple ABI are major gates |
| Monterey GUI and ordinary macOS apps | Very high risk; core userspace plus Pi-specific display/GPU drivers remain |
| Repeatable autonomous hardware tests with Pico WH | Credible after physical lab access and a safe power-control interface are available |

This remains a feasibility assessment, not a new active milestone. It should not displace completing the Intel Catalina/Monterey work.

## Primary references

- Raspberry Pi 5 BCM2712 processor and product specifications: https://www.raspberrypi.com/documentation/computers/processors.html and https://datasheets.raspberrypi.com/rpi5/raspberry-pi-5-product-brief.pdf .
- Pico WH memory, GPIO, UART, and board variants: https://www.raspberrypi.com/documentation/microcontrollers/pico-series.html .
- Pi 5 power-button/J2 and electrical details: https://www.raspberrypi.com/documentation/computers/raspberry-pi.html .
- Arm Cortex-A76 feature table and pointer-authentication architecture support: https://support.arm.com/compute-ip/cortex-a76 and https://learn.arm.com/learning-paths/servers-and-cloud-computing/pac/pac/ .
- Apple's arm64e and pointer-authentication overview: https://developer.apple.com/documentation/security/preparing-your-app-to-work-with-pointer-authentication .
- Apple announced Big Sur and the Mac transition to Apple silicon: https://www.apple.com/newsroom/2020/06/apple-announces-mac-transition-to-apple-silicon/ .
- VMware explains that a VM guest's machine architecture must match its hardware-virtualization host: https://knowledge.broadcom.com/external/article/330613 .
- Apple's supported macOS virtualization platform uses Mac-specific VM configuration on Apple silicon: https://developer.apple.com/documentation/virtualization . This is reference architecture, not a claim that its device/platform requirements are already implemented in ravynOS.

The current priorities remain stabilizing/documenting the verified Intel desktop, investigating Monterey compatibility, and finally the previously requested alternate desktop alongside macOS apps. Future ARM work should use separate recoverable profiles.