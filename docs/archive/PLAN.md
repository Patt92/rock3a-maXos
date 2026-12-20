# ravynOS macOS userspace project

## Goal and priority

Run real macOS userspace on ravynOS in stock VMware Workstation Pro. The preferred result is a responsive macOS desktop; running downloaded macOS apps is an intermediate milestone. VMX changes are allowed. VMware executable patches and unlockers are excluded.

Last priority, after the main work: run an alternative desktop environment alongside downloaded macOS applications in the same usable environment. Investigate KDE Plasma and AuraDE; another desktop is acceptable when it has a more practical porting path. This phase must not displace the macOS userspace work.

A plan, ordinary ravynOS shell, renamed version strings, compiled test-only program, or screenshot without functional interaction does not fulfill the goal.

## Workspaces and preservation

- Linux project root: `/mnt/build/ravynOS/`. All Linux sources, downloads, builds, images, tools, logs and notes belong below this root.
- Windows workspace: `C:\Users\Whoever\Documents\ravynOS`.
- `src/ravynos`: upstream Darwin branch, initially `60aa4ff4b16a54ef8cc1a9ea656b8a827b3419b7`.
- `src/efiloader`: upstream EFI loader, initially `05c194f2a59f582f0ffcf3c68bcd86a982de80c5`.
- `build/`: SDK, compiler output and host tests. `downloads/`: original downloads. `lab/`: original demo image and image experimentation. `logs/`: build evidence. `tools/`: reproducible project scripts.
- Preserve unrelated source trees, VMs and user files. Do not restart WSL or alter its global configuration. Start one substantial build at a time. Stop only exact project processes or the exact project VM.
- Keep source changes reviewable in their source repositories; save patches and provenance with the project. Do not publish or push without user direction.

## Active direction — ARM64 VM first (2026-10-28)

The user has switched active work to booting our own Darwin/ravynOS ARM64 kernel in a virtual machine. Preserve the working x86-64 checkpoint; its outstanding work is in X64-REMAINING.md. Start with an isolated QEMU ARM64 target and serial boot, then kernel/runtime bring-up. Snapintosh is reference material, not the selected implementation. A VM serial shell is an ARM milestone, not completion of macOS userspace or Pi5 support. The historical x86-64 phases below remain reference/backlog.

## Immediate acceptance target — Apple ARM recovery/installer UI

User correction: boot the original Apple recovery/installer graphical interface. A visible shell/framebuffer, staged image or source audit is not the requested result. Preserve the existing ARM and x64 checkpoints while driving to the real installer UI and working interaction.

The complete Big Sur11.6 BaseSystem contains1,579,266,661 logical regular-file bytes,40021 regular files,11240 directories and2372 symlinks. It fits a RAM-backed HFS root within the8GiB reference VM. Stage the complete recovery payload with modes/ownership/symlinks/restricted metadata, boot genuine launchd with its original service graph, and fix the first real service/WindowServer/IOSurface/input failure. Full-OS disk storage is later unless an observed installer requirement makes it necessary. Continue until the actual installer/recovery GUI is visible and usable; do not stop at another console milestone.

The full 20G165 recovery image now boots original launchd through its writable Data setup. Use the isolated HFS recovery profile with preseeded Data and a distinct /Volumes RAM disk. Diagnose the original recoveryosd, WindowServer and Recovery Springboard startup from this profile before working on the full installed-OS image. Original recoveryosd passes pmset, completes the real SecurityServer handshake and keychain login, and switches into an Aqua launchd session in the diagnostic boot. Native securityd still needs the debugger-only Sandbox startup override for this result. Recovery activates original WindowServer and now obtains a real CGS connection after the notification lookup, guarded render port and ARM macOS task-role fixes. Native event-memory export and mapping pass. Recovery now obtains a valid SLSessionOwner after the read-only Sandbox presence query lets SkyLight read its genuine signed loginwindow entitlement. Cold44 passes the Objective-C library platform-signature query and all21 native metadata/timing tests. The ARM DT frequency parser now reads32-bit cells at the proper width; this corrects userspace timing from43GHz to the real54MHz and lets the actual five-second CFRunLoop timeout complete. Recovery next fails its original Aqua tasks when the com.apple.recoveryos_agent XPC connection invalidates, triggering reboot at27 guest seconds. The original Recovery agent now starts and passes keychain/local IPC gates; cold48 launches original Boot Picker, which aborts after LaunchServices denial. Cold49 grants the exact native LaunchServices access to verified Recovery clients; cold50 proves original agent/Boot Picker execution with minimal tracing. Original Recovery Springboard runs in Aqua via an explicit project LaunchAgent. Cold51 passes16 native IOSurface API checks after implementing shared color/properties/timestamps and fixing scalar surface IDs, but the scanout remains black and IOFramebuffer has no user client. Cold52 shows that ARM uses CAWindowServer/IOMobileFramebuffer rather than the legacy IOFramebuffer fallback. Candidate53 exposes real RAM-display identity/geometry through a new source IOMobileFramebuffer interface; original WindowServer opens it and20 native framework checks pass. Actual initialization now aborts on recursive CAManager entry through a Metal default-device callback during compression capability detection. Resolve the native software-rendering path and add real swap/presentation/vsync; no visible installer is accepted. No workqueue fix was made or justified. The visible installer and interaction remain open. Original WindowServer reaches Sandbox application once its writable cache directories exist. Source-built IOHIDSystem now passes real WindowServer service matching, the signed HID entitlement check, user-client open and event shared memory. The same run creates a real render work interval through its own signed entitlement. This was under a separate debugger diagnostic that advances past failed Sandbox application. The scanout is still black. Drive the genuine SkyLight connection and WindowServer’s next wait, then verify the installer in a clean boot.

## Active ARM64 checkpoint — 2026-10-30

The raw Darwin19.6 ARM kernel now cold-boots a visible interactive Apple Big Sur11.6 console on the partial Pi5-core QEMU model. Source-built IOGraphics/GOP uses the embedded C++ ABI and real module/catalogue startup; the verbose console transition fixes zero text buffers and bottom-row overwrite. Original Apple sw_vers/sysctl/ioreg execute on the1024x768 scanout; the framebuffer is registered/matched/active with3MiB memory.70-line scrolling and a second native ps/arithmetic command pass. The same final kernel passes a separate cold27-check service regression, mutation76/0, permissions10/0 and job creation3/0. Kernel8c19437f4fa1612bf2981c3a743e3dd2bc7ed3b52aefa4a9d7e7ddd6e8b09535; profile arm64/images/arm-gop-console-05; proof ARM-GRAPHICS.md and arm64/logs/arm-gop-console-05-acceptance.json.

Next: the768MiB HFS root contains selected tools/taskgated, not the normal system payload. The pinned full restore and OS component are acquired; full archive SHA256 and component SHA384 checks match. The OS disk unpacks to16.49GB. Implement file-backed root storage and preserve filesystem metadata while staging it for the8GiB reference VM. Then measure the real daemon graph and first WindowServer/IOSurface/session/input failures. QEMU has32 relocated virtio-MMIO transports; native IOStorageFamily source is present, a Darwin VirtIO block driver is not. The raw build target succeeds; dynamic-KEXT symbol-set packaging under all remains unresolved. UART input, Neoverse-V1/PAuth reference, one Darwin CPU and RAM scanout only; no native Pi5/A76, GPU, full GUI, SMP or complete security claim. Preserve accepted x64 and ARM inputs; overall goal incomplete.

## Preserved x86-64 checkpoint — 2026-10-28

BA passes genuine Monterey12.7.6/21H1320 normal password desktop and a same-VM cold boot with no diagnostic command before the login screen. Original WindowServer runs -daemon without-x, runs1 on both;4CPU/4GiB, AVX1/2 enabled. Canonical /Library layout preserves the existing SystemKey and native keychain checks. The missing graphics ID client is now implemented using the existing task-owned allocator: genuine IOKit16unique allocate/releases,16 ownership/negative checks sequentially, four concurrent processes and user501 pass. Live READ-only inspection finds4VFB nodes with real nonzero IDs and valid device pointers, addressing the observed NULL dereference startup path. No Apple binary/signature-policy edits or hardware acceleration claim.

Original CotEditor4.0.9 strict signature0 and actual76B document cold visual reopen/hash pass. Original Chess3D accepts actual knight dragg1f3, enginec7c5, nativeSavecopiedgame with original unchanged. Native CGL Apple Software Renderer OpenGL2.1 accelerated0. Later idle recovery: kerneluptime14:38, sameWS140/runs1/neverexited, actualpasswordunlock and gameinteraction; serial ended7200sec so not continuous stress proof. Prior intermittent kernelheap corruption is not causally proven fixed.

User asks to move to fun apps: BB new child of clean-halted BA now boots same32b6kernel/c508cache, VNC6047, with verified VLC3.0.24/H264 FAT payload attached nonpersistently. VLC3.0.24 native install/strict signature and GUI launch pass; direct video open fails CGL context creation because both bundled display outputs request accelerated GL. Playback not accepted. Software-compatible app/game expansion next; broader graphics remains open. Expand apps and games now while retaining stability/service work; FileProvider user/501 exits1 every10sec after unsupported VFS policy7 (ignore owner-node permissions) EINVAL, genuine authorized-access entitlement present. Other service failures, networking, reproducible build/VM packaging and broader stability remain; alternative DE/macOS apps coexistence stays last. HFS is not APFS/SSV/FileVault/SecureToken; no sleep/resume acceptance. Goal incomplete. BA/AZ/AY/AV/AU immutable ancestors: never restart while children exist. AX old failed control remains separate and live. Evidence GRAPHICS-ID-CLIENT.md, HFS-LIBRARY-NAMESPACE.md and logs/display-accelid-cold-runtime-20261027-ba.json.

BC child now runs unchanged downloaded Chocolate Doom3.0.0/Freedoom0.13.0 with actual walking/turning/strafe/fire/doors/enemy damage and native saved-game reload after app quit/relaunch. Tested shell launcher installed on guest Desktop. SDL software renderer; audio disabled and untested. WS137 runs1 throughout. Synthetic arrows unresolved; ordinary WASD settings work. Same-VM clean cold boot, real password login, unchanged save/launcher/executable hashes, launcher saved-position restore and walking retest now pass; cold WS138 runs1. BB is now an immutable ancestor. See APPS-AND-GAMES.md.

Native networking now passes DHCP, ICMP, direct DNS, ordinary hostname HTTPS and a real guest Internet game download/install/launch in BO/BP. BO same-VM cold DHCP/HTTPS passes. MSI is limited to VMXNET3; global MSI still fails. BP optional tracker_action546 returns explicit ENOSYS, allowing mDNSResponder to stay alive; tracking metadata remains unsupported. TSO bulk-send regression is isolated by a matching824792B transfer after net.inet.tcp.tso=0; the explicit boot-time software-segmentation configuration now passes cold verification. BQ fixes the color regression by stripping actual PEconsole address flags (f0000001->f0000000), restoring normal login colors. BQ clean same-VM cold boot passes correct-color password screen, automatic DHCP, ordinary HTTPS, TSO0, matching824792B send, then realpasswordlogin/downloadedgame-save restore. BQ active, BO/BP immutable ancestors. See NETWORKING.md, DRIVER-PORTING.md, latest NOTES and input/runtime manifests. Overall goal remains incomplete.

## Verified baseline

The current upstream kernel source and downloaded demo kernel both identify as **Darwin 19.6.0**, and the main Makefile sets deployment target **10.15**. This is a Catalina ABI baseline. Monterey is Darwin 21 and must be investigated as an actual kernel/userspace compatibility effort, rather than assumed from the project name or a version edit.

The installed VMware Workstation is 26.0.0 build-25388281 on an Intel i7-14700K host. The project VM uses `guestOS = "other-64"`, stock EFI, SATA and VMware SVGA. No VMware binary has been modified in this project. Initial vmware-vmx SHA256 is in the Windows logs.

## Phase 0 — Investigation and reproducible baseline [in progress]

- Verify upstream source and releases, build system, kernel version, loader, drivers and runtime architecture.
- Inventory every requirement for boot: EFI handoff, low memory reservations, kernel entry state, CPU support, ACPI/PCI, SATA/HFS root, console and input.
- Audit official OpenCore/Dortania/Acidanthera components against observed gaps: loader/runtime/NVRAM and Apple protocols, VoodooPS2 input and VirtualSMC where dependencies require it. Reuse compatible implementations with pinned provenance; distinguish Apple boot.efi hooks from custom ravynOS loader integration.
- Inventory every requirement for Apple userspace: dyld/shared cache, libSystem, Mach traps and MIG, launchd/XPC, code signing policy, filesystems, graphics and IOKit user clients.
- Build a version/feature matrix for Catalina versus Monterey. Identify exactly what can be reused and what must be implemented.
- Preserve a QEMU reference boot as a debugging control; it does not replace the VMware target.
- Exit: source/provenance manifest and a reproducible boot/ABI investigation document with observed failures and next experiments.

