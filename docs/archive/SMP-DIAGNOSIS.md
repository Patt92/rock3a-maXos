# SMP diagnosis and runtime evidence

**Current experimental result (2026-10-20):** real per-CPU userspace execution passes on 2, 4 and 8 vCPUs. All three counts have functional Catalina desktop/CotEditor evidence. Eight vCPUs reached the functional desktop after a native reboot, but its first boot had a WindowServer/framebuffer failure; reliable eight-vCPU startup is not accepted. The preserved known-good baseline remains the separate one-vCPU profile.

## Eight-CPU desktop reliability follow-up (2026-10-20)

Three separate problems now have evidence:

- The loader defaults kern.max_task_pmem to 1024 MiB. A captured WindowServer exceeded that limit and was killed despite free RAM. The isolated test now uses the bounded max_task_pmem=2048 boot argument with 8 GiB guest RAM; sysctl confirms the limit applies.
- Killing WindowServer with the old graphics family reproduces exclusive framebuffer ownership failures even with the larger limit. The isolated graphics repair restores the close-event allocation, scheduling/wait and clear/wakeup behavior in the official IOGraphics-576.1 reference. The corrected family logs `RAVYN-IOFB-CLOSE display-A owner_cleared=1` and a replacement WindowServer starts. Canonical graphics sources and the baseline image are unchanged. Repeated interactive recovery/boot checks remain required.
- A later frozen desktop was a kernel panic during system sleep, not proof of a framebuffer deadlock. The saved matching-kernel memory dump contains `Spurious wakeup of cpu 1` at IOCPU.cpp:606, uptime 753.189823213 seconds. ACPICPU::haltCPU is a no-op; IOCPUSleepKernel observes a secondary CPU still Running. Full panic text is logs/smp-closefix-panic.txt. The .vmss/.vmem snapshot is preserved under build/smp-closefix-panic-suspend; the CPU0 ELF core is in the Windows logs/smp-closefix-hang-core directory. Sleep/resume is unsupported and the panic has not been bypassed.

After preserving that failure state, cold-booted the same isolated profile and applied genuine `pmset -a sleep 0 displaysleep 0 disksleep 0`. Fresh guest output confirms all three settings are zero, hw.ncpu=8, hw.activecpu=8 and kern.max_task_pmem=2048 (logs/smp-closefix-sleep-disabled-boot.log). These settings disable automatic sleep; they do not implement manual sleep/resume. GUI login and repeated startup/recovery remain unaccepted at this checkpoint.

For this VMware VNC path, the Mac Command modifier is `super`, not `meta`. A secure-field clear test proves super-a/backspace clears the field; earlier retries with meta-a retained text. tools/smp-login-window.py now uses the verified modifier and paced input with stored lab credentials without printing them. The latest corrected login capture shows the authentication spinner; it is not yet a desktop pass.

Subsequently the corrected login reached the desktop, and a real CotEditor edit saved with super-s was read back from the native filesystem. One native reboot cleanly unmounted HFS and re-entered EFI/XNU. Before logging in again, the saved file MD5 remained 9410e0ac36305e0847fa5f6007336835; the automatic-sleep settings and bounded cap persisted. Native per-core execution passes on all eight CPUs both before and after reboot, with all ABI counts equal, positive user ticks on every CPU, zero invalid samples and exit 0. logs/smp-closefix-runtime.json checks eleven bounded conditions and passes; it identifies the exact first disk SHA-256 314e6e82c94413fd7c618311d348f37a5f17bc0e56045a186b199fab0f07cedf. This accepts that cold-desktop/save plus reboot/CPU/persistence cycle only. Repeated cold boots, corrected-family interactive WindowServer recovery and post-reboot GUI tests remain required; the baseline is not promoted.

