# ARM64 framebuffer and interactive Apple console

## Accepted checkpoint — 2026-10-30

The custom Darwin 19.6 ARM64 kernel cold-boots genuine Apple Big Sur 11.6 / 20G165 launchd, taskgated and Bash in the partial ravyn-pi5-core QEMU model. Its source-built GOP framebuffer is registered, matched and active. An interactive Apple shell now renders into the actual 1024×768 framebuffer, accepts UART input, clears the display, scrolls across more than one screen and runs original Apple inspection programs.

This is a kernel framebuffer and command-line milestone. WindowServer, a graphical login/session, GUI applications, USB keyboard/mouse, GPU acceleration, ARM SMP and a physical Pi 5 have not been accepted. The CPU is the PAuth-capable Neoverse-V1 reference; Darwin uses one CPU. The reserved RAM scanout is a QEMU development device and does not model VideoCore VII.

## What was wrong

### Kernel and driver C++ ABI

The initial standalone graphics bundles used the desktop KEXT ABI. The kernel uses CONFIG_EMBEDDED with XNU_KERNEL_PRIVATE, selecting APPLE_KEXT_VTABLE_PADDING=0. The bundles therefore requested reserved virtual methods that the embedded kernel does not contain.

The new build-iographics-runtime.py reuses the target, board configuration, private-header order and ABI defines from the working static HFS build. It explicitly verifies the preprocessed vtable-padding setting. Private headers name the existing exported wiring wrapper vm_map_wire_external; the graphics source now selects that declared name for private builds.

Archive recreation matters: llvm-ar rcs updates an existing archive and retains members whose names changed. The builder now makes fresh archives in a temporary directory, checks the exact member inventory and atomically replaces the old output. The archive contains fourteen intended objects and no kmod_info object.

### IOKit startup and matching

The raw kernel has no prelinked graphics cache. Both graphics components must be linked into it, their real module startup must run, and the personalities must enter the catalogue.

The optional --with-iographics build path force-loads the graphics archives and calls the actual IOGraphicsFamilyModuleStart during the existing external-component startup phase. It places personality XML in __DATA_CONST,__builtin_info, an existing mapped ARM64 segment; the built-in personality reader handles that section. Static classes are owned by com.apple.kernel in the generated personalities.

The initial ARM personality duplicated the family display personalities and put both the wrangler and framebuffer under IOResources with the same IOGraphics category. IOService consumes a category once a client attaches. The hardware personality now uses RavynBootFramebuffer; IOGraphicsFamily owns the display/wrangler personalities. Native ioreg confirms that both services coexist. PCI-only paths are disabled specifically for RAVYN_ARM64_STATIC_IOGRAPHICS, preserving the regular source paths for other builds.

### The display that appeared frozen

Read-only QMP inspection proved that the selected video console was enabled and acquired, VM initialization was complete, and its text-buffer dimensions and size were all zero. New output overwrote the final row because gc_scroll_up and gc_clear_screen return immediately without those buffers.

The exact sequence is important. PE_init_printf(TRUE) calls vcattach before the static GOP service starts. GOP subsequently acquires graphics mode, intentionally discarding the text buffers. Its enable-screen operation unpauses character drawing without allocating a text console. A trial change in vcattach did not fix this and was fully restored; its failed patch and profile remain as evidence.

The final change uses the existing console API: after acquiring and enabling the framebuffer, the static ARM driver requests kPETextScreen when the -v boot argument is present. The real console allocates its buffers and rendered font. Guest memory then reports 128 columns, 48 rows and 6,144 text cells. No framebuffer text or screenshot was drawn by the host.

The three stateful acquire/graphics/enable calls are now separate, sequenced statements. A direct compile produced a byte-identical GOP object, and rebuilding all graphics archives/XML reproduced the exact accepted hashes. That equivalence proof is retained separately from the original boot source snapshot. Earlier generated ARM objects and bundles in the shared source directory were preserved in a quarantine directory so a future x64 incremental build cannot accidentally reuse ARM outputs.

## Runtime evidence

| Evidence | Result |
| --- | --- |
| arm-gop-console-05-live-info.png | Apple Bash 3.2.57; sw_vers reports 11.6 / 20G165; sysctl reports Darwin 19.6 and one CPU; ioreg reports registered/matched/active framebuffer, busy 0, IOFBMemorySize 3,145,728; arithmetic response 63 and returned prompt |
| arm-gop-console-05-scroll-and-ps.png | Seventy numbered lines scroll through the display; original Apple ps shows launchd PID 1, taskgated, Bash and ps; arithmetic response 42 and returned prompt |
| arm-gop-console-05-console-state.json | Video output selected, UART input enabled, console active/acquired, VM ready, buffers 128×48 / 6,144 |
| arm-gop-console-05-regression-a.json | Fresh serial-control cold boot: all 27 runner checks pass; file mutation 76/0, permission 10/0 and job-creation 3/0 |
| arm-gop-console-03-serial-a-control.jsonl | Original Apple ioreg confirms independent framebuffer and IODisplayWrangler instances/categories |
| bigsur-graphics-tools-01/build.json | Four original Apple files have exact extraction and HFS readback hashes |

Evidence is under /mnt/build/ravynOS/arm64/logs/ and /mnt/build/ravynOS/arm64/build/. The console input and screenshot requests are retained in control.jsonl records. The screenshots are QMP scanout captures. Input is the PL011 UART, not a guest USB keyboard.

The final cold service control exercises root bootout/bootstrap/print/kickstart/kill, actual PPID 1/UID 0 child execution/removal, taskgated port 9, the existing permission/mutation checks, nonroot denial, untrusted Library jobs and missing-file failures. It is one bounded regression of this final kernel, not a stress claim or complete Apple Sandbox validation.