## Phase 1 — Reliable ravynOS boot in stock VMware [serial boot/reboot and recovery GUI pointer, typing, menus and drag verified]

1. Fix stale EFI memory-map handoff and error handling. Unit-test invalid map keys, firmware descriptor strides, bounded retries and insufficient buffers.
2. Repair the upstream loader build reproducibly. Missing upstream BaseTools sources must be pinned and recorded; do not silently mix arbitrary tool versions.
3. Review physical allocations and kernel transition code, then change only failures supported by inspection or VM evidence.
4. Boot using the generic VMware guest type, retain serial logs, collect screenshots and exercise the shell through real keyboard input.
5. Validate SATA/HFS root, console input, process execution and a reboot cycle. Add VMX CPUID masks only if evidence establishes a CPU compatibility problem.
6. Exit: repeatable successful VMware boots, actual command interaction and machine-readable/logged kernel identity. No unlocker or VMware binary patch.

## Phase 2 — Real Apple userspace and downloaded CLI binaries [execution and file/process tests verified; packaging pending]

1. Obtain a version-matched Apple recovery/system image from Apple, verify it and record version, provenance and hashes. Keep original media untouched.
2. Extract/attach a disposable Apple userspace root. Resolve dyld, shared-cache, library, system-call and launch-service requirements explicitly. Keep ravynOS host/root functionality recoverable.
3. Run actual Apple-supplied CLI tools, then ordinary unmodified Intel macOS CLI releases downloaded from their maintainers (initial candidates: jq and ripgrep; confirm compatible versions).
4. Verify correct output, exit status, file I/O, process creation and dynamic linking. Document every unsupported operation and fix the required functionality rather than faking success.
5. Assess whether a chroot/namespace-like boundary on XNU supplies useful isolation. A directory change alone is not a Waydroid-equivalent container.
6. Exit: reproducible execution of genuine downloaded Mach-O programs, with exact versions, logs and assertions.

## Phase 3 — macOS services, graphics and desktop [Monterey four-core password desktop, Chess3D and downloaded CotEditor4.0.9 typing/save/quit/reopen now verified. Matching Monterey AMFI/CoreTrust/Image4/AppleKeyStore resolve old signing RPC/table mismatches. AVX1/2 enabled. AZ ordinary WindowServer automatic cold desktop/app reopen now passes; first-start graphics crash and broader stability remain open.]

1. Bring up real launchd/XPC/bootstrap services using the matching kernel ABI and filesystem layout.
2. Establish IOKit/IOGraphics framebuffer, display mode, events, keyboard and pointer support sufficient for a real WindowServer session. Identify unavailable user clients/drivers before selecting software or accelerated graphics paths.
3. Start login/session services and the macOS desktop. Exercise launch, menus, focus, typing, pointer navigation and application exit/relaunch.
4. Run ordinary Intel GUI applications downloaded from their publishers; select versions matching the tested OS. Record source URLs and hashes. Candidate categories: a lightweight Cocoa editor and a larger application such as VLC.
5. Real SMP now passes sysctl/commpage checks and real per-CPU user execution on 2, 4 and 8 vCPUs in the isolated stock-VMware diagnostic clone. All three counts have functional Catalina desktop/CotEditor edit persistence and clean native halt evidence. Eight CPUs passed again after a native reboot and reached the desktop on that retry, but its first boot had a WindowServer framebuffer-open failure; reliable eight-CPU startup is not accepted. Preserve the separate one-CPU known-good profile. Repeat per-configuration reboot/GUI/storage regression and investigate framebuffer ownership before promotion. A separate corrected-graphics candidate with an explicit 2 GiB task cap and automatic sleep disabled now passes a cold desktop/CotEditor save plus native reboot, file-hash persistence and all-eight execution retest. Manual system sleep is unsupported; repeated startup and interactive WindowServer recovery are not accepted. See SMP-DIAGNOSIS.md, logs/smp-runtime-audit-20261020.json and logs/smp-closefix-runtime.json.
6. Exit: responsive full desktop and functional third-party GUI app interaction on stock VMware, supported by screenshots and command/interaction evidence. SMP remains an explicit performance gate; a splash screen is insufficient.

## Phase 4 — Compatibility expansion and delivery

- Monterey actual-root boots run genuine Apple CLI tools on macOS 12.7.6 / 21H1320 with the custom Darwin 19.6 kernel. Exact Sandbox v80 and Monterey EndpointSecurity/Quarantine now pass their early-boot path; endpointsecurityd sets its early clients and launchd reports Early boot complete.
- A disposable stock-VMware COW profile with CarbonCore immovabletaskport disabled suppresses the prior RunningBoard SIGSEGV storm (67 exits to 0); effective feature-flag lookup and task-token RPCs remain unverified. A newly built Darwin 19 kernel exposes read-only kern.hv_vmm_present from VMware CPUID; macOS 12.7.6 / 21H1320 single-user mode reports 1. A 150-second normal boot records 0 watchdogd SIGILL exits and 0 RunningBoard SIGSEGV exits, but 1 logd SIGILL and 14 opendirectoryd SIGABRT exits. A later four-vCPU, 8 GiB COW run continues from `-s` single-user mode with `exit`: OpenDirectory stays alive, WindowServer and logind run, and the 1024x768 VNC frame remains on the kernel console. `loginwindow` is initially not running; `launchctl kickstart system/com.apple.loginwindow` starts PID 217 (`runs = 1`, no exit), but launchd has no `gui/501` domain and `user/501` is only a Background session. IORegistry has the ravynOS IOGOPFramebuffer but no IODisplayConnect, AppleDisplay, or IOFramebufferUserClient. Restarting WindowServer with `kickstart -k` hangs and moves its launchd state to `languishing` while PID 143 remains. The display/session cause is still unresolved; these findings point to an incomplete display connection or session trigger, not a proven root cause. See logs/monterey-kickstart-exit-singleuser-into-normal-20261022-s.txt, logs/monterey-loginwindow-display-registry-20261022-s.txt and logs/monterey-loginwindow-kickstart-vnc-20261022-s.bmp.
- Keep the preserved Monterey base root and Catalina baseline unchanged; use isolated COW profiles for follow-up work. Do not claim Monterey support without running and validating Monterey userspace.
- Package Windows VM launch/stop/capture scripts and Linux fetch/build/image workflows with precise prerequisites and recovery instructions.
- Verify a clean restart using documented steps. Recheck the VMware binary hash. Document supported features and concrete limitations.
- Exit: reproducible artifacts and instructions whose claims match tested behavior.

## Phase 5 — Alternative desktop with macOS apps [DEAD LAST]

Current official-source feasibility findings and the acceptance gate are in `ALTERNATIVE-DESKTOP.md`.

- Research KDE Plasma and AuraDE using their official source/documentation. AuraDE is `https://github.com/Cam396/aurade`; existing local work is reference-only and must not be modified for this phase without need.
- Distinguish KDE applications built for macOS from the Plasma desktop/compositor. A few Qt apps do not constitute a running alternative DE.
- Compare native Darwin ports, X11/XQuartz-based sessions and lighter desktops against the actual working graphics stack. Investigate a Waydroid-like graphics/IPC bridge only where kernel ABI and display ownership are explicitly handled.
- Select KDE, AuraDE or a better-supported alternative based on measured dependencies and implementation effort. Keep the working macOS path available.
- Exit: an interactive alternative desktop running while an ordinary downloaded macOS GUI app is usable concurrently. Verify focus, input, window movement and reopening the app. Separate boot choices, themed screenshots and a remote unrelated Mac are insufficient.

## Completion rules

Maintain this plan and NOTES.md after material changes. Keep milestones distinct from overall completion. Do not mark the goal achieved until the requested main result and final alternative-desktop requirement have been verified, or the user explicitly changes scope. If a hard limitation is found, document its exact evidence and continue independent work; do not label slow builds as blockers.

## Monterey checkpoint history through 2026-10-20 (superseded by 2026-10-22 update)

Current state: a four-vCPU normal multiuser Monterey 12.7.6 boot now passes exact Sandbox v80 registration and initialization, starts launchd, then panics at the mandatory EndpointSecurity early boot task, before WindowServer or loginwindow. The correct Monterey EndpointSecurity bundle (725 KB) and its Quarantine dependency do not yet link against the Darwin 19 kernel: 11 KPIs are unresolved. A Catalina EndpointSecurity bundle did link, but its early-client request failed with -536870206 (0xe00002c2). Exact Sandbox v80 does reach a clean single-user shell on four vCPUs. Thus graphics is not yet the proven blocker; the system has not reached it. Detailed serial evidence is in logs/monterey-sandbox-v80-instrumented-20261022-i-serial.txt, -j-serial.txt and -k-serial.txt; the failed correct-version prelink is logs/kernelcache-monterey-sandbox-v80-instrumented-monterey-es-20261022-l.log.


All 36 System shards pass complete post-remount byte/expected-metadata verification: 502,372 records, 27,288,940,692 file-data bytes and all 70,418 hardlink identities. Data independently passes 17,537 records (12,500 files, 4,994 directories, 43 symlinks), 755,581,384 file bytes and expected metadata. All 17 experimental HFS aliases pass preflight, creation and resolved device/inode checks. These are ordinary symbolic links, not APFS firmlinks. System verification is a checkpoint before intentional Data/alias directory changes. Evidence: logs/monterey-staging-runtime.json and its referenced phase reports.

Actual-root Monterey now reaches native CLI execution. The five-file, twenty-mapping dyld cache installs for PID1 with `errno=0 kr=0 installed=1`; the earlier chroot rejection remains intact. `/bin/echo` prints the requested markers, `sw_vers` reports macOS 12.7.6 / 21H1320, and `uname` reports the custom Darwin 19.6 kernel. FIPS POST and EndpointSecurity early-client setup pass. The service-port guard fix continues past the earlier launchd guard panic.

The next demonstrated mismatch was missing `IOPOL_TYPE_VFS_ALLOW_LOW_SPACE_WRITES`. The backport provides real get/set process state, the reference entitlement check, fork inheritance, and a kernel accessor using the existing 16-bit atomic flags. It also fixes a missing `break` in the pre-existing statfs-policy switch. Launchd, UserEventAgent and configd set the new policy successfully. Native probe v2 passes all nine checks, including inherited ON state, denied unentitled changes, unchanged state after denial, invalid command/scope/policy/type rejection, bad-pointer handling, and the existing statfs GET. Probe v1 is preserved with its two failed assumptions about an initial OFF state; launchd had already set ON before forking the probe. This API state does not add APFS reserve behavior to HFS.

The latest tested diagnostic candidate is images/services-monterey-iokit-allocator.vmdk (SHA256f5f398c22e8ca2a9ac6bd1fdde57eabee9d51386bd5357e046e34fc58a046a8d), selecting the native HFS root by UUID. UUID root selection succeeds with the native HFS root observed as both disk1s1 and disk2s1 across boots. This establishes unstable enumeration as a disk-number-selection hazard. Utility mounting now uses readonly format/content detection; repeated startup regression remains open.

Syscall545 extended proc identity passes12 native checks. Syscall539 now supplies genuine distinct READ capability for a documented task-info/VM-read subset, with25 native positive/negative checks passing. Unported port-producing/control APIs reject READ; conservative Catalina MAC checks remain. Genuine Monterey ps exits0 in both single-user and multiuser captures. Nonroot taskgated paths, exec/reset races/stress and Catalina regression remain untested. Evidence: logs/monterey-procinfo-runtime.json and logs/monterey-taskread-runtime.json.

Loaded Catalina Sandbox initializes but requires146 profile operations, while exact native Monterey compilation produces182 and its unchanged400-byte allow-default profile is rejected EINVAL. Direct Monterey-driver injection would misdispatch populated MAC callbacks. Proper compatibility requires audited dual-ABI dispatch plus real enforcement/allocator/filter paths. See logs/monterey-sandbox-profile-runtime.json and logs/monterey-sandbox-abi-audit.md.

Multiuser ps lists powerd/logd/configd/UserEventAgent/securityd/logind. All five bounded launchctl print requests time out; process presence is not service health. The reference slice-relative protected-header repair now keeps mds alive in a bounded capture and its former header abort is absent; full Spotlight functionality remains unverified. Earlier timed failure remains a powerd connection failure, not a proven kernel root-domain defect. No Monterey loginwindow, desktop or downloaded-app acceptance.

