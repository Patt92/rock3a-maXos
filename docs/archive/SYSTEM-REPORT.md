# Guest system and graphics report — 2026-10-19

System Information, Terminal, Chess and Grapher were opened inside the running installed Catalina session. The VM remains on the non-diagnostic services-catalina-desktop.vmdk profile, stock VMware Workstation Pro 26.0 build 25388281, generic other-64 EFI guest. VMware executable SHA256 and valid Broadcom signature were rechecked in logs/vmware-vmx-desktop-integrity.json.

## What the guest reports

| Item | Observed value |
| --- | --- |
| Apple userspace | macOS 10.15.7 / build 19H15 |
| Running kernel | Darwin 19.6.0, local build 2026-10-19 14:05:06 CDT, cam:xnu/RELEASE_X86_64 |
| CPU string | Intel(R) Core(TM) i7-14700K, reported 3.42 GHz |
| CPU availability | hw.ncpu=1; VMX configures 2 vCPUs. Live ioreg contains two ACPI CPU services, but both report IOCPUNumber=0 and Running; the kernel still exposes one logical CPU. See SMP-DIAGNOSIS.md. |
| Memory | VMX 4096 MiB; hw.memsize 4293971968 bytes; System Information 4 GB |
| Model presentation | Generic Apple device label; model identifier incorrectly shows CPU string; serial Not Available |
| Platform UUID | 32BB9693-207F-55AB-BE1E-B815E4D151AE, derived from actual VM firmware UUID |
| Boot volume | RavynCatalina |
| SMC version | 1.74f4, supplied through real VirtualSMC/AppleSMC path |
| Display | VMware vendor 0x15ad / device 0x0405, 1024 × 768, ARGB8888 |
| Reported display memory | 3 MB, matching a 1024 × 768 × 4-byte linear framebuffer; not a measurement of host GPU VRAM |
| SIP | Native System Information reports Disabled in this development environment |

The command-line system_profiler report was collected as root, so its User Name field says System Administrator(root). The graphical desktop and apps run in the ravynlab UID 501 session; this field does not mean Finder is running as root.

The uname machine suffix currently says x86 despite this being the RELEASE_X86_64 kernel and executing64-bit Mach-O applications. Treat that as an inaccurate machine-identification string to repair, not proof of a32-bit kernel. Automatic UTC initialization now passes on cold boot and native guest reboot within2seconds of bracketed host UTC, without setting guest time. The inaccurate model identifier and one-CPU limit remain; see SMP-DIAGNOSIS.md.

## What is ravynOS, Apple, and OpenCore?

There is no OpenCore boot manager in this boot chain:

VMware stock UEFI -> ravynOS EFI loader at EFI/BOOT/BOOTX64.EFI -> source-built ravynOS/XNU kernel and prelinked drivers -> genuine Apple launchd/userspace -> Apple WindowServer/Finder/Dock and applications.

The EFI image helper installs the ravynOS loader, kernelcache and boot plist. The loader's Loader.inf lists its own loader/handoff/config/Mach-O/ACPI/FDT sources and EDKII libraries, not OpenCore modules. The local code includes the EFI handoff/runtime mapping fixes needed for this guest. No unlocker or VMware executable modification is involved.

| Layer | Actual provenance |
| --- | --- |
| EFI loader | ravynsoft EFI loader repository, built on EDKII, plus local fixes; source initially05c194f2a59f582f0ffcf3c68bcd86a982de80c5 |
| Kernel | Source-built ravynOS Darwin branch, itself an Apple XNU 19.6 fork, plus local fixes; source initially60aa4ff4b16a54ef8cc1a9ea656b8a827b3419b7 |
| Platform/storage/display/input | Source-built ravynOS drivers and ports, including RavynACPIPlatform, RavynAHCIPort, IOGOPFramebuffer, HID/PS2 integration, alongside genuine Apple drivers |
| SMC support | Acidanthera Lilu 1.7.2 and VirtualSMC 1.3.8, confirmed loaded by native kextstat; genuine AppleSMC/DSMOS use that provider |
| Other genuine kernel components | Apple security, graphics-support and keystore/USB/SCSI dependencies, among others; exact loaded list in guest-kernel-info.txt |
| Visible desktop/system apps | Genuine Apple Catalina launchd, libraries, WindowServer, Finder, Dock, Terminal, System Information, Chess and Grapher |
| Downloaded editor | Genuine publisher-signed CotEditor 4.0.9 |
| OpenCore boot manager | Not used |

