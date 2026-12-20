# ARM64 launchd task-access and print permission checkpoint

2026-10-29. This closes two focused reference-profile gates. It does not establish a complete Sandbox, authenticated system volume, normal daemon set, desktop, or native Pi 5/A76 support.

## Task-access port 9 is installed

Read-only cold GDB evidence in `arm64/logs/arm-launchd-permissions-gdb-04.txt` uses the preserved experimental kernel `c46a3bcb0081a28c30ce18412e7d469b7db7a740b6579c2bd74214d65b88c903`, the original seed-01 root, and an isolated `-disable_aslr` profile. It records:

- `rootless_check_trusted_fd` returns 0 for the flagged taskgated plist, while the three unflagged Library plists return 1.
- Taskgated service flags are 0x180; the system-trust predicate is 1 and launchd claims type 9.
- `task_set_special_port_internal(which=9)` stores the matching nonzero port into the task's access slot and returns `KERN_SUCCESS` for three task creations.

This proves the earlier registration gate passes in the opt-in restricted-file experiment. The previous -1 result was a Sandbox API failure, distinct from the successful untrusted result 1. The later passing cold system dumps independently list `9 access com.apple.taskgated`.

## Separate print failure and narrow fix

The same GDB trace shows genuine Big Sur launchctl uses subsystem 2/routine 708 for job print and subsystem 3/routine 828 for domain print. XPC transport succeeds (0), but launchd replies with EPERM (1), including when stdout is a regular file. Launchd's system-domain authorization operation 4 checks entitlement bit 4, then `sandbox_check_by_audit_token(..., "process-info-pidinfo", SANDBOX_FILTER_NONE)`. The old compatibility provider returns `ENOPOLICY` (103); the public API returns -1 and launchd converts this to denial.

The observed selector-2 request contains the subject PID, exec generation, flags 0x40000000, no filter argument, and zero trailing reserved words. The new handling in `src/ravynos/Kernel/xnu/bsd/kern/kern_ravyn_rootless.c` admits only this exact operation and layout. It permits self queries or PID1-brokered queries, references the subject with `proc_find`, checks `proc_pidversion`, reads the subject's kernel credentials, and permits only root after existing `mac_proc_check_proc_info` authorization. Nonroot receives a denied result. Unknown operations, flags, filters, and extra fields stay unsupported. No Apple entitlement or binary is changed.

The existing `ravyn_rootless_compat=1` initialization gate remains required. The existing `ravyn_taskgated_bootstrap=1` opt-in and flagged taskgated files remain experimental prerequisites; this slice did not broaden that exec exception. Restricted-file write protection is not a complete Apple rootless/Sandbox or authenticated-volume model.

Static Ghidra/REA authorization evidence: `arm64/logs/rea-launchd-system-authorization-01.json`, Evidence `ev_2e1ad7a6e2b2cf27240b4a507794df0b8c275b4a1e1afa3eb6e27b2359bf814b`. Runtime claims above come from GDB and serial observation. The isolated source diff is `arm64/docs/arm-launchd-process-info-query.patch`; the exact preceding source is saved in `arm64/build/source-before/arm-launchd-permissions-01/`.

## Accepted build and cold runtime

- Kernel: `b470cfaab233e588539a81bab986697c3cea2983a7118c4c375d309d65c9def9`.
- Matching unstripped symbols: `da19c0b0d19c382fe5343916284985dc676bdf0d2d598fa47ad78bb987fa5630`.
- Profile: `arm64/images/arm-launchd-permissions-03`.
- HFS input: `arm64/images/bigsur-launchd-permissions-03.hfs`, SHA256 `af82401ab55287174e78d12bc06dc59117590dd7cbb2e9dac622383eafe28861`.
- Acceptance report: `arm64/logs/arm-launchd-permissions-acceptance-01.json`.
- Fresh cold runs: `arm64/logs/arm-launchd-permissions-03-cold-a.json` and `-cold-b.json`, with corresponding serial raw files.

Both cold runs pass original Apple launchd PID1, taskgated PID26, RunAtLoad PID27/PPID1/value121, interactive Apple Bash/echo/ls/ps, root job/domain/running-job print (all status0), and kickstart/kill (status0, sleep absent afterward). Ten scalar guest-probe checks pass: identity, root self allowance, stale generation ESRCH, unknown operation/flags/filter ENOPOLICY, unmapped result EFAULT, PID1 identity, foreign broker EPERM, and a UID501 denied query followed by real UID501 launchctl print EPERM. The root launchctl outputs contain real state, including waiting probe/exit7 and running service PID/runs1; no success stub is involved.

HFS readback confirms launchd, launchctl and taskgated bytes match their preserved Apple sources. Full hashes are in the acceptance report. No x64 VM or Apple binary was modified. The single incremental ARM kernel build passed; no temporary kernel tracing was added.

Re-run the bounded runtime check with a fresh report name:

```sh
python3 arm64/tools/run-launchd-permissions-01.py --name UNIQUE --profile /mnt/build/ravynOS/arm64/images/arm-launchd-permissions-03 --seconds 55
```

The custom test probe is `arm64/tools/permissions-query-probe.c`. Compile with `clang -target aarch64-apple-darwin19.6 -mcpu=cortex-a53 -mgeneral-regs-only -ffreestanding -fno-stack-protector -fno-builtin -O2 -c`, then the existing static ARM64 ld64 flags (`-arch arm64 -static -e _start -segalign 0x4000 -pagezero_size 0x4000`). Its accepted SHA256 is `fee91a770e6e574f899195efd5497f0da1acb0cebc2d04d884c340b94b3b92cf`.

## Remaining limitations

The first raw-svc C probe retained its flags constant in SIMD register v0 across fork; the child issued a zero flags word, yielding ENOPOLICY. GDB and disassembly preserve this observation in `arm64/logs/arm-launchd-permissions-query-gdb-01.txt` and `permissions-query-probe-disassembly.txt`. Scalar-only compilation isolates permission testing. Vector state across raw fork remains an independent investigation, not a proven fixed ABI path. Failed cold reports under permissions-01/02 remain preserved.

Manual bootstrap EIO was neither changed nor retested in this slice. Other Sandbox operations (including mach-lookup/job-creation), full taskgated authorization, daemon health, dyld notifications, native Pi5 CPU support, SMP, peripherals and GUI remain separate gates. Scope is one Darwin CPU on neoverse-v1 in the partial Pi5-core QEMU model.