The working Catalina profiles and prior candidate artifacts remain preserved. The separate eight-CPU graphics candidate has native execution before/after reboot, GUI save/disk persistence, one controlled WindowServer restart followed by another GUI save and clean halt evidence. Manual sleep and repeated startup/matrix reliability remain open.

Next gates, in order:

1. Instrument the exact VFS authorization path for logd's mkpathat_np("/private/var/db/diagnostics/timesync",0755) EPERM, recording vnode path, credentials, MAC result and vnode authorization result. Do not label the HFS root as a Data volume; establish correct System/Data mount or firmlink semantics.
2. Capture opendirectoryd's CFBundle preflight/load error or dlerror for the exact /Search module chain; Search/Local configuration and the relevant binaries already match the Monterey payload, so the failing loader condition is not yet known.
3. Independently confirm watchdogd job/process presence and the effective immovabletaskport feature-flag value; trace task identity-token MIG IDs 3457/3458 before calling the RunningBoard plist setting a supported fix.
4. Repair the first causal service/ABI failures and repeat normal multiuser boots until launchd/XPC and required services remain healthy.
5. Reach actual WindowServer and loginwindow processes. Only then test VMware SVGA, keyboard/pointer interaction, Finder/Dock, downloaded Intel GUI apps and native halt/reboot.
6. Complete repeated boot/service/GUI/app validation and Windows/Linux packaging. Keep Catalina regressions and the preserved baseline.
7. Only after the macOS desktop and downloaded app work, do the dead-last alternative-desktop coexistence phase in Phase 5.
RUN-MONTEREY-BUILDER.md contains the builder inputs, disk roles and recovery steps. Detailed compatibility evidence remains in NOTES.md and MONTEREY-ABI.md. Full Monterey desktop, Monterey GUI-app acceptance, delivery and the overall goal remain incomplete.

## Latest runtime update (2026-10-22)

The exact Monterey Sandbox v80 bundle now passes the registration path on a four-vCPU normal multiuser boot: validation, profile translation, registration and mpo_policy_init all return success, and launchd starts. The earlier VNC-only apparent freeze was not proof of a kernel hang; serial capture now shows the actual next gate. Without EndpointSecurity, endpointsecurityd waits 30 seconds for its missing service and launchd panics. Injecting the 482 KB Catalina EndpointSecurity binary lets it link but it fails early-client setup with -536870206 (0xe00002c2), followed by a boot-task panic. The installed Monterey bundle is 725 KB and depends on Quarantine; its exact prelink attempt fails on 11 unresolved Darwin 19 KPIs. The kernel has not reached WindowServer/loginwindow on this path, so graphics is still an open later gate, not the present cause. The correct bundle also needs an exact-module v80 callback registration binding; otherwise its modern callback table would reach legacy dispatch. No desktop or Monterey GUI app is accepted.

The exact Sandbox v80 path also reaches a single-user shell and cleanly halts on four vCPUs. Runtime identity is macOS 12.7.6 / 21H1320 on Darwin 19.6. The current kernel, successful cache, disposable VM inputs, full serial logs and failed corrected-bundle prelink are recorded in the report paths above. Catalina baseline remains preserved.

The rebuilt SMP startup-contract kernel and ACPI bundle compile, and the isolated four-vCPU Catalina clone boots to a shell with four CPUs reported by sysctl and IOKit. Native per-core scheduler execution is still unproven: the first helper invocation omitted its required expected-count argument; a corrected retry found no probe binary in the freshly booted `/tmp` and exited 127. Both runs reached native halt. A reusable FAT16 probe VMDK is staged for a hash-verified retry; see `logs/smp-start-contract-runtime.json` and `logs/smp-start-contract-utils.json`.

The Monterey observer-enabled profile boots genuine macOS 12.7.6 userspace on the custom Darwin 19.6 kernel. Five native ABI/filter probes pass (60 MAC/filter checks, 25 task-read, 12 proc-info, 9 IOPOL and 8 dispatch/Mach cases). After leaving single-user mode, launchd lists many daemons, but all five bounded `launchctl print` queries time out; `notifyd` and `WindowServer` are absent from the captured process list. No Monterey desktop or downloaded GUI app is accepted. See `logs/monterey-iokit-userclient-filter-observer-runtime.json`.

### 2026-10-22 — EndpointSecurity prelink binding prepared; integration pending

Added a separate opt-in prelink path for the exact Monterey EndpointSecurity executable (SHA256 9c78dbf3c1204a2b6460694e8ce0e99b3e588573c4a0cd5348828bd0a0b1a47d). It clones the direct com.apple.kpi.dsep interface for that one module and aliases _mac_policy_register to _mac_policy_register_v80; Catalina EndpointSecurity and the shared donor interface are left on the legacy path. The prelink script requires the exact Monterey Sandbox v80 profile, Apple Quarantine, and unique cache/pseudo-interface destinations. Host identity/alias tests pass (55 checks); changed plktool C units compile, the dedicated tool help lists both explicit switches, the script passes Python compilation, and the scoped diff passes whitespace validation. Dedicated tool SHA256: 91e5605fc92a141f28aedab243dddd95f656befe687edd27aa47473ed07d9af9.

This is tool/source preparation only. No correct Monterey EndpointSecurity cache has linked and no VM used this alias. The exact v80 callback-registration path still needs EndpointSecurity-specific validation. The 11 kernel KPI implementations are being completed separately; cross-target syntax checks pass for all nine touched translation units, with focused host behavior/replay/hash checks still in progress. Do not claim Monterey multiuser or desktop success from this work.

### 2026-10-22 — EndpointSecurity kernel APIs implemented and cache linked

All 11 missing Darwin 19 KPI implementations are now in the kernel source with one real export per import. The patch preserves public structure layouts; only the private pipepair gains its shared monotonic ID. The pipe allocation guard also now checks for a failed allocation before taking member addresses. Validation: 5,016 extracted-source ASan+UBSan assertions pass (2,989 allocator and 2,027 process/pipe), all 9 touched translation units pass Darwin 19 cross-target syntax checks, and patch plus preparation-recipe replay are byte-identical. Processed typed descriptors remain unsupported. Patch SHA256 ea3f744a8506e6d1dd9a18244a187ef72a9716a5fa16f204c611f781b3b54122; reports are logs/monterey-endpoint-kpis-{host,syntax,validation}.json.

A full incremental XNU build compiles the changed C/C++ translation units and links successfully. Candidate kernel build/kernel-monterey-endpoint-kpis-20261022-a SHA256 7f70c01ed8f48d0276776c91092c4beaa6f63756d30cbc9b3825da27a11e67c9 defines all 11 providers; prior kernel and build logs are saved under build/monterey-endpoint-kpis-artifacts-before-20261022-a.

Updated the prelink driver to expose the new APIs in the owning IOKit, Libkern and private KPI stubs, including the explicit private-export aliases for the allocation functions. The exact Monterey EndpointSecurity bundle SHA256 9c78dbf3c1204a2b6460694e8ce0e99b3e588573c4a0cd5348828bd0a0b1a47d and Quarantine now link with the exact Sandbox v80 profile. The cache log records both hash-pinned modules mapping mac_policy_register to mac_policy_register_v80 and both EndpointSecurity and Quarantine being linked. Cache SHA256 4517d723f3dcf3acf7ab3ff0fa7334fefde2fac1b7ebdd0156aa8508cb7f891d; prelink log: logs/kernelcache-monterey-endpoint-kpis-20261022-a.log. EFI image SHA256 bb9454a599605f3d4c85efe4424eac098b613b654b35dfeef15796100f4eb1d8.

The fresh four-vCPU, 8 GiB disposable VM uses a new root COW overlay based on the preserved Monterey root and a unique serial pipe/VNC port. VM preparation is still in progress while hashing the 29.5 GB Windows-mounted base VMDK; the base has not been written and no VM boot has started. The alias and linked cache have no native runtime acceptance yet. Next: complete the VM preparation, capture a normal multiuser serial boot, verify EndpointSecurity publication and early clients, then follow any later launchd failures before attempting graphics.

## Latest Monterey runtime checkpoint - 2026-10-22

The matching Monterey Sandbox v80 plus EndpointSecurity/Quarantine cache on the Darwin 19.6 kernel gets past endpointsecurityd and launchd early boot. A follow-up four-vCPU, 8 GiB stock VMware A/B run used a fresh root COW overlay. In single-user mode, plutil changed /System/Library/FeatureFlags/Domain/CarbonCore.plist immovabletaskport.Enabled from its payload value true to false, and read it back as false. The VM then booted normally from the same overlay using the matching multiuser EFI image.

During the bounded 90-second normal capture, the kernel recorded 0 RunningBoard SIGSEGV exits versus 67 in the baseline; a single RunningBoard low-space event indicates it started. This strongly implicates the plist setting in the RunningBoard restart storm, but the effective FeatureFlags API value and task-token RPC result were not independently traced. This does not implement task identity tokens and is not yet a supported fix.

The next services still fail: 8 opendirectoryd SIGABRT exits, 8 watchdogd SIGILL exits, and 1 logd SIGILL exit, matching the diagnostic baseline counts. Launchd reports Early boot complete. The capture has no WindowServer or loginwindow process evidence; it records bootstrap-port construction only, and the final 1024x768 VNC image remains on kernel-console text. Monterey graphics, input, desktop, and GUI-app behavior remain untested.

The root overlay passes qemu-img check; the preserved base root kept the exact size and nanosecond mtime recorded before the run. The disposable VM was stopped and the Catalina baseline is the only VM left running. Full report: logs/monterey-featureflag-off-g-runtime.json; serial captures: logs/monterey-featureflag-off-g-singleuser-serial.raw and logs/monterey-featureflag-off-g-multiuser-serial.raw; VNC: logs/monterey-featureflag-off-g-vnc-final.bmp.

Next: symbolize the remaining service failures, verify the effective feature-flag state and task-identity call path, and fix the earliest demonstrated launchd/IPC compatibility failure. Then keep driving to a real WindowServer/loginwindow process before testing graphics or downloaded GUI apps.


### 2026-10-22 — Monterey hypervisor sysctl runtime test; two service gates remain

The Darwin 19.6 kernel now exposes Monterey's read-only kern.hv_vmm_present, backed by the VMware CPUID VMM bit. Kernel build kernel-monterey-hv-vmm-present-20261022-b SHA256 58ceaeb18b9b56fa0b462b342c6f1b0803d398e60c960218736b2161de735215 was prelinked with the pinned Monterey Sandbox v80, EndpointSecurity and Quarantine cache (SHA256 af77fd410725cd4c51b0b019a33d0e9c4257c259797bc3deef2a4795bb4280ef). A four-vCPU, 8 GiB other-64 stock VMware profile, with no unlocker, booted macOS 12.7.6 / 21H1320 on that kernel. In its single-user shell, sysctl kern.hv_vmm_present returned 1; uname reported Darwin 19.6.0.

The next 150-second normal multiuser capture recorded no watchdogd SIGILL exit and no RunningBoard SIGSEGV exit. endpointsecurityd set early boot clients and launchd reported early boot complete. The same capture recorded one logd SIGILL and fourteen opendirectoryd SIGABRT exits. The latter aborts at _update_nodeconfig_from_config with “No modules for /Search - aborting”; module binaries/config match the original Monterey payload, but the CFBundle/dlopen error itself still needs capture. Logd traps after mkpathat_np("/private/var/db/diagnostics/timesync",0755) returns EPERM. Root translation for /System/Volumes/Data separately failed with EINVAL because the path resolves to an ordinary directory in the single-HFS root; this motivates a canonical path/firmlink audit but does not yet prove the cause of logd's EPERM. Do not bypass the volume-root check or mark the whole HFS volume as the Data volume.

There is still no WindowServer or loginwindow process-start evidence. The VNC framebuffer is 1024x768 Darwin kernel-console text, so Monterey graphics, input, desktop, and GUI applications remain untested. The watchdogd exit count is zero, but the kernel trace does not capture process starts, so job presence/health still needs independent confirmation.

The test root was a fresh 16–31 MB COW child of the CarbonCore-flag-off diagnostic overlay; qemu-img check passed and the 29,476,519,936-byte preserved base root was not the write target. A clean guest halt was followed by a VMware soft-stop that hung; only this disposable VM was hard-stopped. vmrun list now shows the preserved Catalina baseline alone. Full report: logs/monterey-hv-vmm-present-20261022-b-runtime.json. Serial, VNC BMP and single-user sysctl transcript are stored in the Windows workspace logs folder. The compiled source patch is patches/monterey-hv-vmm-present.patch.