The following controlled recovery now passes too: after reboot/login, killed the observed WindowServer PID 165, observed owner_cleared=1 and replacement PID 473, returned through normal login, typed/saved a fresh recovery marker in CotEditor, and read it from the native filesystem (grep exit 0). Native halt cleanly unmounted HFS and reached CPU halted; only then powered off this diagnostic VM. logs/smp-closefix-runtime.json now checks fifteen bounded conditions and passes, including that interactive restart/recovery cycle. Additional cold-boot/matrix regression and longer stress remain required before promotion. Manual sleep/resume remains unsupported; the VM's automatic sleep settings remain disabled.

## Verified registration/commpage ordering defect

The old two-phase registration still called `ACPICPU::startCommon()` while preparing each service. Its interrupt-controller initialization calls `ml_init_max_cpus()`, releasing the thread waiting in `ml_get_max_cpus()` before machine registration fills `logical_cpu_max` and `physical_cpu_max`. The failing diagnostic logs `max=2 logical_max=1 physical_max=1`; the corrected ordering logs `max=2 logical_max=2 physical_max=2` before AP startup. `active=1` during commpage construction is expected; the runtime probe later reads all configured CPUs active.

The preserved libdispatch disassembly (`logs/smp-libdispatch-allocator-rea.json`) uses SIDT's logical CPU index and a 2-MiB stride into a per-CPU allocator. The captured failing instruction reads eight bytes beyond a single 2-MiB region on CPU 1. This connects the early one-CPU commpage value to the allocator fault. The fix registers every machine CPU before publishing controller/discovery completion, then installs interrupt callbacks and starts APs. It preserves ACPI UID, LAPIC ID and XNU logical number separately and retains the already-verified AP long-mode transition.

## Runtime CPU matrix

`tools/smp-acceptance.c` compares sysctl and commpage counts, runs twice as many pthread workers as configured CPUs for eight seconds, samples SIDT logical IDs, and compares native `host_processor_info(PROCESSOR_CPU_LOAD_INFO)` user/system ticks before and after. XNU `mp_desc.c` encodes the logical CPU in the low 12 bits of the IDT limit. PASS requires samples and increasing user ticks on every configured CPU, all ABI counts equal, and zero invalid CPU samples. The test records real scheduler execution rather than registry objects alone; it is a short acceptance test, not a long stress test.

| vCPUs | User tick deltas by logical CPU | Result | Serial evidence |
|---|---|---|---|
| 2 | 644, 638 | PASS | `smp-audit-2cpu-repeat.log` |
| 4 | 683, 682, 682, 672 | PASS | `smp-audit-4cpu.log` |
| 8 | 635, 624, 744, 688, 773, 673, 712, 639 | PASS | `smp-audit-8cpu.log` |
| 8 | 671, 614, 614, 721, 721, 703, 699, 671 | PASS | `smp-audit-8cpu-after-reboot.log` |

- Two CPUs: the older `smp-2cpu-acceptance.log` independently passes (user ticks 782/783). The saved desktop, CotEditor and native sudo-shutdown artifacts are `logs/smp-commpage-order-2cpu-*`; the transcript ends with HFS unmount, `done`, `CPU halted`. A fresh cold boot passed again, then `smp-audit-2cpu-repeat-shutdown.log` independently records a clean native halt.
- Four CPUs: `smp-audit-4cpu-login.png`, `smp-audit-4cpu-desktop.png` and `smp-audit-4cpu-coteditor-save.png` show the normal login, desktop, and editor. Native file read in `smp-audit-4cpu-save-shutdown.log` confirms the typed `smp 4 cpu verified` text was saved; its SHA-256 is `063e64fd5630ab8b8bb5bc643990cc991c10ef59db8f0bd130003b9eb913cb0a`. That log ends with HFS unmount, `done`, `CPU halted`.
- Eight CPUs: all CPU counts and per-CPU execution pass on cold boot and again after native reboot. The first boot rendered a login window transiently but WindowServer then aborted. Its actual Catalina report (`smp-audit-8cpu-windowserver-crash.log`) identifies `CGXMappedDisplayStart` asserting after `IOFramebufferOpen` returned `0xe00002c7`; later serial output shows exclusive-access failures `0xe00002c5`. This is a graphics/service failure, not the old PID 1 allocator panic. No causal claim about CPU count versus startup timing is established. The native reboot log contains HFS unmount, `done`, `MACH Reboot`, the next EFI/XNU boot and root mount; `smp-audit-8cpu-after-reboot.log` proves the next userspace boot and PASS on all eight CPUs. After that reboot, normal login reached Finder/Dock and CotEditor (`smp-audit-8cpu-desktop-wait.png`). `smp-audit-8cpu-final-save-shutdown.log` reads back the GUI-typed `smp 8 cpu verified` text, SHA-256 `f6ac903dfd4454ed2014fad85879a0a25713099419bf4651d6841dfd203f33ff`, and ends with native HFS unmount, `done`, `CPU halted`. The scratch text also contains control bytes from the test helper's wrong modifier mapping: vncdotool uses `super`, not `meta`, for the guest Command key. The readable typed edit persisted; clean shortcut handling is not claimed by this attempt.

