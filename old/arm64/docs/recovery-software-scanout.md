# ARM Recovery software scanout checkpoint

Cold60, original Big Sur11.6/20G165 ARM userspace, passes **81 native assertions**
(22 authorization,23 previous framework,36 scanout) and two QMP pixel-readback sets.
This is a graphics-driver checkpoint, **not a visible or usable installer**.

Kernel:5287352b8cc05a5559e5953e37bac384e4cfa17178df14ab92cc28d122cbfd04.
Profile:arm64/images/arm-recovery-scanout-60.
Neoverse-v1/PAuth reference in partial ravyn-pi5-core QEMU, one Darwin CPU.
No native Pi5/A76 or Apple GPU acceptance.

## Verified path

Original Metal consumes a real com.apple.Metal/deviceNameMatch empty CFString.
It enumerates zero actual devices and returns nil, avoiding its recursive CGS callback.
The read query uses actual vnode/VFS/MAC authorization; invalid domains, forged
subjects, UID501 and unsupported writes remain denied. This is not full Sandbox.

The exact signed UID88 WindowServer obtains its own registered CARenderServer
Mach right through launchd; ordinary root/unbrokered requests remain denied.
Native CASGetDisplays returns one real display. SkyLight activates its software compositor.

Source IOMobileFramebuffer maps actual1024x768 RAM at physical0x1ffc00000, stride4096.
Native SwapBegin/SetLayer/End submits task-owned IOSurfaces. The CPU composes up
to three packed BGRA8 layers with premultiplied source-over and nearest-neighbor
crop/scale, writes actual scanout and issues a memory barrier.
Unsupported formats/transforms fail. CopyLayerDisplayedSurface exports a real
retained-surface Mach right. A fresh process cannot submit another process's ID.

The corrected IOSurface lock-result layout has stride+0x28,16-bit element size+0x40,
cache mode+0x44 and metadata seed+0x48. Repeated imports return the native
UINT64_MAX pixel sentinel so Apple reuses its cached IOSurfaceClient.
GetUseCount is client-local; IsInUse tests shared display retention.

## Reproduction and evidence

- Source:arm64/tools/iosurface-arm64.cpp, iomobile-framebuffer-arm64.cpp,
  iosurface-software-scanout.h.
- Source snapshots/build/native probe:arm64/build/recovery-scanout-60/.
- Host handshake:arm64/build/recovery-scanout-60/run-scanout-probe.py RUN.
- Acceptance:arm64/logs/arm-recovery-scanout-60-cold-a-scanout-acceptance.json.
- Regressions:same prefix,-regression.txt; actual captures:-verified-a.png/-verified-b.png.
- Native trace:-software-gdb.txt; process snapshot:-saved-60.txt.

Host verifies original launchd-reported WindowServer PID,UID88 and executable,
temporarily SIGSTOPs exactly that process during the bounded driver probe, then
resumes it. First frame samples actual red/green/blue/white quadrants. Second
verifies a cropped green rectangle with RGB(64,32,16) background.
These are native API driver probes, not installer screenshots.

## Completion and Recovery UI progress

Cold61 adds synchronous completion queries for actual copied CPU frames,
observed wait mode1/timeout0. All40 native scanout assertions and both real
QMP pixel-readback sets pass. This reports completed memory copies; no physical
VBlank is claimed. Kernel:
20868acb2b67ba9a48b2422622e47c74afd6646ec8abc396e8dc63cd2bb64800.

Cold64 fixes the actual Springboard-to-Recovery-agent audited endpoint lookup.
The original agent handles its real NSXPC request. Cold65 then identifies
KeyRecoveryAssistant's SIGABRT in native AppKit LaunchServices registration;
this was incorrectly described by Springboard as an authentication failure.

Cold66 adds only that original verified CodeDirectory to the existing bounded,
page-validated, read-only-root UI trust set. Original registration proceeds.
Native25 authorization and23 framework controls pass. Kernel:
4878ed27f4d35dd51bd3cc8e7e0042f61e4f75267132c061e1e1f6549607a5ae.

Cold66-b captures the next real fault: native WindowServer receives an RGhA
half-float surface, unsupported by its software compositor. Original CoreAnimation
assumes unrecognized Apple ChipID means newer compression-capable hardware.

Cold67 keeps that kernel and Apple executable/shared-cache bytes unchanged.
A normal writable Data preference, CAEnableIOSurfaceCompression=false in
/Library/Preferences/.GlobalPreferences.plist, is consumed by the original
framework (value0/valid1). Native CADisplay supportsExtendedColors becomes0.
WindowServer creates BGRA, submits actual surfaces26/27/30, and original
CoreAnimation configures its software destination. Real QMP frames become
uniform RGB(30,30,30). Native25+23 controls remain passing.

This is a native rendered background, not installer controls or usable GUI.
Evidence: arm64/logs/arm-recovery-no-compression-67-cold-a-native-frame-review.json
and arm64/build/recovery-no-compression-67/format-selection-evidence.md.

## Open gates

Springboard next traps in original libxpc's API misuse handler at0x18003bff8.
Cold68, using the same67 image, captures its exact message and native stack;
it runs no helper painting/stress probes. The current UI is not accepted.

Two debugger startup return overrides remain, for securityd and WindowServer;
real Sandbox profiles are not loaded/enforced. Apple binaries/cache remain unchanged.

Virtual refresh notifications, full mode/color contracts, input and a visible,
interactive installer remain open. Native Pi5/A76, SMP, firmware and real board
peripherals remain separate unaccepted gates.

## Root directory initialization checkpoint71

Cold70 passes32 authorization plus23 framework checks. Scoped original UI
LaunchServices DB lookups work. Its lsd abort is traced to missing native root
var/folders directories; UID-to-UUID succeeds. Cold71 provisions the actual
observed UID0 hierarchy with root:wheel ownership and0700 permissions, leaving
Apple code/database contents untouched. A fresh boot passes all55 checks, and
system lsd starts once with mapdb/modifydb endpoints active. General dirhelper
service and other users remain separate work. No installer GUI is accepted.
Evidence: arm64/logs/arm-recovery-root-folders-71-cold-a-root-directory-acceptance.json.