Next: instrument the exact VFS authorization decision for logd's path and expose the actual /Search module-load error. The Monterey desktop, downloaded GUI app, delivery workflow and last-priority alternative desktop remain open.

### 2026-10-22 - logd path identity now passes; opendirectoryd still blocks Monterey GUI

A focused Darwin 19.6 kernel experiment registers the existing /private symlink vnode as the firmlink source for /System/Volumes/Data/private. On a fresh 150-second stock VMware Workstation 26.0.0 build-25388281 multiuser boot, vn_getpath changed from /System/Volumes/Data/private to /private (source_type=VLNK, target_type=VDIR, same HFS mount, set_error=0). The unmodified Monterey Sandbox then allowed logd's diagnostics-directory creation: Sandbox, vnode authorization, and vn_create all returned zero. No logd exit occurred. This is a pathname-identity compatibility mapping; it does not create a separate APFS Data volume or bypass policy.

The next gate remains opendirectoryd: 14 SIGABRT exits occurred in the capture. The matching failure was previously symbolized in _update_nodeconfig_from_config while opening /Search with "No modules"; the exact CFBundle/dlopen failure is still unknown. No WindowServer or loginwindow startup evidence appears. The 1024x768 VNC capture remains the Darwin kernel console. watchdogd and RunningBoard had zero exits in this window, which does not prove either service is healthy.

The test used a disposable child VMDK. qemu-img check passed and the preserved 29,476,519,936-byte Monterey base retained its recorded size and nanosecond mtime. The test VM was stopped; the pre-existing Catalina VM is the only VM left running.

Evidence: logs/monterey-private-vnode-alias-20261022-d-runtime.json, logs/monterey-private-vnode-alias-20261022-d-serial.raw, and logs/monterey-private-vnode-alias-20261022-d-vnc-final.bmp. The scoped source change is patches/monterey-private-vnode-alias.patch (SHA256 63bfbafc22b26c3e86e7fcc4a350e9e576232ef126b2209f5ba74f6c1c7d5982).

Next: inspect this boot's unified logs for the /Search module-load error now that logd can create its store; diagnose and repair OpenDirectory's actual failure; implement/verify any required Darwin 21 Mach service APIs, including identity-token RPCs 3457/3458 where the runtime trace confirms they are needed; then establish a correct Data-volume/firmlink model and progress through healthy launchd services, WindowServer, loginwindow, input, and ordinary downloaded GUI apps. Keep the alternative desktop phase last.

### 2026-10-22 — Framebuffer probe exposed an exclusive-client cleanup trap

A disposable Monterey child reached the normal multiuser state with WindowServer running, loginwindow kickstarted, no `gui/501` login session, and VNC still showing the kernel console. A root `IOServiceOpen(IOFramebuffer, type 0)` then succeeded in the live test and caused `IODisplayConnect display0` plus `AppleDisplay` to appear in IORegistry, but VNC did not become a desktop. Later opens as root and UID 88 printed kernel `kIOReturnExclusiveAccess` (`0xe00002c5`) and returned generic `kIOReturnUnsupported` (`0xe00002c7`) to userspace.

A GPT-6.1 Sol source audit explains the mismatch: the base `IOService::newUserClient` wrapper masks the framebuffer's ExclusiveAccess result as Unsupported when no fallback IOUserClient class exists. The framebuffer user client sets `fServerConnect`; the active `IOFramebuffer::extClose()` implementation has its close-work path disabled, so the first successful diagnostic open can leave that single connection occupied. This strongly implicates the probe in the later errors, but the exact live owner/stale pointer has not yet been proven. Do not interpret the UID 88 result as a permission failure, and do not open the framebuffer from the shell again in this child.

This probe contamination happened after the original blank-console observation; it does not explain why the untouched boot initially had no visible desktop. The child was not reset: the attempted `vmrun reset` client hung and was stopped, while both the preserved Catalina VM and forensic Monterey child remained listed as running. Keep this child as evidence. The separate `smp-framebuffer-close.patch` build exists, but the canonical Monterey graphics bundle used here is still the old no-op-close variant.

Next: boot a fresh COW child from the pre-probe Monterey root and observe before any framebuffer open. Record WindowServer state, IOFramebufferUserClient diagnostics/registry ownership, launchd GUI/user domains, and VNC output. If a client is already present, identify its task; if no client is present, trace the original WindowServer startup gate. Only after this clean observation should the close-path patch be considered for a separate candidate.

Evidence: `logs/monterey-iofb-open-probe-gop-20261022-s.log`, `logs/monterey-iofb-open-probe-gop-uid88-20261022-s.log`, `logs/monterey-post-iofb-open-registry-20261022-s.txt`, `logs/monterey-framebuffer-enumeration-20261022-s.txt`, and `logs/monterey-after-iofb-open-20261022-s.bmp`. The forensic runtime remains disposable; the Catalina baseline is preserved.

### 2026-10-22 — Clean Monterey boot confirms WindowServer never claims the framebuffer

Prepared and booted a fresh four-vCPU, 8-GiB EFI `other-64` COW child from the pre-probe `monterey-root-launchd-graphical-observer-foreground-multiuser-20261022-r.vmdk` overlay. VMware Workstation 26.0 was unmodified, SVGA 3D was disabled, and no unlocker was used. The new profile has a unique VMX, NVRAM, serial pipe and VNC port 5987. The initial framebuffer-open probes were not repeated.

A root LaunchDaemon in this child waited 75 seconds after normal boot, then recorded process and IOKit state to the serial console using only `ps` and read-only `ioreg` queries. WindowServer was present (PID 151); logind was present; loginwindow's launchd job was `state = not running`, `runs = 0`; `gui/501` did not exist and `user/501/com.apple.loginwindow` was absent. IOKitDiagnostics reported `IOGOPFramebuffer=1`, `IOFramebufferUserClient=0`, `IODisplayConnect=0`, and `AppleDisplay=0`. Direct registry enumerations for the user client, display connect, and AppleDisplay returned no entries. The final 1024x768 VNC capture remained on Darwin 19.6 kernel-console text.

This is the clean-boot baseline for the graphics gate. It establishes that the original blank-screen state has no framebuffer user client or display connection to be “stuck exclusive”; the earlier successful test open likely contaminated the forensic child afterward, but did not cause the original state. The current blocker is why a running WindowServer never claims IOGOPFramebuffer and why launchd leaves loginwindow stopped. The separate framebuffer `extClose` repair remains a follow-up for probe cleanup, not a demonstrated solution to the original no-client condition.

Evidence and checks: `logs/monterey-framebuffer-clean-20261022-t-runtime.json`, `logs/monterey-framebuffer-clean-preprobe-20261022-t-serial.raw`, and `logs/monterey-framebuffer-clean-multiuser-20261022-t-vnc-final.bmp`. The runtime snapshot script SHA256 is `981912958f6d18a557cfe7f8b1c115afc8deda12dd52d56e245e110226395c35`. The preserved Catalina VM and the earlier Monterey forensic child remain running; the clean child remains disposable and isolated.

Next: inspect this boot's WindowServer unified logs and its launchd job/environment for the first display-discovery or connection error without issuing IOServiceOpen. Determine whether WindowServer rejects the IOGOPFramebuffer match, never reaches framebuffer discovery, or exits/blocks before its open path. In parallel, trace why loginwindow's system job remains `runs = 0` and why no console/gui/501 session is created. Only after capturing that baseline should a repaired framebuffer-client/close implementation or another open probe be tested in a separate COW candidate. Monterey desktop, mouse/keyboard acceptance and GUI apps remain unverified; packaging and the last-priority alternative desktop remain later milestones.


### 2026-10-22 — CoreDisplay GPUWrangler fallback A/B; desktop still blocked

The first setter used `defaults write` with absolute plist paths. The guest rejected both writes and created neither file, so that boot was **not** a valid preference test. I corrected the setup in the disposable `monterey-core-display-gop-fallback-20261022-u` profile, a four-vCPU, 4-GiB EFI `other-64` VMware COW child (SVGA 3D off, no unlocker), based on the preserved pre-probe R overlay. The root was mounted read-write only in this child. `plutil` created both preference files directly; `plutil -lint` returned `OK` for each, extraction returned `false` for `useGPUWrangler` in each, and both files have SHA256 `548a33ef7ea7353d335854f63dae25889cd8ff3625dc2d13d453742ee0eef573`. The per-user copy is owned by UID/GID 88 (`_windowserver`). `defaults read` did not resolve these absolute file domains in single-user mode, so the file content and ownership—not that command—are the verified setup evidence.

After continuing to normal multiuser, the four-minute serial capture found WindowServer PID 182 in `state = running`; `loginwindow` remained `state = not running`; `gui/501` and `user/501/com.apple.loginwindow` were unavailable. The final 1024x768 VNC image still shows Darwin 19.6 kernel-console text. Thus no desktop or login UI was reached. This run's observer only queried process and launchd state; it did **not** capture IORegistry/IOKitDiagnostics or CoreDisplay preference-consumption logs. We therefore cannot yet say whether CoreDisplay consumed the setting or whether the display connection/client changed.

The failed initial attempt is in `logs/monterey-core-display-gop-fallback-20261022-u-pref-set-and-boot-serial.raw`; corrected boot evidence is `logs/monterey-core-display-gop-fallback-20261022-u-pref-set-verified-and-boot-serial.raw` (SHA256 `aac8859ed52e83dbe9a31a88aa68d0e422164f09476e91bc564c5591aba60a40`) and `logs/monterey-core-display-gop-fallback-20261022-u-vnc-final.bmp` (SHA256 `01cc06387f0b8b70ec411abd845a2572c82890da1d5536aa197949187a93b595`). The base Monterey disk and Catalina VM remain preserved.

Next: add read-only IORegistry/IOKitDiagnostics and targeted WindowServer/CoreDisplay log capture to a fresh COW observer, keep the verified preference files, and do not call `IOServiceOpen` from a shell. Confirm whether a display connection or framebuffer user client appears before selecting another fix. Catalina remains the only verified macOS desktop; Monterey desktop, downloaded GUI-app interaction, delivery/packaging, and the last-priority alternative desktop remain open.


### 2026-10-22 — CoreDisplay system preference A/B with read-only IOKit snapshot

The first setter attempt using `defaults write` with `.plist` absolute-path domains failed and created no files. The corrected disposable profile `monterey-core-display-gop-fallback-20261022-u` has valid system and per-user plists with `useGPUWrangler=false`; both `plutil -lint` checks passed, `plutil -extract` returned `false`, and both files hash to `548a33ef7ea7353d335854f63dae25889cd8ff3625dc2d13d453742ee0eef573`. In the normal boot observer, `defaults read /Library/Preferences/com.apple.CoreDisplay useGPUWrangler` returned `0`; the `/var/empty` absolute domain still did not resolve. A Sol source audit resolved the scope: CoreDisplay calls `CFPreferencesCopyValue` for `com.apple.CoreDisplay` with `kCFPreferencesAnyUser` and `kCFPreferencesCurrentHost`; CFPreferences maps that to `/Library/Preferences`, so the root system plist is the relevant setting and the per-user copy is unnecessary. The earlier no-retry interpretation of GPUWrangler was also incorrect: `_CGXMappedDisplayStart` rechecks `useGPUWrangler` after the GPUWrangler setup and can branch to direct IOKit framebuffer matching/open. This run took that false-setting candidate through a new observer; it did not call `IOServiceOpen` from a shell.

After normal boot, WindowServer PID 153 was `state = running`, `runs = 1`, `last exit code = (never exited)`. The read-only registry snapshot found `IOGOPFramebuffer=1` and `IOFramebuffer=1`, both active/matched, but `IOFramebufferUserClient=0`, `IODisplayConnect=0`, and `AppleDisplay=0`. The framebuffer advertises 3,145,728 bytes. `loginwindow` remained `state = not running`, `runs = 0`; no GUI login session appeared. VNC remained 1024x768 Darwin 19.6 kernel-console text. The correct system preference therefore did not produce a display connection/client or desktop; the current graphics gate is the direct WindowServer-to-IOFramebuffer attach path, not merely the default GPUWrangler branch.

The captured launchd diagnostics also show `getpwuid(501)` failing because no user record exists, but the `user/501` domain was queried by our observer immediately before the associated agent error. Treat this as a confirmed UID lookup defect to test independently, not as proof that it caused system `loginwindow` to remain stopped. `loginwindow`'s launchd plist is MachServices-only with no `RunAtLoad` or `KeepAlive`; `runs = 0` means no activation request was observed, rather than an exec failure.