The VM used stock VMware, 4096 MiB, one virtual socket with 2/4/8 cores, the same boot EFI image and the same private Catalina COW disk chain. Only the isolated test2 VM was operated; the baseline VM, snapshot parents and unrelated AuraDE VMs were preserved. The VMX backups ending `.pre-4cpu-audit`, `.pre-8cpu-audit` and `.post-8cpu-audit` preserve the tested topology transitions. After the eight-CPU native halt, test2 was stopped and its powered-off VMX restored to four CPUs. `smp-audit-final-vmrun.txt` shows only the pre-existing AuraDE user-test VM running. Earlier incomplete two-CPU reboot output is not counted as a successful reboot. Other socket layouts, sparse/high LAPIC IDs, CPU hotplug and more than eight vCPUs remain untested.

## Reproducible patch and artifacts

- `patches/smp-machine-registration.patch` is a five-file SMP-only diff against upstream `60aa4ff4b16a54ef8cc1a9ea656b8a827b3419b7` plus the existing `patches/ravynos-drivers-build.patch` (SHA-256 `83adf3785029a1d8e05f726f65c5872aaa89a0fe7b9754f17ee3cb2b02d68180`). It excludes unrelated driver, RTC and user-trap diagnostic edits. Patch SHA-256: `108217e5ade8b1cffdf0e5c94c85b0da9219a517fa3a9d3d0d6d61a296d4cd0d`.
- `tools/export-smp-patch.py` reconstructs that pinned base in a new scratch directory, runs `git apply --check`, applies the patch and verifies all five resulting source files byte-for-byte against the tested checkout. Replay passed; base/target hashes are in `logs/smp-patch-provenance.json`. Source `git diff --check` passed.
- EFI image: `images/services-smp-commpage-order.vmdk`, SHA-256 `bf4ff78c59c3b6e12bdd43bb5f8384dada13afcbc13d06cdc37a5cefbf9464db`. The test2 Windows copy matches. Cache: `images/kernelcache-smp-commpage-order-fat`, SHA-256 `54ddd84d0661cfb076ee05e751a27396695f5889444b147d391b49c6e2a09343`. Kernel: `build/kernel-smp-commpage-diagnostic-unstripped`, SHA-256 `e2e31946508db43aa1212ec4f306c740c27d8981fa1bd9a51e79e8aa506c2c7b`.
- The existing kext build, kernel build, verified prelink and GPT/FAT/VMDK checks are preserved in `logs/kext-smp-commpage-order-build.log`, `kernel-smp-commpage-diagnostic.log`, `kernelcache-smp-commpage-order{,-build,-command}.txt`/`.log`, and `services-smp-commpage-order-build.log`. The cache build tool uses historical success status 1; the subsequent verifier confirmed the cache bytes/hash. The original image build manifest says `UNTESTED` because it was written before boot; current runtime evidence is recorded separately in `logs/smp-runtime-audit-20261020.json`.
- Probe binary: `build/smp-acceptance`, SHA-256 `43ed794c20550c88cb1bb6601a5c0e044309dc624ba8236898f08446f72b5386`; source SHA-256 `e10377dd85fc4b1e62bb6a9e8c6280fa61139380b653587c8075d10ce9ad4654`. Build command and upload payload are preserved in `logs/smp-acceptance-build.json` and `smp-acceptance-upload.json`.

