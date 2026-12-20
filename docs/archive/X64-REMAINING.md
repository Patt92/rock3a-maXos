# Remaining x86-64 work — parked at BQ

Recorded 2026-10-28. The user has moved active development to an independent ARM64 Darwin-in-a-VM track. This file preserves the x86-64 backlog; parking it does not mark it complete.

## Working checkpoint to preserve

- Profile: `monterey-gop-address-20261028-bq`; four vCPUs, 4 GiB, AVX enabled, EFI, `guestOS=other-64`, software graphics, VMXNET3/NAT, stock VMware Workstation Pro.
- Windows VMX: `C:\Users\Whoever\Documents\ravynOS\vmware\monterey-gop-address-20261028-bq\monterey-gop-address-20261028-bq.vmx`.
- Last observed running with the downloaded game open; VNC `127.0.0.1:6061`, serial pipe `ravynos-monterey-gop-address-20261028-bq`. Guest IP was `192.168.57.172`; DHCP can change it.
- Kernel: `build/kernel-monterey-tracker-unsupported-20261028-bp`, SHA256 `77bf09ed65bf51d2311a60ceb279545a9ea0852a484af846ebe91cacddfd0219`.
- Cache: `images/kernelcache-monterey-gop-address-20261028-bq-fat`, SHA256 `5a5c138b200755ae73f83e4b46058ebc210f0bbaabbebfea60d315dbca88dead`.
- VMware vmware-vmx SHA256 `18405BD3E448AF31A70BC61ACDB1113FF714BF7E3043E31EFCE5BF559A8ED45A`; Broadcom Authenticode signature was Valid at the checkpoint. No unlocker or VMware executable patch.

Normal and clean same-VM cold boots reach the real Monterey 12.7.6/21H1320 password desktop. CotEditor editing/persistence and Chess3D interaction passed earlier. The guest now downloads genuine Chocolate Doom3.0.0 from GitHub using ordinary DNS and verified HTTPS, mounts its original DMG, installs a separate unchanged copy and runs Freedoom. Walking, firing and saved-game restore pass, including the downloaded copy after cold boot. GOP colors are correct after stripping PE console mapping flags from the framebuffer address.

Automatic DHCP, ICMP, ordinary DNS/HTTPS and bounded bulk send pass. Bulk TCP transmit currently requires the explicit guest software-segmentation workaround. Cold WindowServer139 and mDNSResponder179 were runs1/no exit in the bounded observation; this is not a general stress certificate.

## Remaining work, in suggested order when x86-64 resumes

### 1. Resolve platform correctness and corruption

- Diagnose global PCI MSI failure. Enabling MSI for storage/bridges produces bad runtime reads/invalid signed launchd pages and initproc panic. The failure reproduced with both four and one CPU. Restricting MSI allocation to VMXNET3 before programming other devices avoids the observed failure.
- Do not declare the SATA controller, interrupt dispatcher or DMA path guilty without controlled evidence. Record requesting device, programmed vector/address, dispatch/acknowledgement and storage-completion behavior. Compare with the working NIC-only path.
- Earlier intermittent freed-zone/kernel heap corruption remains causally unresolved. Read-only inspection showed the reported HFS catalog node valid on disk; do not assume corruption requires filesystem repair.
- Audit the gated VMware PCI host-window implementation, interrupt-vector ownership/reservation, error cleanup, ordering and COW-backed storage under concurrent load.
- Acceptance: controlled repeated cold boots and concurrent filesystem/network/app load with payload/hash verification, no kernel corruption/panic, and documented behavior on errors. A successful single boot is insufficient.

### 2. Complete network compatibility

- Investigate the bulk-transmit TSO failure. The824792-byte transfer exceeded its bounded deadline with TSO on; software segmentation sent the same bytes/hash in0.03s warm and0.043s cold. This isolates the feature, not its exact implementation defect.
- Current workaround: `/Library/LaunchDaemons/com.ravynos.lab.network-software-segmentation.plist` runs `/usr/sbin/sysctl -w net.inet.tcp.tso=0`. Plist SHA256 `74d33e8e3c3b6d2a07f88553d934a4d44fc16d392203e24b6def2ba26cb951eb`. It changes the entire guest TCP stack, not the Windows host. Keep it explicit until a driver/KPI fix passes the same tests.
- `tracker_action` syscall546 currently returns ENOSYS, permitting mDNSResponder fallback. The tracking database/API is not implemented. Implement genuine required semantics if needed; never substitute successful no-ops.
- Investigate observed NECP client action17 and other ABI mismatches before claiming full network-framework compatibility.
- Extend bounded validation to sustained bidirectional transfers, payload integrity, reconnect/lease renewal, multiple sockets and error recovery. IPv6, VPNs and broad application networking are not accepted.

### 3. Repair remaining services and filesystem policy