Evidence: `logs/monterey-core-display-gop-fallback-20261022-u-pref-set-verified-and-boot-serial.raw`; `logs/monterey-core-display-gop-fallback-20261022-u-iokit-install-and-boot.raw`; `logs/monterey-core-display-gop-fallback-20261022-u-iokit-and-multiuser-serial.raw` (SHA256 `451e19e0ef0301de3e56db3f1c781544f43975e66a5fa90577fd23fb6058706`); and `logs/monterey-core-display-gop-fallback-20261022-u-iokit-vnc-final.bmp` (SHA256 `c46efd3d178121c0e4900dcf85d67ba60414637f15ad8e84be1fe8f10a32687a`). The test is a four-vCPU, 4-GiB stock Workstation EFI `other-64` VM with SVGA 3D off, no unlocker, and a COW root based on the preserved pre-probe R overlay. The Catalina VM and Monterey base remain unchanged.

Next: run a small native read-only helper that makes the exact `CFPreferencesCopyValue` call (AnyUser/CurrentHost) and reports its result under UID 88; then capture WindowServer/CoreDisplay diagnostics or a process sample to learn why direct framebuffer matching/open has no resulting client, without probing the framebuffer from a shell. Separately verify UID 501 lookup without first creating its launchd domain. Monterey still has no desktop, keyboard/mouse acceptance, or downloaded GUI-app interaction; packaging and the last-priority alternative desktop remain open.


### 2026-10-22 — Monterey kernelmanagerd request captured; compatibility adapter not implemented

A fresh four-vCPU, 4-GiB stock VMware Workstation EFI other-64 COW child booted macOS 12.7.6 / 21H1320 on Darwin 19.6.0 with the diagnostic-only kernelmanagerd=1 boot argument. The read-only hw.use_kernelmanagerd sysctl returned 1; genuine /usr/libexec/kernelmanagerd (PID 79) and WindowServer (PID 124) ran. This advances the evidence beyond earlier profiles that did not start kernelmanagerd.

The exact DaemonReady request has no arguments. The local kernel treated it as an unknown predicate and returned -603947003 (kOSKextReturnInvalidArgument); Monterey's reference behavior is kIOReturnNotReady until IOKit daemon activation. The subsequent loadfilesetkc request asks for /System/Library/KernelCollections/SystemKernelExtensions.kc, sets Enable DriverKit Shared Region=1, and contains 14 codeless records: 12 DEXTs and two legacy KEXTs (AppleMobileDevice and AppleKextExcludeList). The kernel again returns -603947003 without processing the request. The ACPI IOPlatformExpertDevice remains busy=1 at 123,611 ms, and a 1024x768 VNC capture still shows kernel-console text. No Monterey desktop was reached.

This identifies the immediate missing compatibility path, not the complete desktop blocker. Darwin 19 cannot load the SystemKC fileset, and it lacks DriverKit-specific shared-region selection. A faithful opt-in adapter must authenticate the full collection-management entitlement, return the real SystemKC failure, process only codeless personalities supported by the kernel, defer DEXT matching until its memory-region and cache-path rules are implemented, and release the existing IOKit startup completion once. A dummy shared-region flag or success response would misrepresent support.

The isolated VM was stopped after capture. Its root COW overlay passes qemu-img check; the Catalina desktop and pre-existing Monterey U profile remain running. Evidence: logs/monterey-kernelmanagerd-gate-20261022-z-runtime.json (SHA-256 ea15e05ba8314e988879764a6162cee2d348388cd79b719a83b64d9091c0e584), serial capture logs/monterey-kernelmanagerd-gate-20261022-z-serial.raw (SHA-256 57641819492a26b0cb06fd1ba91de3368a9475b86f6095248e0404d07f362476), VNC image logs/monterey-kernelmanagerd-gate-20261022-z-vnc-final.bmp, and linked diagnostic kernel build/kernel-monterey-kernelmanagerd-gate-20261022-z.

### 2026-10-22 - Legacy kernelmanagerd adapter reaches WindowServer; Monterey desktop still blocked

A fresh four-vCPU, 4-GiB EFI other-64 COW boot used stock VMware Workstation 26.0, with no unlocker, SVGA 3D disabled, and both opt-ins kernelmanagerd=1 and kernelmanagerd_legacy=1. The new kernelmanagerd path handled Monterey's real DaemonReady and loadfilesetkc requests. It registered the two supported codeless legacy KEXTs (AppleKextExcludeList and AppleMobileDevice), deferred all twelve DEXTs, published 75 legacy personalities, left the unsupported DriverKit shared region disabled, preserved the real unsupported SystemKC result -603946979, and completed legacy startup once. Host concurrency tests pass, but the runtime capture did not directly sample the ACPI root busy count or independently verify native IOKit resource publication.

The boot advanced to WindowServer, which aborted with SIGABRT during CoreDisplay _CGXMappedDisplayStart. Exact disassembly identifies the executed assertion as CoreDisplay::Assert at MappedDisplay.cpp line 5464 with assert(false), carrying a Driver Error summary format that reports framebuffer open counts and WindowServer context. The captured PC is the return address from this assertion call. A nearby r == kIOReturnSuccess assertion at line 5299 is a separate block reached from another jump target; adjacency does not establish that it executed. The aggregate failure values and exact failing call or stage remain under audit.

WindowServer subsequently retried nine times; launchd reports runs = 9 and last exit code 1. Repeated IOGOPFramebuffer kIOReturnExclusiveAccess messages begin after the first abort. They are follow-on evidence and do not identify which stage failed in the first display connection attempt. A newUserClient success by itself would not prove final IOServiceOpen success because later validation, owner registration, or an external method can fail. loginwindow remained stopped with runs = 0; the final VNC capture remained Darwin kernel-console text. No Monterey desktop or application was reached.

Next: finish the static trace of the aggregate-error predecessor and distinguish framebuffer user-client creation, full IOServiceOpen completion, and any first external method. Then use a fresh COW to capture only that boundary; do not probe the framebuffer from a shell. After WindowServer stays alive, continue through display publication, loginwindow/gui session, input, and downloaded GUI applications. Windows/Linux packaging and the alternate desktop are later gates.

Evidence: logs/monterey-kernelmanagerd-legacy-adapter-20261022-a-runtime.json, logs/monterey-kernelmanagerd-legacy-adapter-20261022-a-serial.raw, logs/monterey-kernelmanagerd-legacy-adapter-20261022-a-vnc-final.bmp, logs/monterey-kernelmanagerd-legacy-adapter-20261022-a-symbolication.txt, the adapter patch/kernel and host-test report. The COW passes qemu-img check; after stopping the candidate, vmrun list showed only the preserved Catalina and Monterey U profiles.


### 2026-10-22 — Full WindowServer framebuffer trace passes; login/session gate remains

A fresh four-vCPU, 4-GiB EFI other-64 COW boot on stock VMware Workstation 26.0 (no unlocker, SVGA 3D disabled) used the opt-in legacy kernelmanagerd adapter plus trace-enabled Darwin 19.6 kernel and rebuilt IOGraphics KEXT. Monterey 12.7.6 / 21H1320 started WindowServer PID 123, which remained running (`runs = 1`, no exit) throughout the bounded capture. The VNC output remained 1024x768 kernel-console text.

The complete type-0 framebuffer IOServiceOpen succeeded, including newUserClient, filter resolution (`no-policy`), and owner registration. WindowServer then dispatched display-mode, pixel-format and cursor selectors. Mode set, cursor setup, and most queries returned success; two selector-18 requests returned Unsupported and one selector-1 request returned NotReady. Both critical client mappings succeeded: type 110 VRAM, 3,145,728-byte descriptor / 0x300000 map; type 100 cursor, 8,126,704-byte descriptor / 0x7c00f0 map. This disproves the earlier hypothesis that this run aborts because the initial framebuffer open or these mappings fail. It does not demonstrate a rendered desktop.

At the same observer snapshot, launchd reported system/com.apple.loginwindow `state = not running`, `runs = 0`; no `gui/501` domain or `user/501/com.apple.loginwindow` service existed. A distnoted agent log contains `getpwuid(501)` username-not-found, but we have not established that this account lookup prevents loginwindow activation. The current blocker is the launch/session/display-presentation path after framebuffer mapping. Next, use an isolated COW to test loginwindow activation with the successful framebuffer path present, record whether a login UI/session appears, and separately verify the console account database. Then test keyboard/pointer interaction and a downloaded native GUI app.

Candidate c's root COW passes `qemu-img check`; the candidate was stopped after capture and only the preserved Catalina baseline and pre-existing Monterey U profile remained running. Candidate b's KEXT selector silence is not evidence: that run rebuilt the kernel but not IOGraphics. Candidate c rebuilt both and is the authoritative selector/mapping trace. Full report: `logs/monterey-windowserver-framebuffer-filter-trace-20261022-c-runtime.json`; serial `logs/monterey-windowserver-framebuffer-filter-trace-20261022-c-serial.raw`; VNC images `logs/monterey-windowserver-framebuffer-filter-trace-20261022-c-vnc-{early,final}.bmp`; trace source patch, kernel, KEXT and prelinked cache are recorded in the report.


### 2026-10-22 — loginwindow activation works; login UI remains absent

A fresh 4-vCPU, 4-GiB stock VMware Workstation 26.0 EFI other-64 COW candidate booted the same Monterey 12.7.6 / Darwin 19.6 trace-enabled kernel after a single-user setup. The full WindowServer framebuffer open and VRAM/cursor mappings completed. The registry contains an `IOFramebufferUserClient` object plus registered/matched `IODisplayConnect display0` and `AppleDisplay`.

At the normal-boot observer snapshot, `system/com.apple.loginwindow` had `runs = 0` and was not running. A root one-shot observer waited 90 seconds after launchd startup, then ran `launchctl kickstart system/com.apple.loginwindow`; it returned 0. Launchd showed the service running with `runs = 1`, PID 229, `active count = 1`, and `last exit code = (never exited)`. WindowServer (PID 136) and logind (PID 121) were also running. This proves the service can be started; it does not prove the UI or a user session works.

The same observer found no user with UID 501 (`id 501: no such user`). `dscl . -list /Users` reported `Load failed: 5: Input/output error` while listing system service accounts and root. The earlier distnoted `getpwuid(501)` error is consistent with the missing account, but this remains an unproven cause. A VNC capture taken more than two minutes after the kickstart remained on Darwin 19.6 kernel-console text; no login UI or desktop appeared. Thus the current blocker is after framebuffer mapping and loginwindow process activation: establish why no visible login surface/session is created and whether account-directory state contributes. Next gather loginwindow/WindowServer process samples and focused launchd/OpenDirectory logs, then test the session creation path.

The candidate root COW passes `qemu-img check` and was hard-stopped after the VMware Tools soft-stop could not complete. `vmrun list` then showed only the preserved Catalina VM and the pre-existing Monterey U VM. No Monterey keyboard/pointer or GUI-app acceptance was possible. Runtime report: `logs/monterey-windowserver-loginwindow-kickstart-20261022-d-runtime.json`; serial and VNC evidence are referenced in that report.


### 2026-10-22 — Loginwindow starts; process sampling and Directory Services need a narrower probe

Two further fresh COW runs repeated the full framebuffer trace and explicitly kickstarted system/com.apple.loginwindow after normal startup. Candidate e showed loginwindow PID 226, WindowServer PID 136, and opendirectoryd PID 100 running. `dscl` returned the root record but also reported `Load failed: 5: Input/output error`; `id 501` said no such user. Root and `_windowserver` dslocal record files exist. VNC remained on kernel-console text. `pgrep` could not list processes because sysmond denied its request for missing entitlements, so it produced no samples.

Candidate f read WindowServer/loginwindow PIDs from launchd rather than pgrep. `/usr/bin/sample` then failed `pid_for_task` with Mach error 5 and stopped at “processing symbols”; no usable call stacks or completion marker were captured before the bounded serial window ended. This identifies process task-port access as a diagnostic limitation, not as the cause of the missing desktop. The serial evidence still shows loginwindow PID 245 running after a successful kickstart, with VNC on kernel-console text. Both COW disks passed `qemu-img check` and both exact disposable VMs were stopped; `vmrun list` showed only the preserved Catalina and pre-existing Monterey U profiles.

The next probe should avoid pgrep and unbounded symbol processing: inspect the dslocal user files and launchd/OpenDirectory logs directly, then run a sampler to an output file under a hard timeout or use launchd process state APIs. Determine whether Directory Services EIO, the missing UID 501 record, the loginwindow bootstrap/session path, or WindowServer drawing is the first failure. Do not promote process start, display registry publication, or framebuffer mapping to desktop acceptance. Reports: `logs/monterey-windowserver-loginwindow-sample-20261022-e-runtime.json` and `logs/monterey-windowserver-loginwindow-sample-20261022-f-runtime.json`.


## ARM64 VM checkpoint — 2026-10-28