A percentage would obscure these boundaries. This is Apple's userspace running on the ravynOS kernel/platform stack, not ravynOS's own desktop alongside macOS, and not yet a Waydroid-like container. Acidanthera support components are distinct from running OpenCore itself. Most XNU ancestry is also Apple code; calling the kernel ravynOS does not imply an independently written kernel.

## Graphics tests

| Test | Result and limits |
| --- | --- |
| Native CGL context | CGLChoosePixelFormat, CGLCreateContext and CGLSetCurrentContext all returned 0; 1 format found |
| OpenGL identity | GL_VENDOR=Apple Inc.;GL_RENDERER=Apple Software Renderer;GL_VERSION=2.1 APPLE-17.10.22 |
| Chess 3.17 | Textured 3D board/pieces rendered. Dragged e2->e4; computer answered e7->e5. Exported native Moves(PGN) file; independent read contains 1. e4 e5. No FPS benchmark or long game was measured |
| Grapher 2D | Entered y=x*x; axes, grid and parabola rendered |
| Grapher 3D | Entered z=x*x+y*y; viewport remained black. New 3D template preview was black too. This is an observed compatibility failure; root cause remains unproven |
| Hardware GPU acceleration | Not demonstrated. VMX mks.enable3d=FALSE; active display provider is ravynOS IOGOPFramebuffer. The working default CGL context selected Apple's software renderer |

The small renderer probe creates its own actual default CGL context and calls real glGetString exports. It does not query Chess's private current context, fake a renderer string, force an accelerated format, or change drivers. Its binary was checked against host MD5 before execution and ran asUID 501 in the GUI bootstrap session. Source tools/gl-renderer-probe.c; build provenance logs/gl-renderer-probe-build.json. Method follows Apple's public CGL context/capability workflow: https://developer.apple.com/library/archive/documentation/GraphicsImaging/Conceptual/OpenGL-MacProgGuide/opengl_general/opengl_gen_tasks.html .

## Reports and evidence

Native reports also remain on the guest Desktop: system-information.txt, kernel-info.txt, gl-renderer.txt. Host copies are logs/guest-system-information.txt, guest-kernel-info.txt and guest-gl-renderer.txt. Base64 transport was decoded strictly and checked against each guest MD5; lengths and SHA256 digests are in logs/native-system-reports.json. The kernel report includes the full native kextstat listing and IOGOPFramebuffer registry subtree. The Chess export is /Users/ravynlab/Documents/chess-graphics-proof.pgn.

Screenshots: apple-system-information-hardware.png, apple-system-information-graphics.png, apple-terminal-kernel-identity.png, apple-terminal-kernel-renderer-final.png, apple-chess-move-e4.png, apple-chess-game-saved.png, apple-grapher-paraboloid.png and apple-grapher-2d-parabola.png. Independent game read: apple-chess-game-proof.log.

No claim of Metal, hardware acceleration, modern OpenGL support, Monterey userspace, a second desktop environment or complete app compatibility follows from these tests. The active goal continues with these concrete limitations.
## Follow-up: RTC and native reboot verified

The current profile is services-catalina-rtc.vmdk, with rtc.diffFromUTC="0" in the VMX. The platform expert now forwards calendar reads/writes to the actual published IORTC driver; it previously inherited a zero-returning time getter. Automatic RTC reads and calendar initialization now pass on cold boot and native /sbin/reboot, both within2seconds of a bracketed host UTC measurement, without manually setting guest time. Native reboot logged HFS unmount/flush completion and returned through firmware/loader/kernel/root mount to normal password login and desktop. Setter forwarding is implemented/compiled but not separately write-tested. Exact hashes/evidence are in logs/services-catalina-rtc-runtime.json. The original software-graphics/SMP/model findings above remain unchanged.