Next gate: isolate eight-CPU framebuffer ownership/startup failure, repeat native reboot and GUI regression at each accepted CPU count, and run longer CPU/storage workloads. Do not promote this diagnostic image over the known-good baseline or claim all-core desktop reliability from the short scheduler test.

## Historical diagnosis (superseded by the verified matrix above)

The following sections preserve the earlier failures and investigation chronology. Their status and proposed next gates describe the old images, not the current corrected diagnostic image.

## Latest controlled CPU-count comparison (2026-10-19)

The initial named-pipe COM1 reader returned no bytes. To obtain authoritative guest output, the isolated test clone's COM1 sink was changed to a file, with the pre-change VMX preserved. The original two-vCPU fault transcript is logs/smp-faultdiag-boot-file-serial.log.

### Two-vCPU fault and symbolization

- The diagnostic kernel logs Started cpu 1 (lapic id 00000001) and mounts RavynCatalina on b(1,4). PID 1 then takes trap 0xe, error 0x4 (user-mode read page fault), with CR2=0x100800010 and RIP=0x7fff6f9ab82c. PID 1 exits with SIGSEGV and the kernel panics on CPU 1.
- At the exception, GS_BASE=0xffffff8000e072c0 equals current_cpu_datap() (cdp). This indicates the kernel GS/per-CPU pointer is coherent at that instant. IA32_KERNEL_GS_BASE was not captured, so user TLS after swapgs remains unverified.
- Native Catalina 10.15.7 (19H15) atos resolved the three launchd frames to stripped image offsets +0x2f801, +0x2f8e5, and +0xab0d. Candidate shared-cache slide 0x57d0000 maps preceding frames to _dispatch_io_debug + 10, firehose_client_reconnect.cold.5 + 27, and _dispatch_queue_wakeup + 90. Other page-aligned slides also produce plausible libdispatch symbols. Treat this as a best-fit candidate, not exact symbolization; the slide and faulting instruction remain unknown.
- Guest /usr/bin/otool could not disassemble the image because Xcode command-line tools are absent. Do not infer that the bad address is caused by SMP, TLS, dyld, or a particular libdispatch operation until the slide, instruction and mapping are verified.

### Controlled A-B-A CPU-count replay

The same isolated clone retained the same diagnostic EFI image and Catalina full-root COW disk attachments. Between trials, the VMX changes were CPU count and COM1 output filename; normal boot and shutdown writes accrued in the private COW child.

1. **Two vCPUs (initial run):** CPU 1 starts, the Catalina HFS root mounts, and PID 1 faults at CR2=0x100800010 / RIP=0x7fff6f9ab82c before the CPU 1 panic.
2. **One vCPU:** XNU registers and starts one CPU; the same diagnostic kernel reaches the Catalina login window. The serial transcript contains Early boot complete, no RAVYN-SMP-USER-EXC and no kernel panic through login. A VNC capture shows the login window. Selecting Shut Down completed HFS unmount and logged CPU halted.
3. **Two vCPUs again:** CPU 1 starts and the Catalina root mounts, then PID 1 reproduces the same user read page fault on CPU 1 at CR2=0x104200010 / RIP=0x7fff7037482c. The kernel panics on CPU 1. Fault RIP minus stack frame 2 is 0x129 and minus frame 3 is 0x26737f in both crashes, consistent with the same call chain under a changed ASLR slide.