Independent Darwin ARM64 track now produces genuine kernel serial output in QEMU raspi3b/Cortex-A53. MMU, VM memory, zones, scheduler, Mach IPC, kernel threads, logging and KDP initialize. Removed the BCM2837-only forced KDP wait; boot reaches PE_init_iokit and panics because no bcm2837 platform driver attaches. Built-in personality XML is empty/malformed. No root filesystem, shell or ARM macOS apps yet. The next work is real IOKit platform registration and interrupt/timer/storage support, not disabling the platform panic.

Evidence: arm64/logs/no-forced-kdp-01-miniuart.raw and .json; input manifests arm64/images/no-forced-kdp-01/inputs.json. Kernel SHA256 a036c68e5b4b1194e12adbeb866a4d78e5740fd8695d3d4745a85439196e94bf. Source patches and detailed reproduction/acceptance gates are in arm64/docs and arm64/README.md. X64 remaining work remains in X64-REMAINING.md; accepted VMware disks unchanged.

Build required a real AArch64 compiler, ARM header overlays and MIG target, real ARM runtimes, limited source portability fixes and a correct Mach-O/Apple device-tree/boot_args loader. Corrected boot-argument placement, Cortex-A53 CPU baseline, mandatory 64-byte entropy and /defaults node. Probe success codes are harness completion, not complete Darwin boot.


## ARM64 Pi 5 core model — 2026-10-28

User asked to get the platform attached and emulate the Pi 5 as closely as possible. Implemented RavynBCMPlatform using real IODTPlatformExpert matching/enumeration, skipping only an actually zero-size optional built-in personality section. Finalized the capped discovered CPU count after platform startup, resolving the commpage wait. Attached on both Pi3 control and custom Pi5-core.

Pinned QEMU11.1.2 source4fc49f46dc95d4a27de2509e7fceb2931e91faeb; local ravyn-pi5-core inherits virtual-platform infrastructure but exposes four Cortex-A76 cores (MPIDR0/100/200/300),8GiB low DDR, GICv2 distributor107fff9000/CPU107fffa000, debug PL011107d001000/SPI121,54MHz architectural counter. RP1/BCM2712 storage/VideoCore7/EEPROM/PMIC/nativePCIeUSBnetwork absent; this is an explicit core development approximation, not full Pi5 emulation or hardware boot. ActualDarwin remainscpus1. OldBCMboard compileconfig reused with runtimeDTI/O selection.

Fixed8GiBbootstraptable exhaustion (8->32hardwarepages), page-vs-byte assertion, and A53-onlylocaltimerrouterwrite. Real PL011polledconsole and GICearlytimerIRQhandler implemented. StandaloneGICcontrolcaught wrongPPIwiringafterexpandinginterruptcount; fixed QEMUindex, then actualDarwinrecorded247and246timerIRQsoncoldb/c. Kernelindependentlyreports8GiB and16KiBsoftwarepages. NoIRQdeliverybypass. Scopedsource/QEMUdiffchecks pass; Pi3latestkernelregressionattachesandreachessamepthreadgate.

CurrentkernelSHA542ee8937d097ba0f631895820303eb1f28111b13dd0db9a7473b3aac224892d; QEMUbinarySHA2844d5943c32910de7c2b3bf1778819c4fce4f8e65f3605e6a33bda96f4b5a79. FullPI5-CORE.md and logs/pi5-platform-acceptance.json. Inputs images/pi5-core-03. Acceptedprobespi5-core-03-cold-b/c; fullrawserial,CPUQOM,physicalkernelstate,exceptiontraceandmemorytreepreserved. Earliercold-a pre-QEMUPPIwiringfixhaszeroIRQcountandisnotinterruptacceptance. Failedfirst03QMPconnectionracepreserved; subsequentrunnerretriesreadiness. One1.5GiBrepeatedexceptiondebugtracewastrimmedtofirst64KiB; firstboundedfailuretraceintact. DiagnosticgdbhelpersnowdisableverboseQEMUexceptiontraces.

Next: build/register realARMpthreadkernelcomponent (kern_init.c/kern_support.c/kern_synch.c and pthread_start/pthread_kext_register) through properstartup, notsuppresspanic; thenrootstorage/PID1 andnativeSMP. CurrentrealBSDpanic: pthread kernel extension not loaded(functiontableNULL). Platformattachment/coremodelmilestoneONLY, noOSboot/shell/macOSARMappacceptance. X64acceptedVMs/artifactspreserved; remainingX64fileunchanged.


## ARM64 root and diagnostic PID 1 checkpoint - 2026-10-28

The real Darwin 19.6 ARM64 kernel now mounts a 32 MiB HFS+ RAM-disk root, mounts devfs, and executes our static ARM64 diagnostic init as PID 1 on the partial ravyn-pi5-core model. Two independent 15-second cold runs pass getpid, open, dup2, write, gettimeofday, an unmapped user-pointer EFAULT check, and timed select/heartbeat returns. This is our small assembly test program installed at /sbin/launchd for the kernel init path; it is not Apple launchd, macOS ARM userspace, an interactive shell, or a desktop. Actual Darwin remains one CPU; QEMU exposes four A76 cores, with 8 GiB recognized.

Built the real pthread sources and registered their actual function table in the normal KEC startup phase. Fixed private-global symbol collisions and used the real priority-header helpers. Built a limited LibTomCrypt v1.18.2 provider: real AES ECB/CBC 128/192/256, MD5/SHA1/SHA256/SHA384/SHA512, existing XNU HMAC and seeded early RNG. All 28 independently generated known-answer checks pass in the guest before registration. Unsupported algorithms remain NULL; the source tree's dummy crypto handlers were not registered. Apple corecrypto reference checkout is not used in the build.

Built the real HFS driver and registered its IOResources/IOBSD personality. The C++ part uses the actual embedded-kernel vtable ABI, rather than the desktop SDK layout. Static HFS does not retain an unloadable KEXT load tag; regular builds keep their original behavior. The loader reserves and describes the RAM disk in the Apple device tree and selects rd=md0. Root mount exposed a compressor pointer-packing base that was above the zone map: BCM now encodes offsets from the zone map base, retaining the existing startup round-trip checks for both ends. Memory-pressure compression is not yet validated.

A76 hardware PAN exposed a copyinstr permission-fault loop: the old A53 board configuration omitted user-access toggles. Runtime feature detection now initializes/restores PAN on CPUs that implement it, clears it only around checked copy operations, and skips PAN registers on A53. The register-form write requires bit 22, not integer 1; initial candidates caught this with the retained assertion. Valid user copies plus an unmapped-pointer EFAULT and repeated syscalls pass in the accepted candidate.

Accepted kernel SHA256 29ebf9bd91fbd01166ce86e4c7955ae431ac77870124e0fa56f37b3d8996ddb2. Inputs arm64/images/pi5-init-checked-03, matching unstripped symbols saved there. Accepted logs pi5-init-checked-03-cold-a/b; report arm64/logs/pi5-userspace-acceptance.json. The earlier pi5-init-04/cold-b also run the simpler diagnostic init. Pi3 control mounts HFS but fails later with pmap_remove_pv unexpected PV head 0x2000000000000000; this is unresolved, not an accepted Pi3 userspace boot. No x64 VMware VM/disk/backing chain changed.

Next: fix the Pi3 mapping regression, expand ARM process/VM tests and shell, bring up native SMP, then platform storage and a compatible real ARM userspace. Full Pi5 peripherals, Apple ARM userspace/GUI and physical hardware remain separate future gates. X64 remaining work stays in X64-REMAINING.md. Overall goal incomplete.


## Big Sur ARM64 Apple userspace checkpoint - 2026-10-28

Unmodified Apple Big Sur 11.6 / 20G165 dyld, arm64e shared cache, echo and Bash now execute on the Darwin19.6 kernel in a separate PAuth-capable QEMU neoverse-v1 reference profile. Echo exits0 on two cold boots; a three-child run exits0 each time and verifies an IB-signed pointer survives fork in both parent and child. Apple Bash3.2.57 runs arithmetic42, external Apple echo and ls /bin, prints SHELL COMPLETE and exits0 on two cold boots. PID1 remains our static diagnostic launcher and keeps ticking after reaping the real Apple processes. This is genuine Apple command-line userspace execution, NOT an Apple launchd boot, desktop, interactive-shell acceptance, or Pi5 CPU/hardware support.

The Cortex-A76 core model lacks PAuth (ISAR1=0000000000100001). Initial unmodified echo correctly returned EBADARCH86. Added opt-in ravyn_arm64e=1 gated by real instruction/generic PAuth capability, process-independent IA/DA keys, task-owned IB/DB/GA keys with fork inheritance and exec renewal, per-EL0-return restoration, and architectural HCR.API/APK in reference handoff. IA/IB/DA/DB roundtrip/tamper and GA determinism checks pass in the real guest. QEMU max's FPAC tamper exception exposed a missing user-exception case; handler added, dedicated child negative acceptance remains open.

Mapped-cache faults identified three real ABI gaps: arm64e subtype must select a separate shared region; dynamically created slide contexts must preserve authentication metadata; v3 authenticated rebases must be signed for user-mode keys, with address/diversity modifiers. Implemented IA/DA shared-cache signing with privileged key/control save/restore and IRQ masking; unsupported process-dependent B-key cache rebases return a real error. Then allowed EL0 architectural counter reads (CNTVOFF0, real54MHz counter) while keeping timer programming privileged. Finally libobjc's47bit pointer-stripping mask exposed the old38bit/4KiB table geometry. BCM bring-up now uses native16KiB,47bit tables; A76 own diagnostic PID1 still passes. Current native16KiB image fails early on Pi3 A53; keep pre-native4KiB image arm-bigsur-child-08 (kernel c6bc82..., matching symbols) for that control and implement distinct build profiles later.

Also fixed ARM pmap removal of invalid PTEs on physical RAM starting0: explicitly require a valid descriptor before treating extracted PA0 as a managed mapping. This resolved child-exit kernel panics; the pre-native4K Pi3 control pi3-zero-pa-fix-01 reached PID1. No PV assertion was suppressed. Native16K Pi3 attempt is not accepted.

Input Apple BaseSystem streamed directly from Apple UniversalMac11.6 restore IPSW; ZIP member CRC passes, full IPSW hash/signature not verified. Seven extracted Apple binaries/cache in the accepted HFS root read back with exact original hashes. REA dyld overview evidence ev_7dbfac7cb6bbb98ee552acf860be22d6c4f0b3642657f9fe40d80bdd0ff7cb1e; shell/header/disassembly/runtime observations also come from ordinary LLVM/7z/QEMU tools. Download/provenance and source patch are saved. No Apple executable/cache byte patches, PAuth bypass, unlocked VMware, or x64 disk changes.

Accepted kernel ac1c4f5c0ab1250d7700d772986bb3ae57d347eba602b645d67c803204614754. Accepted profile arm64/images/arm-bigsur-shell-01 with matching symbols; logs arm-bigsur-shell-01 and arm-bigsur-shell-01-cold-b; report arm64/logs/bigsur-arm64-userspace-acceptance.json. Full instructions/limitations ARM-BIGSUR.md. Overall goal incomplete. Next: interactive shell, broader process/thread/key-lifecycle correctness, real Apple launchd, separate4K/16K targets, then Pi5 software arm64e support, SMP/peripherals and GUI. X64-REMAINING unchanged.


## ARM active gate update - 2026-10-29

Interactive original Apple Bash accepted, including post-exit diagnostic PID1 survival. Real Apple launchd passes the original audit startup gate after real CONFIG_AUDIT enablement; next gate is authenticated pthread/workqueue function-pointer syscall conversion in the plain ARM64 kernel. Preserve failure checks; test real launchd and regress the interactive shell. Full services/GUI, native Pi5 CPU compatibility, SMP and peripherals remain open. See latest NOTES.


## ARM next gate - 2026-10-29

Real Apple launchd early boot now passes on four cold reference boots; genuine Apple userspace FIPS POST passes. Signed pthread argument conversion has positive/negative child acceptance; interactive shell regression passes. Next: resolve launchctl bootstrap/print error141 Reentrancy avoided and automatic daemon/task-access setup, then demonstrate actual service supervision and an interactive launchd-managed shell. Preserve native Pi5/PAuth, SMP/peripheral and GUI gates separately. Overall goal incomplete.


## Current ARM64 Big Sur userspace checkpoint — 2026-10-29