## Frozen inputs

- Kernel: 8c19437f4fa1612bf2981c3a743e3dd2bc7ed3b52aefa4a9d7e7ddd6e8b09535.
- Input profile: /mnt/build/ravynOS/arm64/images/arm-gop-console-05.
- Serial control: /mnt/build/ravynOS/arm64/images/arm-gop-console-05-serial.
- HFS source: /mnt/build/ravynOS/arm64/images/bigsur-graphics-tools-01.hfs.
- HFS SHA256: 80a46a39bd24b6f9c9457fc29cc1be96ec12f296945147557dca88530656747c.
- Frozen source, archives, commands, patches and manifests: /mnt/build/ravynOS/arm64/build/arm-gop-console-05.
- Consolidated acceptance: /mnt/build/ravynOS/arm64/logs/arm-gop-console-05-acceptance.json.

The added original Apple files are ioreg, sysctl, sw_vers and SystemVersion.plist. They come from the pinned Apple 11.6 BaseSystem DMG. Source and HFS readbacks are byte-identical; no Apple executable was patched. Existing compatibility/trust opt-ins remain required.

## Reproduce the frozen console

Use a unique run name. The runner owns its exact QEMU child, exposes local QMP/UART sockets, and stops after the bounded interval:

~~~sh
python3 /mnt/build/ravynOS/arm64/tools/run-arm-graphics-console.py \
  --name UNIQUE \
  --profile /mnt/build/ravynOS/arm64/images/arm-gop-console-05 \
  --seconds 180
~~~

After the shell appears, send the retained inspection command and capture scanout:

~~~sh
python3 /mnt/build/ravynOS/arm64/tools/arm-graphics-console-control.py \
  --name UNIQUE \
  --send-file /mnt/build/ravynOS/arm64/logs/arm-gop-console-05-info-command.txt
python3 /mnt/build/ravynOS/arm64/tools/arm-graphics-console-control.py \
  --name UNIQUE \
  --screenshot /mnt/build/ravynOS/arm64/logs/UNIQUE.png
python3 /mnt/build/ravynOS/arm64/tools/arm-graphics-console-control.py --name UNIQUE --quit
~~~

The helper keeps the UART backend connected while input drains. Closing immediately after sendall can drop the tail of an input line; the earlier incomplete command record is preserved.

## Build the raw kernel

~~~sh
python3 /mnt/build/ravynOS/arm64/tools/build-iographics-runtime.py
python3 /mnt/build/ravynOS/arm64/tools/build-kernel.py build --with-iographics
~~~

The raw-kernel build exits 0. The broader all target additionally tries to generate dynamic-KEXT symbol sets. Its host kextsymboltool reports absent embedded reserved IOPlatformExpert methods and crashes in that packaging phase. That target remains unresolved; the static raw-kernel result does not establish working loadable ARM KEXT packaging.

For fresh images use prepare-pi3-kernel.py with --board pi5-core --reference-cpu neoverse-v1 --arm64e-reference --framebuffer --serial-mode 2, the derivative HFS image, and both ravyn_rootless_compat=1 and ravyn_taskgated_bootstrap=1. The preparer now exposes the serial bitmask and bounds the boot command line. Use --serial-mode 3 for UART-output regression controls.

## What comes next

The root remains deliberately partial: /System/Library/LaunchDaemons contains only taskgated, and CoreServices contains only the newly added version plist. It does not contain the normal desktop/service payload. Current graphics acceptance covers scanout and the text console, not WindowServer framebuffer calls, IOSurface, a login session or rendering APIs.

The pinned Apple BuildManifest identifies distinct components:

- BaseSystem: 022-12376-025.dmg, used for the current selected userspace.
- OS: 018-62224-020.dmg, 12,431,330,039 bytes in the restore ZIP.
- Full restore: UniversalMac_11.6_20G165_Restore.ipsw, 13,957,005,940 bytes, acquired with SHA256 9bc6b9e0d42bb892ee139a8d88fc5e8ce2931d57743d8e3ed1ce45aa5da8add6 matching both the pinned reference and the digest returned by Apple's CDN.

The OS DMG was extracted with ZIP CRC verification. Its SHA384 exactly matches BuildManifest's OS digest; its SHA256 is dea060fa90cce110a7fcaea5ec26a20e72bc015438b07f0eece77e377ae2b8e9. The outer UDIF inventory reports a 16,491,030,016-byte whole disk and 16,281,280,512-byte APFS partition. The filesystem has not been mounted, staged or booted. These checksum matches do not establish an independently verified Apple image-signature chain. Full evidence is arm64/logs/arm-full-system-payload-audit-20261030.json.

That OS image cannot simply become another resident RAM disk in an 8 GiB guest. The next storage slice should establish a file-backed block device and correct filesystem/metadata staging, or explicitly choose a bounded smaller payload while storage is developed.

The current QEMU memory-tree capture already has 32 virtio-MMIO transports at 0x100a000000 through 0x100a003fff, with 0x200-byte windows. These are virtual development devices. The Darwin extension tree contains IOStorageFamily source (eleven translation units), but the inspection found no VirtIO block driver there. Next: compile IOStorageFamily with the same embedded ABI; implement and exercise a real VirtIO block transport on a disposable pattern disk; validate reads, writes, flush/error handling and persistence; then mount/boot an HFS root through it. This is a development route, not BCM2712/RP1/SD emulation or Pi hardware support.

After the system payload and storage are usable, measure the real service graph and then the first WindowServer/IOSurface/display/input failure. Broader Sandbox, authenticated-volume trust, native A76 arm64e/PAuth, SMP, actual Pi peripherals and dynamic-KEXT packaging remain separate requirements. The overall goal is incomplete.
