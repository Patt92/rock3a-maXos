# Big Sur task dyld notification audit and direct guest acceptance

The notification backport is already present in accepted Darwin 19.6 ARM64 kernel b470cfaab233e588539a81bab986697c3cea2983a7118c4c375d309d65c9def9. The earlier PLAN/NOTES statement that MIG 3456/3459 are missing is stale relative to this artifact. This work made no kernel source changes and ran no kernel build.

## Official-source audit

Apple originals and URL/SHA256 provenance are in arm64/downloads/xnu-7195.141.2-dyld-notify/provenance.json. They come from the official apple-oss-distributions/xnu tag xnu-7195.141.2:

- [task.defs](https://github.com/apple-oss-distributions/xnu/blob/xnu-7195.141.2/osfmk/mach/task.defs)
- [task.c](https://github.com/apple-oss-distributions/xnu/blob/xnu-7195.141.2/osfmk/kern/task.c)
- [mach_kernelrpc.c](https://github.com/apple-oss-distributions/xnu/blob/xnu-7195.141.2/osfmk/ipc/mach_kernelrpc.c)
- [ipc_tt.c](https://github.com/apple-oss-distributions/xnu/blob/xnu-7195.141.2/osfmk/kern/ipc_tt.c)

arm64/logs/arm-dyld-notify-source-audit-01.json records current source hashes, accepted unstripped-kernel symbols, generated MIG mappings, layout checks and manual findings. arm64/tools/audit-dyld-notify-source.py performs these read-only checks; its fixed output-directory name must be changed for a fresh replay.

| Slot | Handler |
| --- | --- |
| 3455 | mach_task_is_self |
| 3456 | task_dyld_process_info_notify_register |
| 3457 | task_create_identity_token |
| 3458 | task_identity_token_get_task_port |
| 3459 | task_dyld_process_info_notify_deregister |
| 4821 | mach_vm_remap_new_external |
| Mach trap -13 | task_dyld_process_info_notify_get_trap |

Registration takes task_read_t and one mach_port_make_send_t descriptor. The generated server requires received-send disposition 17, converts the target through convert_port_to_task_read, and releases the task reference after dispatch. The handler retains the offered send right only on success; ordinary ipc_kobject_server request destruction handles errors.

Deregistration takes task_read_t and the caller's integer receive-right name. ipc_port_translate_receive(current_space(), ...) validates caller ownership; a temporary port reference pins identity during matching. A send-only name is insufficient.

The existing eight-slot lazy task array, duplicate/capacity errors, dead-right cleanup, atomic advisory magic, get-trap copyout and rollback match Apple. IPC init starts empty; reset/termination detach under itk_lock and release retained send rights outside the lock. The typed modern MAC hook remains. No success stub, capability broadening or new policy bypass was added.

Older kalloc plus bzero replaces kalloc_flags(..., Z_ZERO). The backport allocates a spare array before locking and inspects the task's array pointer only while locked. Unexpected dyld formats are rejected. Host-compiled layouts match Apple's original: 32-bit notify offset 116/size 176; 64-bit offset 200/size 344; magic 0x49414e46; eight ports.

## Native guest evidence

arm64/logs/arm-dyld-notify-audit-03-cold-a.json is **PASS**. Exact fields: values.CHECKS=[52], values.FAILURES=[0], values.PROBE-STATUS=[0]. All 52 guest_checks entries are PASS, and all 12 top-level regression checks are true.

The direct raw-MIG probe verifies:

- Eight registrations, ninth-slot KERN_NO_SPACE, duplicate KERN_RIGHT_EXISTS, invalid names/rights and an empty list.
- MAKE_SEND preserves caller receive ownership; rejected registrations release offered send rights.
- Trap -13 creates correct send references; repeated gets increment them; short-buffer and bad-pointer failures roll them back.
- Dead receiver pruning/slot reuse and final deregistration release.
- Fork noninheritance while the parent's registration survives.
- A real Apple sleep child: READ task capability accepted, NAME rejected.
- Magic set/clear in the real child's dyld info and retained-right cleanup after target exit.

The same boot runs genuine Apple sample against a live sleep child for one second at 10 ms intervals. It writes /tmp/ravyn-dyld-notify-sample and exits 0, with no MIG 3456/3459 dispatch error and no task_start_peeking error. Missing coresymbolicationd and sampling-thread priority warnings remain visible and are outside this acceptance.

Root launchctl print system, running-job print, taskgated port 9, kickstart, SIGTERM and process disappearance all pass. QEMU PID 468766 exited 0. No QEMU remains from this test.

task_start_peeking is a client suspension-stage diagnostic, not a task.defs RPC or kernel notification handler. The older error was recorded while sampling PID 1. The current ordinary live-child sample has no such error. No dummy peeking endpoint was added, and no causal PID 1 suspension fix is claimed.

Profile: arm64/images/arm-dyld-notify-audit-03, cloned from arm-launchd-permissions-03. Only its HFS root gained /bin/ravyn-dyld-notify-probe; the accepted base root's before/after SHA256 matches. The test compiles scalar-only to isolate the independent raw-fork SIMD concern.

Probe source: arm64/tools/dyld-notify-probe.c.
Probe binary: arm64/build/dyld-notify-probe-02/probe.
Binary SHA256: d5762198657eccab2572daaae96b5709175959a11fefd7c27a57073abe4548b3.
Isolated root SHA256: d3e189e2bd1a3e13dafcf844608d9dc9f2a0541d78cd9c0aa0eeeb0a6888ea91.

## Reproduction and limits

Build/prepare/run scripts are arm64/tools/build-dyld-notify-probe.py, prepare-dyld-notify-probe.py and run-dyld-notify-probe.py. Use fresh --name values and one QEMU at a time. The runner refuses to start while an AArch64 QEMU exists.

The failed arm-dyld-notify-audit-01-cold-a is preserved: its parser incorrectly expected dyld format 2 rather than the documented 64-bit value 1, and interactive Bash history expansion rejected $!. The corrected parser plus initial set +H produced the passing run. Unbooted audit-02 records a preparation-script variable-shadowing failure; audit-03 is the complete test profile.

This establishes registration/port lifetime and real dyld magic behavior. It does not establish load/unload event content, concurrent exec/reset stress, or a separately injected modern-MAC deny policy. Scope remains Neoverse-v1 reference CPU, Darwin cpus=1 and partial Pi5-core QEMU; native Pi5/A76, SMP, peripherals and GUI remain open. No x64 artifact was changed; the overall goal remains incomplete.