This is strong evidence that the failure is triggered by the two-vCPU configuration on this clone. It does not yet isolate the cause to XNU CPU topology, scheduling, VM fault handling, TLS, or a concurrent userspace operation. The root cause is open.

The one-CPU reference VM was briefly started only for native atos/sw_vers symbolization, then shut down. After the second two-vCPU panic, the diagnostic clone was stopped. vmrun list showed only the two pre-existing AuraDE VMs; neither was changed.

Relevant evidence: logs/smp-faultdiag-cpu-ab-replay.json, logs/smp-faultdiag-boot-file-serial.log, logs/smp-faultdiag-onecpu-replay.serial.log, logs/smp-faultdiag-onecpu-replay-screen2.png, logs/smp-faultdiag-onecpu-replay-screen2.actions.json, logs/smp-faultdiag-twocpu-replay.serial.log, logs/smp-faultdiag-atos-candidates.log, logs/smp-faultdiag-symbolizer-session2.log, logs/smp-faultdiag-symbolize-final.log, logs/smp-symbolizer-baseline-halt.log, and logs/smp-faultdiag-file-serial-vmware.log.

## Live guest evidence
## Live guest evidence

Collected read-only from the active services-catalina-rtc.vmdk guest over COM1 on 2026-10-19. The first collector attempt used the wrong prompt and sent no commands; it was stopped and retained separately. The retry used the observed sh-3.2# prompt and returned status 0. Logs: logs/smp-live-probes-retry.log; commands: logs/smp-live-probes.json.

- Native /usr/sbin/sysctl hw.ncpu returned hw.ncpu: 1.
- Native ioreg -r -c ACPICPU -l showed two services created from MADT entries: (cpu-number, processor-id, apic-id) values (0,0,0) and (1,1,1).
- Both service entries report IOCPUNumber=0 and IOCPUState=Running. They are ACPI registry objects; that alone does not mean the AP has been brought online in XNU's scheduler.
- The VMX has numvcpus set to 2 (confirmed in the current project VMX).

## Source findings

1. Kernel/Extensions/IOACPIFamily/util.cpp parses both MADT processor entries and creates CPU nubs. The two live registry entries confirm that enumeration path is working for this VM.
2. ACPICPU::startCommon() creates an ACPICPUInterruptController and calls initCPUInterruptController(1) for each nub.
3. XNU's IOCPUInterruptController::initCPUInterruptController(sources, cpus) stores both values but calls ml_init_max_cpus(numSources). With sources=1, this provides a direct source-level path that caps machine_info.max_cpus at one. The one-argument overload passes sources as both parameters, so the intended processor count must be supplied correctly.
4. The ACPI driver reads each nub's cpu-number, but IOCPU::start() resets every object's IOCPUNumber to zero and ACPICPU::start() does not restore the parsed index.
5. The current ACPICPU::startCPU() is an explicit KERN_FAILURE stub. More importantly, the external driver does not call XNU's ml_processor_register() to register each MADT LAPIC ID and then start secondary processors. XNU's x86 path expects the full registration/topology/AP-start sequence; simply changing hw.ncpu, the max count, or registry properties would be false SMP and unsafe.

The active source paths are src/ravynos/Kernel/Extensions/IOACPIFamily/{util.cpp,ACPIPlatformExpert.cpp,ACPICPU.cpp} and src/ravynos/Kernel/xnu/{iokit/Kernel/IOCPU.cpp,osfmk/i386/{machine_routines.c,cpu_topology.c,mp.c}}. The current runtime kernel identity and loaded driver set are in logs/guest-kernel-info.txt.

## Next implementation gate

