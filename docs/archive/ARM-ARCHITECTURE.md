# Project architecture and portability

## Current kernel and target

The live ARM kernel reports Darwin19.6.0, DEVELOPMENT_ARM64_BCM2837.
It is built from the ravynOS XNU source tree with our ARM bring-up and
compatibility patches. It is not Linux or an untouched Apple kernel.
The BCM2837 build name is historical; it does not establish native Pi support.

Current kernel SHA256:
f252b3fee4c112bf0b8340bc9163b74a2f1706988d106b0d98dd57714c9cc551

Current original Apple userspace target: Big Sur11.6/20G165 ARM Recovery.
Kernel version and userspace version differ. Compatibility is established
interface by interface, not by changing the version string.

## Stack

Original Recovery applications and AppKit/Cocoa
-> original Apple frameworks, dyld, launchd, WindowServer and services
-> native Mach/BSD/IOKit interfaces implemented or extended in our XNU
-> experimental hardware drivers/platform support
-> custom kernel handoff and partial Pi-style QEMU machine
-> Windows/WSL host.

Mach provides IPC, virtual memory and scheduling machinery. The BSD portion
provides processes, Unix system calls and filesystems. IOKit provides driver
and userspace-device interfaces. These are the contracts Apple userspace
actually exercises.

The current display driver maps actual RAM scanout and composes task-owned
BGRA IOSurfaces on the CPU. Native Apple software rendering feeds it. There
is no Metal GPU device or accelerated GPU acceptance.

The ARM branch uses a Neoverse-v1/PAuth reference CPU, 8GiB, and one Darwin CPU.
The partial board is not a 1:1 Pi5 model or its firmware boot chain.
OpenCore is not part of this ARM execution path. Earlier x64 stock-VMware
work is a separate checkpoint and is not changed by this ARM work.

## Current status

55 native authorization/framework assertions pass on cold70.
Driver scanout/completion has its separate40-assertion checkpoint.
Original WindowServer renders a background, but no usable installer controls
have been accepted. Two named debugger startup overrides remain for securityd
and WindowServer; actual Sandbox profiles are not installed/enforced.

Cold70 allows the observed LaunchServices mapdb/modifydb endpoints only for
the exact verified root Recovery UI executables, with ordinary-root denials.
Its lsd startup abort traces to a missing native root var/folders hierarchy.
UID0-to-UUID succeeds. Provisioning real root-owned0700 directories in the
live guest stops the abort loop and activates both database endpoints.
Cold71 preserves that setup in writable Data. Its fresh boot passes all55 native checks; lsd runs on its first attempt with both DB endpoints active and no lsd abort observed. Installer UI remains unaccepted.

## Handhelds and head units

These are plausible future targets, not demonstrated capability.
The compatibility work is reusable, while each board still needs a loader,
interrupt/timer/memory/storage/display/input/network/audio driver foundation.
A handheld adds batteries, suspend/resume, thermal behavior and controls.
A head unit adds touch, audio, startup behavior and vehicle interfaces.
GPU acceleration is a substantial separate requirement for a useful product.

CPU compatibility must be checked independently of the ARM64 label.
The Pi5 Cortex-A76 is not our current Neoverse-v1/PAuth reference.
Supporting arbitrary ARM hardware or arbitrary macOS releases does not follow
from booting this userspace in QEMU. Drivers from Linux cannot simply be
loaded into XNU; their hardware knowledge can inform a real driver port.

Choose future hardware around an achievable CPU and driver support plan.
The next gate remains visible, interactive Recovery/installer in the VM.