Clean Darwin 19.6 ARM64 kernel build `50b8d340aa4f54ceedfb17ed51498ffa328d16a2be993d094631511ef44a133d` retains the Big Sur `mach_task_is_self` (MIG 3455) and `mach_vm_remap_new` (MIG 4821) compatibility handlers. Temporary PID 1 VFS read/open tracing was removed before this build; its saved diff is `arm64/docs/arm-launchd-io-traces.patch`. In a clean cold boot, genuine Big Sur launchd starts as PID 1, reaches Early boot complete, launches the RunAtLoad probe and taskgated, and provides a real interactive Apple Bash with working external Apple `echo`, `ls`, `ps`, and `sample` (exit 0).

A separate clean cold run proves service control on a job registered from `/Library/LaunchDaemons`: `launchctl kickstart` returns 0, the Apple `/bin/sleep` child appears with PPID 1, `launchctl kill SIGTERM` returns 0, and the next process listing shows it has exited. The earlier 141/Reentrancy avoided result came from `rc.server`'s null-bootstrap environment and does not describe this interactive-shell control path.

Remaining launchd gates are narrower: `launchctl print system` and `print system/<job>` return EPERM; after `bootout` returns 0, reloading the same plist with `launchctl bootstrap system <plist>` returns 5 (I/O error), and the removed service is no longer found. The kernel still logs bogus task MIG IDs 3456 and 3459 while Apple `sample` attempts dyld process notifications; Apple Big Sur `task.defs` assigns these to task dyld process-info notification register/deregister. `task_start_peeking` also still reports invalid argument. The `No task-access server configured` warning persists, although it does not block the demonstrated kickstart/kill cycle. Relevant Apple source: [task.defs at xnu-7195.141.2](https://github.com/apple-oss-distributions/xnu/blob/xnu-7195.141.2/osfmk/mach/task.defs) and [mach_vm.defs at xnu-7195.141.2](https://github.com/apple-oss-distributions/xnu/blob/xnu-7195.141.2/osfmk/mach/mach_vm.defs).

Profile/root: `arm64/images/arm-launchd-kickstart-clean-01` / `arm64/images/bigsur-launchd-kickstart-01.hfs` (root SHA256 `940cd124e9d31db54915783e95f1b912b037c50d876763058cee20a4dab25439`). Cold lifecycle evidence: `arm64/logs/arm-launchd-kickstart-clean-01-cold-b.json`; manual bootstrap failure: `arm64/logs/arm-launchd-kickstart-clean-01-cold-a.json`. This remains a neoverse-v1 ARM64e reference running in the partial Pi5-core QEMU model, with Darwin using one CPU; it is not native Pi 5/A76, SMP, full peripherals, GUI, or completion of the overall goal. X64 VMware artifacts remain unchanged.

Next: implement the missing Big Sur task dyld notification MIG handlers from Apple source, then isolate why explicit bootstrap returns EIO and print returns EPERM; preserve the passing service start/stop regression while moving launchd toward its standard daemon set and GUI.
### 2026-10-29 — Big Sur task-access port is filtered by launchd trust

A read-only GDB trace confirms the taskgated endpoint parses `TaskSpecialPort=9` and taskgated successfully checks in, but launchd's system-trust predicate is false. Launchd logs `Non-system service tried to claim task-special port: 9` and clears that field before its type-9 setter. In the same trace, `rootless_check_trusted_fd` returns -1 for the actual `/System/Library/LaunchDaemons/com.apple.taskgated.plist`; launchd creates that service with flag 0x80 and without its internal 0x100 trust marker. This is the current reason launchd has no task-access server. The exact cause of the failed rootless check remains open: the profile uses an HFS RAM root copied from Big Sur, and may lack authenticated-system-volume/rootless metadata or the corresponding kernel/VFS support.

Evidence: `arm64/logs/arm-launchd-taskaccess-gdb-07.txt`; profile `arm64/images/arm-launchd-taskaccess-gdb-01` uses the diagnostic sample-trace kernel. No kernel or Apple binary was changed. Do not force the trust bit or globally treat rootless checks as successful. Next determine the trusted-file contract and implement authenticated system-volume trust, then retest task-access registration and the distinct launchctl print EPERM/bootstrap EIO failures. Later gates remain MIG 3456/3459, standard daemon health, WindowServer, loginwindow, graphics/input and GUI apps. Overall goal remains incomplete.


### ARM64 task-access/print update — 2026-10-29

Taskgated access port9 is now verified by actual kernel store/KERN_SUCCESS tracing and two cold system dumps. Root `launchctl print system` and job print now return0 after narrowly implementing the exact audit-PID/version `process-info-pidinfo` query in the existing opt-in provider; kernel root credentials and MAC proc-info checks decide allowance. UID501 direct query and genuine launchctl print stay denied; unknown Sandbox requests remain unsupported. Kernel b470cfaab233e588539a81bab986697c3cea2983a7118c4c375d309d65c9def9, profile `arm64/images/arm-launchd-permissions-03`; two cold boots and ten guest positive/negative checks pass, with start/stop regression preserved. See `ARM-LAUNCHD-PERMISSIONS.md` and `arm64/logs/arm-launchd-permissions-acceptance-01.json`.

Next: manual bootstrap EIO, remaining dyld notification/service health work, and the separately observed raw-fork SIMD-state concern, before normal daemon/GUI acceptance. The restricted-file/provider and taskgated bootstrap opt-ins remain limited experiments, not complete Sandbox/volume trust. Native Pi5/A76, SMP/peripheral and GUI gates remain; overall goal incomplete.


## ARM64 service and Sandbox correction — 2026-10-30

The earlier claim that Big Sur task-dyld notification MIGs 3456/3459 were missing is superseded. The accepted `b470cfaab233e588539a81bab986697c3cea2983a7118c4c375d309d65c9def9` kernel already contains the handlers and trap -13. Official-source review plus a native guest probe pass 52/52 checks; a genuine Apple `sample` against a live child exits 0 without 3456/3459 dispatch errors or a `task_start_peeking` error. See `ARM-DYLD-NOTIFICATIONS.md` and `arm64/logs/arm-dyld-notify-acceptance-01.json`. This is a confirmed correction of stale plan text, not a new kernel build.

The independent manual `launchctl bootstrap` EIO was traced on that accepted kernel. launchd opens, stats and fully reads the plist; XPC transport/header are successful. Its Sandbox `job-creation` query receives ENOPOLICY, launchd treats the path as denied, and aggregates that refusal to EIO. Root print/system and taskgated port 9 remain passing. A narrow opt-in root-only compatibility answer and restricted-file mutation checks are under source review; they are not yet an accepted kernel/profile and do not constitute full Apple Sandbox policy.

The validation review caught and returned two defects before kernel build: a guest assertion contradicted XNU's existing `SF_RESTRICTED` inheritance from a restricted directory, and the new bootstrap regression runner used a tuple instead of individual status keys. Correct these, then run one clean ARM64 kernel build and a cold positive/negative regression covering root bootstrap/reload/kill, UID 501 refusal, file trust and mutation coverage. Preserve the accepted `b470` artifact and its base ramdisk. Do not claim the patch until compile and cold guest checks pass.

Full parity with latest macOS 27 Sandbox is not currently an evidence-backed scope: Apple says macOS 27 is Apple-silicon-only, while the public Apple XNU sources presently stop at the macOS 26 generation. Our ARM run is still Big Sur userland on Darwin 19.6 with a single Darwin CPU in a partial Pi5-core QEMU model. A full newer macOS port would need the newer kernel/ABI, filesystem, trust/signing and service work; an opt-in Big Sur query provider is only a narrow step. Overall goal remains incomplete. Sources: [Apple's Intel support cutoff](https://developer.apple.com/news/?id=k1mtkt1k), [Apple XNU tags](https://github.com/apple-oss-distributions/xnu/tags).


## ARM64 bounded Sandbox and launchd regression accepted — 2026-10-30

The candidate kernel `879970fb0728e675d2df4680d84d1fab26b9c9f2b6e050b0a3b7c027be286e5a` passes one cold Big Sur 11.6/20G165 guest run on the partial Pi5-core QEMU model with the new opt-in restricted-file hooks and root-only `job-creation` query. The genuine root `bootout -> bootstrap -> print -> kickstart -> PPID 1 / UID 0 process -> kill/removal` path now passes. The 76 mutation checks pass with zero failures; ten existing permission checks and three job-creation checks also pass. UID 501's direct query is denied and its real bootstrap attempt is refused without registering the service; Library services remain untrusted and missing-file bootstrap still fails. The 52-check dyld notification/source result, taskgated port 9 and launchctl print controls remain green.

Evidence: `arm64/logs/arm-sandbox-security-acceptance-01.json`, cold serial `arm64/logs/arm-sandbox-security-cold-02-serial.raw`, build manifest `arm64/build/arm-sandbox-security-kernel-01/build.json`, and source review `arm64/docs/arm-sandbox-security-01-review.md`. This is a single bounded reference run, not stress or full Sandbox acceptance. ACL, clone and UNIX-domain bind hooks were compiled/source-reviewed but not runtime exercised. Trust bits are manually seeded offline; there is no authenticated-system-volume/SIP model, process profile loader/evaluator or complete entitlement/extension enforcement. Candidate and accepted images are isolated; base kernel/HFS hashes are unchanged.

The first `cold-01` report is preserved as harness-incomplete, not a policy failure: its 1,842-byte command overflowed the 1,024-byte guest input buffer (818 BELs) before checks ran. The runner now sends eight prompt-gated groups (maximum 316 bytes); 55 transport/state checks and 18 parser cases pass. `arm64/logs/arm-sandbox-security-cold-01.json` and `arm64/logs/arm-launchd-bootstrap-transport-check-01.json` retain the evidence.

Next gates: repeat or stress the positive/negative file and service tests, runtime-test ACL/clone/bind, develop system-volume trust and a real policy compiler/evaluator, then bring up the broader daemon graph and desktop/input/graphics. The current proof is Big Sur userspace on Darwin 19.6, a Neoverse-v1 reference CPU with Darwin `cpus=1`; it is not native Pi 5/A76, SMP, or GUI acceptance. Full macOS 26/27 parity is not established: public XNU coverage reaches 26.5 and Apple says macOS 27 is Apple-silicon-only. See `SANDBOX-COVERAGE.md`; overall goal remains incomplete.


## Pi 5 full-system emulation roadmap — 2026-10-30

Detailed research: arm64/PI5-EMULATION-RESEARCH.md. Current ravyn-pi5-core remains a partial QEMU virt-derived development model: A76 CPU objects, 8 GiB, GICv2, UART10 and timer interrupt path; direct kernel load; Darwin cpus=1. It is not an emulated Pi 5 boot chain and lacks BCM2712 storage, PCIe/RP1, USB/network and VideoCore/display. Upstream QEMU’s documented Pi machine list currently ends at Pi 4.

Firmware evidence: Raspberry Pi publishes 2712 EEPROM binaries, but the Boot ROM is silicon code and the firmware source is closed/precompiled. A static, non-executed inspection of the current-tree 2026-10-29 2 MiB EEPROM image is recorded under downloads/pi5-emulation-research-20261030/. Its bootcode/bootsys payload formats and execution domain have not been identified. No firmware has run in QEMU.

Pi path in order:
1. Pin the exact 8 GB board stepping, EEPROM, DTB and kernel; use upstream DT/Linux as the provisional device contract.
2. Preserve ravyn-pi5-core and develop a separate ravyn-bcm2712 board model with honest CPU/FDT/MMIO/IRQ topology.
3. Implement a behavioral ROM/OTP/boot-media path and boot upstream Pi 5 Linux as a hardware control.
4. Add BCM2712 controllers, PCIe/MSI/DMA and then the RP1 endpoint/peripherals; assess actual EEPROM execution in an isolated profile once its payload execution assumptions are known.
5. Track VideoCore/display, Darwin SMP and Apple arm64e/PAuth separately.

These are research findings and planned gates, not newly accepted functionality. No guest tests, kernel builds, firmware execution or source/QEMU changes were made during this research.


## Immediate ARM installer gate - 2026-11-06

Current kernel f252b3fee4c112bf0b8340bc9163b74a2f1706988d106b0d98dd57714c9cc551:
Darwin19.6.0 / DEVELOPMENT_ARM64_BCM2837, original Big Sur11.6 ARM Recovery.
Cold70 passes32 authorization and23 framework assertions. Separate driver
checkpoint61 passes40 scanout/completion assertions and real pixel readbacks.

Native software composition now uses BGRA after a normal Apple compression
preference change. The original verified KeyRecoveryAssistant and Installer
Progress advance past their previous AppKit registration aborts. Exact scoped
Recovery-agent, progress-service and LaunchServices DB lookups work; the old
Springboard suspended-XPC crash is absent through cold69's observation.

Cold70 lsd aborts because its native root user directory is absent, not because
UID-to-UUID failed. Real root-owned0700 parent/0/T/C directories stop the crash
loop and activate mapdb/modifydb. Candidate arm-recovery-root-folders-71 preserves
that filesystem initialization; fresh boot71 passes all55 native checks; system lsd runs on its first attempt with both database endpoints active and no lsd abort observed. Visible installer remains unaccepted.

No visible installer controls/usable GUI accepted. Next verify persisted lsd
startup and inspect subsequent original UI behavior, then input/installer use.
Two named Sandbox startup debugger overrides remain diagnostic debt; no full
Sandbox, native Pi5/A76, SMP or Pi firmware acceptance. See
arm64/docs/project-architecture.md and recovery-software-scanout.md.
Windows purge remains explicitly deferred to the user.

## ARM Recovery checkpoint72 (2026-11-06)

Fresh boot now renders original Apple Recovery loading UI (spinner and actual Shut Down/Restart controls) through the RAM software compositor. Original lsd generates its database after explicit root0700 storage-directory provisioning; 55 native regression assertions pass, and previous per-process LaunchServices/URL-cache lock inversion is absent. Original KeyRecoveryAssistant now starts and initializes fonts. This is partial visible Recovery UI, not the complete installer or interaction acceptance. DataVault storage-class enforcement remains unsupported; its directory is explicitly provisioned as ordinary private storage in this diagnostic profile. Keep driving to the original installer choices and real input. Evidence arm64/build/recovery-ls-storage-72/cold-acceptance.json.

## ARM Recovery checkpoints 75 and 76 (2026-11-07)

Cold75 proves native IOKit disk enumeration and a real HFS write/unmount/remount/read round trip on a 32 MiB volatile test device. The original Disk Arbitration daemon is active. Cold76 passes 63 native authorization and framework checks and activates the original GUI font service. Recovery still displays the loading interface. Trace the remaining native launch and UI path through the original installer choices, then verify input. Persistent install storage and the two existing diagnostic startup overrides remain open.

## ARM Recovery display checkpoint77/78 (2026-11-07)

WindowServer was polling an already copied framebuffer ticket in an unsupported mode. Per-client real-copy completion tracking lets it progress through further draws. The isolated minimum-font run shows the original Recovery window with Back and Next, with glyph fallback. A normal-font build includes both observed poll modes. The next independently observed wait is KeyRecoveryAssistant's initial StorageKit disk scan. Verify its live request, run the original StorageKit job if the scoped policy allows it, and capture the genuine installer choices before verifying input. Current Recovery profiles still use two diagnostic startup overrides.

## ARM Recovery StorageKit checkpoint79 (2026-11-07)

Scoped authorization lets original KeyRecoveryAssistant reach StorageKit; 65 native authorization and framework checks pass. The original daemon accepts a connection and Foundation invalidates it during native message decoding. The Recovery assistant continues to wait for its disk scan. Capture the original decoder exception before changing any further ABI or policy, then verify real population, readable installer choices, and input.

## ARM Recovery authorization checkpoint81 (2026-11-07)

Original StorageKit reaches DiskManagement, then AuthorizationCreate starts the original bundled authd. All69 native authorization and framework checks pass. Authd stops when the genuine named Sandbox profile cannot be applied. Next validate the matched Big Sur Sandbox donor's AppleMatch, AMFI, CSR and ARM64e/MAC ABI dependencies in isolation. Require a real applied profile with negative enforcement controls before retesting the disk scan. Installer choices, readable labels in the later window, input, and physical Pi bring-up remain open. See arm64/build/recovery-authd-81/native-sandbox-abi-audit.json.

## ARM Recovery native Sandbox checkpoint82 (2026-11-08)

The original Big Sur ARM64e AppleMatch passes 42 checks in the isolated Pi 5-core QEMU harness, including a real v3 regex compiled by Big Sur Recovery, authenticated callbacks, and malformed-input and allocation-failure controls. A second probe executes the original signed v75 mount-label hook with the exact Apple and ravynOS label functions. It also confirms the incompatible raw and signed label storage with a negative authentication test. A private Darwin 19.6 Recovery kernel now also runs the original AppleMatch APIs at boot and passes nine checks. Cold boots with the diagnostic enabled and disabled both reach original launchd and a responsive Recovery shell.

The original v75 table has 142 populated operations. Three occupy legacy mbuf or IP callback slots. The existing v80 adapter accepts the exact populated layout in a host check, translating 131 operations and retaining 11 for its typed versioned dispatch. The live guest has the original com.apple.authd.sb file. Next integrate the pinned Sandbox policy through the versioned dispatcher with kernel-owned pointer authentication and audit the AMFI, CSR and IOKit object bindings. Require successful named-profile application and negative enforcement controls before rerunning the installer disk scan. Evidence in arm64/build/recovery-native-sandbox-82 and arm64/logs/arm-native-applematch-82.json.

## ARM Recovery Sandbox checkpoints 83 through 85 (2026-11-08)

The ARM reference kernel now installs distinct boot-local PAC keys before MAC policy initialization, restores them on EL0 exception entry, and retains the existing per-task return path. Two fresh boot modes each pass 128 syscall round trips across two native ARM64e processes. Big Sur compiles the original authd policy into 2,095 bytes with one regex. Application returns ENOPOLICY. The exact profile is retained for the native policy acceptance test.

CSR is available on BCM ARM64. Both unmarked and explicitly marked Recovery boots pass 17 native CSR checks. An explicitly marked Recovery boot grants device configuration and enforces the other tested restrictions. The original Sandbox now builds into a relocatable ARM64 Mach-O object with 846 decoded pointer fixups. The real kernel link with AppleMatch resolves the imports except the v75 registration entry and three AMFI bindings. Next validate the authenticated policy registration path, the native AMFI and C++ object ABI, and real profile application and denial controls before retesting the disk scan.

The staged donor closure now links with zero unresolved symbols and cold-boots
to the original Recovery launchd and a responsive UART shell with native
policy initialization inactive. The AMFI bridge validates 28 callbacks that
the original initializer emits. The EL1 probe signs and authenticates 1,252
matched donor fixups and checks all 1,040 exact Recovery trust entries and
1,040 neighboring misses. The v80 dispatcher has 27 matching operations.
The remaining callback stays in the donor table because this kernel lacks
supplemental signature storage. Verify private in-kernel preparation next,
then measure native policy initialization and apply the original authd profile
with denial controls.

## ARM Recovery fonts checkpoint86 (2026-11-08)

The original minimum-font code asks for /System/Library/Fonts/SFNS.ttf.
Recovery stores the original font in Base. A private root presents a relative
alias to that exact file. Cold86-b renders readable Shut Down and Restart
labels in the original loading screen. The run reaches native authd again and
continues to fail its policy setup. The later assistant labels and installer
choices remain open. The longer same-media run isolates font work from donor
activation.

The paired alias candidate also exposes the exact native LastResort.otf file
through the requested LastResort.ttf path. A controlled native CoreText test
now verifies correct regular and emphasized system glyphs. The original root
returns the same fallback glyph for every character in both cases. The
paired-alias GUI still shows the loading screen after the longer run. Continue
through native authd Sandbox application before judging the installer screen.

Cold85-b and cold85-c sign both donor policies in the real kernel and verify
the static trust lookup against the marked Recovery environment and normal
boot respectively. In the private activation profile AMFI completes its
native initialization and its policy registers. It enters launchd signature
validation. Continue adapting only audited host object calls on that path.
Verify live native profile enforcement before replacing the staged diagnostic
boot as the reference.

## ARM Recovery native policy activation checkpoint85 (2026-11-08)

Cold85-v reaches original Big Sur launchd and a responsive Recovery
UART shell with native AMFI active. Cold85-z registers original AMFI
and Seatbelt together and completes BSD policy initialization. The
native Seatbelt profile advances to IOMedia discovery. Require a
responsive shell with both native policies, actual authd profile
application and enforcement, then the font-corrected installer and
input. The native policy profile is separate from the font GUI run.

## ARM Recovery native root discovery checkpoint85 (2026-11-08)

Both native policies stay active through original launchd Recovery
boot-mode commit and the Data and Volumes mounts on the paired font
root. The native root device check uses the actual HFS boot-memory
device. Continue from the next native policy syscall. Require an
actual authd profile application, denial controls and an interactive
installer before accepting the ARM GUI milestone.

## ARM Recovery native policy enforcement checkpoint85 (2026-11-08)

The font-paired profile reaches a responsive shell with native AMFI and
Seatbelt. Apple's signed sandbox-exec applies the original authd profile
and denies an exec that succeeds outside it. A separate file-read denial
passes against an unconfined control. Aqua establishes a session and
WindowServer runs, but the scanout is black. Continue with WindowServer
display initialization, the original authd service and the disk picker.
Installer input and physical Pi support remain unverified.

## ARM Recovery native graphics checkpoint85 (2026-11-09)

With both original policies active, the source framebuffer and IOSurface
clients now match the existing native class rules. Original WindowServer
submits real IOSurfaces and renders a wait cursor. Original authd reaches
its XPC service loop after applying its own profile. The original Recovery
agent launches Boot Picker. A readable installer window and disk-picker
interaction remain open. Keep cold85-at as the native policy reference.

## ARM Recovery IconServices and Quarantine checkpoint85 (2026-11-10)

The original Boot Picker blocks on IconServices. The original agent asks
for the missing Quarantine policy before applying Seatbelt. The Quarantine
candidate now registers the original policy and adapts its sysctls,
credential-label reads and host libkern object calls. Verify the original
agent's Quarantine and Seatbelt results, a readable QMP screenshot, and
genuine picker input. Keep Disk Arbitration session completion as a
separate acceptance check.

## ARM Recovery native font service checkpoint85 (2026-11-10)

Quarantine gets the original IconServices executable past the fatal
startup lookup and through its Seatbelt initialization in a direct
diagnostic. The long normal boot reaches Boot Picker with the agent
alive. Boot Picker's native font service handshake takes several
minutes, and Recovery Springboard separately waits on mobileactivationd.
Test fontd's original installer-mode marker in a private Data image,
identify the activation daemon's failing dependency, and capture a
readable window before accepting GUI interaction.

## ARM Recovery Startup Disk picker checkpoint85 (2026-11-10)

The normal original Recovery agent launched a readable original Startup
Disk picker. The display was asleep when AppKit registered the window.
Original caffeinate woke it and WindowServer presented the actual
Options, Shut Down and Restart screen through QMP. Keep the display
awake during future long font boots. Apple diskutil lists and inspects
the volatile test disk. Next verify pointer delivery to the original
Options control and reach Recovery Utilities, then use a separate,
persistent install target. Continue resolving the original Recovery
Springboard BootPolicy dependency.

## ARM native Recovery applications checkpoint88 (2026-11-11)

The shipped Disk Utility opens in the original Aqua session with a readable
menu and window through the existing CPU compositor. It still shows
Loading disks. Keep the Disk Arbitration and StorageKit requests under
observation. The original Utilities.plist specifies the shipped
InstallAssistant executable and -RunInOSIEnv argument. Exercise that
exact invocation independently in the same Recovery userland, then verify
the original welcome and disk selection screens. Recovery Springboard
still needs a working native activation service.

The optional QEMU PL050 mouse reaches the existing IOHIPointing event
path. On the first boot the HID system has zero desktop bounds despite
its live queue. The sibling candidate registers the actual RAM scanout
geometry for the authorized WindowServer client. Verify the display
registration, visible movement, and a native menu or button response
before accepting input.

The mixed ARM64/ARM64e task ABI fix boots the native installer to AppKit.
The installer menu renders with readable text. Its welcome panel and
disk selection still require a visible scanout check. The optional
physical mouse moves the visible cursor after cursor enable is repeated
with live screen bounds. Verify a native menu or button response next.

WindowServer has rendered the complete native installer welcome panel
into its window backing surface. Verify composition into the VM's live
scanout, then click Continue through the emulated mouse and verify the
next screen. A delayed launch after Startup Options is under test.

The display blackout traces to the native IOMFB idle-buffer replay
request. The source driver now preserves the supplied IOSurface for
that exact request. Runtime acceptance still requires a live QEMU
capture of the installer or Recovery screen, followed by real input.

## ARM APFS provider checkpoint — 2026-11-12

The isolated Big Sur 20G165 APFS provider links, registers, accepts the
target APFS partition in its original probe, and reaches AppleAPFSMedia
initialization during its original start path. Corrected dictionary
capacity dispatch allows the APFS media object to enter IOKit matching.
The next fault is the property argument in IOService::probeCandidates
and IORegistryEntry::setProperty. Trace the caller and verify a read-only
System-volume mount and exact SystemVersion.plist read before advancing
to installed APFS root boot.