Implement CPU enumeration as a two-phase operation: identify the actual BSP by LAPIC ID, register every enabled MADT processor with the x86 machine layer before any AP starts, then start secondaries and verify each reaches cpu_running/scheduler state. Pass the actual enabled CPU count (not interrupt-source count) to the kernel max-CPU initializer. Preserve ACPI UID, APIC ID and logical CPU number separately; handle disabled/duplicate MADT records. Build a new cache/EFI disk under a unique name, cleanly halt the current VM before switching its first disk, and restore the current RTC profile immediately if the AP startup test fails.

Required runtime acceptance: sysctl hw.ncpu and System Information both report two, CPU 1 shows a nonzero APIC ID and scheduler activity, repeated native reboot remains clean, and the existing GUI/input/storage/UTC tests still pass. Until then, treat the desktop as single-CPU.

### SMP registration experiments and AP entry-mode fix (2026-10-19)

- Previous goal turn: PROGRESS. Implemented two-phase XNU CPU registration, logical CPU ordering, enabled/duplicate MADT filtering and correct CPU-source count. Split ACPI extension builds and both experimental cache links passed. Runtime SMP remains unverified.
- Cleanly halted baseline: Windows logs/smp-baseline-halt.log contains HFS unmount, done and CPU halted. Closed only the halted project VM, created powered-off snapshot pre-smp-experiment and two independent linked clones. Both experimental clones are now stopped; baseline is stopped; unrelated AuraDE VMs stayed running. Preserve snapshot parents and clone chains.
- Experiment 1 image SHA256 72e6fc38811699258ba21d6b764a31d1016f97369d12835213ccaaa0b1ec49a2; experiment 2 SHA256 4c9db059da223f942da54dbfc2ea28f66737988fb4d58bf973cd365f6eecd0fb. Both reboot-looped. Experiment 2 explicitly logs both CPUs registered and logical CPU 1/APIC ID 1 startup, followed by VMware vcpu-1 Triple fault. Raw Windows logs/smp-experimental{,2}-boot.log and clone vmware.log retain evidence. No hw.ncpu=2 or scheduler success claim.
- Source inspection found slave_pstart enters in 32-bit protected mode but jumps into ravynOS common startup that assumes EFI long mode and skips SWITCH_TO_64BIT_MODE. Restored the macro in the AP-specific path, preserving BSP EFI behavior. Build and runtime verification pending. This source mismatch explains a plausible AP triple-fault mechanism; runtime proof still required.

### AP long-mode transition verified; early launchd crash remains (2026-10-19)

- Restored SWITCH_TO_64BIT_MODE in slave_pstart before entering the shared 64-bit startup path. Kernel build exit0, prelink pass, EFI GPT/FAT/VMDK validation passed. Preserved unique kernel build/kernel-smp-longmode-unstripped. Cache SHA256 2efea2cc14c4e024c1f5c35357c4a26504ff3a5f5c7c9eb97f199a13a77c6ff0; EFI services-smp-longmode.vmdk SHA256 b91c81f7e825c14f93e3b11fdd966a334a4c4e99d6c1cbf7650c51ff3141d698.
- Runtime now logs Started cpu 1 (lapic id 00000001), proceeds to Catalina root HFS mount, and schedules userspace. Previous vCPU1 triple-fault loop is eliminated in this captured boot. This is real AP startup progress, not completed SMP acceptance.
- New blocker: initproc/launchd PID1 exits signal11, followed by panic on CPU1. RIP 0x7fff70766642, thread1, cache stack retained in logs/smp-longmode-boot.log. Need symbolize shared-cache frames, inspect fault path and compare one-CPU boot of the identical kernel/profile before claiming the cause or compatibility.
- Panicked test clone was stopped explicitly. Baseline remains powered off at clean pre-smp-experiment snapshot; both unrelated AuraDE VMs remain running. No experimental image replaced the baseline RTC image. Goal ACTIVE; two-CPU GUI, native reboot and regression acceptance remain pending.


### PID 1 fault instrumentation and inconclusive recapture (2026-10-19)