- FileProvider policy7 (`IOPOL_TYPE_VFS_IGNORE_PERMISSIONS`, owner-node permissions policy) is unsupported; user501 FileProvider exits/retries. Implement the real authorized state/enforcement path with entitlement, ownership, inheritance and negative checks.
- Triage surviving locationd, sysextd/mobileactivation and other service faults from current logs. Historical failures already fixed must not be reopened solely because old PLAN history mentions them.
- Preserve the canonical `/Library` layout and existing SystemKey/keychain behavior. Do not reintroduce duplicate Apple/source IOStorageFamily bundles.
- HFS is not APFS: APFS firmlinks, SSV, FileVault, SecureToken and related volume/security behavior are not accepted. Define the supported scope and implement concrete requirements rather than relabeling HFS as APFS/Data.
- Test user-session XPC/launch services and permission boundaries under normal desktop use. Keep deliberate unsupported results distinguishable from working functionality.

### 4. Graphics, video and audio

- Current rendering is Apple Software Renderer/OpenGL2.1, accelerated0. There is no Metal or hardware GPU acceleration acceptance.
- VLC3.0.24 installs, verifies and opens its GUI, but video playback fails CGL/context creation: both bundled Mac outputs request accelerated GL. Playback remains open. Investigate a legitimate software-output route or a real acceleration implementation.
- Audio is disabled/untested. Add a supported virtual sound device and real driver integration; prove playback/capture as appropriate, formats, timing, underrun recovery and behavior across reboot. Do not claim audio because a device enumerates.
- Retain the corrected GOP address flag handling, graphics ID client ownership checks and framebuffer close-work behavior. Test display/application lifecycle without diagnostic clients stealing exclusive framebuffer ownership.

### 5. Broader CPU, lifecycle and app regression

- Earlier Catalina tests exercised real per-CPU user execution on2/4/8 CPUs. Latest Monterey BQ is qualified only on four CPUs in bounded runs. Re-run the current build on2/4/8 (and larger configurations only when useful), with real execution/GUI/I/O evidence and repeated startup.
- Revisit earlier startup/WindowServer lifecycle faults with the latest fixes; do not assume old SMP tests certify BQ or that one-CPU MSI failure proves all SMP paths correct.
- Manual sleep/resume is unsupported. Keep automatic sleep disabled until power-state handling is implemented and tested.
- Continue downloaded-app coverage, quit/relaunch, file persistence, long interactive sessions and clean shutdown/restart. Synthetic arrow-key behavior in the game was unresolved; the tested WASD bindings work.

### 6. Reproducible delivery

- Consolidate the successful fetch/build/prelink/EFI/VM/COW steps into a documented clean workflow on Linux and Windows. Existing experiment factories contain historical boilerplate and diagnostic `-s`/queues; authoritative input manifests override that prose.
- Preserve original Apple/downloaded media and record toolchain/source/bundle hashes. Separate user-supplied proprietary payloads from redistributable project code.
- Verify a fresh documented reproduction, not just another boot of the existing layered lab disks. Include prerequisites, storage requirements, normal launch, serial/VNC diagnostics, clean shutdown and recovery.
- Audit gated experiments/defaults and source patches for promotion. Do not rebuild accepted baseline artifacts in place.

### 7. Future hardware and alternative desktops

- DRIVER-PORTING.md preserves the Linux/FreeBSD/IOKit driver-porting workflow and future Chromebook idea. No generic Linux module/AUR conversion or Chromebook support is implemented.
- Alternative desktop plus simultaneously usable downloaded macOS apps remains DEAD LAST in the x86-64 backlog. Follow ALTERNATIVE-DESKTOP.md for KDE/AuraDE feasibility. A Qt app, theme or separate remote desktop does not fulfill this.

## Preservation and resume rules

Never start a VMDK backing ancestor while it has descendants. Known immutable ancestors include BO, BP, BC, BB, BA, AZ, AY, AV and AU; inspect the actual backing chain before any VM start. BQ had no children at this checkpoint and was left running. AX is a separate pre-existing control; do not stop or modify it as ARM housekeeping. Do not restart WSL or change its global configuration. All new work remains below the existing Windows/Linux ravynOS roots; one substantial build at a time.

On resume: read this file, the current PLAN checkpoint and latest NOTES; inspect vmrun list and the relevant input/runtime manifests. Use an isolated child for risky changes. Preserve native logs, exact command completion statuses, clean HFS unmount/CPUhalt and host stop/start ordering.

## Evidence index

- `NETWORKING.md`, `APPS-AND-GAMES.md`, `GRAPHICS-ID-CLIENT.md`, `HFS-LIBRARY-NAMESPACE.md`, `SMP-DIAGNOSIS.md`, `DRIVER-PORTING.md`.
- `logs/network-display-cold-runtime-20261028-bq.json` — authoritative latest integrated cold regression.
- `logs/network-dns-runtime-20261028-bp.json`, `logs/network-runtime-20261028-bo.json`, `logs/network-cold-bulk-20261028-bq.json`.
- `logs/network-inputs-20261028-bq.json`, full kernelcache command/prelink reports and `patches/`.
- `logs/monterey-gop-address-20261028-bq-cold-serial.raw`, `logs/network-gop-cold-game-20261028-bq.png`.
- Runtime snapshot: cold serial collector session6930, queue `build/monterey-gop-address-20261028-bq-cold-commands.json`. Process/session identifiers may be stale; inspect before reuse.