- Added a focused diagnostic in src/ravynos/Kernel/xnu/osfmk/i386/trap.c:user_trap(): for a nonzero 64-bit user exception in PID 1, print logical/physical CPU, trap/error, CR2/RIP, Mach exception code/subcode, GS base, current_cpu_datap() and general registers before the initproc panic. This does not change exception handling. Reviewable patch: patches/smp-launchd-faultdiag.patch (SHA256 58425307a6fa5a238ff0d5fde6bfb5fedfab1ebf033ba7b2bad3153c1f54fb59). git diff --check passed.
- Built build/kernel-smp-faultdiag-unstripped (SHA256 73de77b58146c18e3e1c21aafb23aa6bab969ec576584ca1331364ac6abed7b5), then prelinked the Catalina profile. The prelink verifier reported a 31,783,628-byte cache, SHA256 fb0c87ac782ed8c0c991ecbd9eab07798adc7d90a0bdb6c69fa850ddf9fb5cd8. EFI disk services-smp-faultdiag.vmdk was validated and copied to the isolated clone (SHA256 8dc428e30fcaa9cb4aa25c70c00da556c6f2715e2a64468fa6bce88384154256); its manifest correctly says runtime UNTESTED before VM execution.
- Powered on only vmware/apple-services-smp-test2/apple-services-smp-test2.vmx with two vCPUs and the new first disk. vmrun list showed that clone plus the two unrelated AuraDE VMs, which remained running. The known-good baseline image/profile was not replaced.
- The clone COM1 pipe is \\.\pipe\ravynos-smp-test2. An earlier helper call omitted --pipe and therefore used its default \\.\pipe\ravynos-console; that transcript is invalid evidence for this VM. A corrected read-only attach to the actual pipe, at 2026-10-19 22:51 local, returned zero bytes (logs/smp-faultdiag-serial-correct-pipe.log, empty-file SHA256 E3B0C44298FC1C149AFBF4C8996FB92427AE41E4649B934CA495991B7852B855). The VMware log records EFI boot from the first SATA disk and an unclean Base System HFS warning, but no guest panic, successful shell, or desktop evidence. The guest current state is inconclusive; do not infer success or failure from the powered-on state.
- Next gate: obtain actual screen or serial evidence from this clone. If its pipe cannot provide reliable live output, capture from a fresh powered-off linked clone with a dedicated serial-to-file sink established before power-on. Then use the PID 1 diagnostic to determine the fault location and compare CPU-local GS/per-CPU state, correct it, and retest with repeated boot/reboot and the existing UI/storage/input regression checks. Keep baseline one-CPU operation available throughout.


### Static AP GS/TLS initialization audit (2026-10-19)

- Source inspection of the active XNU branch confirms the expected AP sequence: the common pstart maps the executing LAPIC ID to a logical CPU, calls cpu_desc_load(cpu_datap(cpu)), then enters i386_init_slave on that CPU interrupt stack. cpu_desc_load writes the CPU data pointer to both IA32_GS_BASE and IA32_KERNEL_GS_BASE. XNU thread switch code later installs pcb->cthread_self in IA32_KERNEL_GS_BASE for a 64-bit user thread.
- This rules out only a missing source-level call to initialize AP GS. It does not prove the LAPIC map, CPU data pointer, GS MSRs or thread TLS value are correct at runtime. The fault diagnostic currently prints IA32_GS_BASE and current_cpu_datap(); it does not print IA32_KERNEL_GS_BASE, which is the user GS/TLS base after the user-to-kernel swapgs transition. Add that value if the first diagnostic boot is captured and confirms a TLS/per-CPU discrepancy.
- VMware log for the active diagnostic clone reports VIX_E_TOOLS_NOT_RUNNING. An authenticated vmrun captureScreen attempt produced no image and was interrupted after hanging. The serial sink remains the only viable built-in guest evidence path for this clone. Host free physical memory was about 1.2 GB at the check, so no additional 4-GB VM was started while existing unrelated VMs remained running.
