# Apple ARM launchd checkpoint

2026-10-29. Genuine Big Sur 11.6 /20G165 launchd runs as PID1 on the custom Darwin19.6 ARM64 kernel. Four cold reference boots reach `Early boot complete. Continuing system boot.` Apple userspace crypto POSTs pass. Service bootstrap is still incomplete.

## What changed

* Enabled the actual audit subsystem in the BCM board configuration and regenerated stale derived feature headers. This clears setaudit_addr ENOSYS without a success stub.
* Implemented hardware authentication for pthread registration function arguments in the opt-in plain-ARM64 kernel reference path. AUTIZA uses task IA keys, retains failure poison, and restores prior hardware keys/control with IRQs masked.
* Added genuine Apple boot-task executables from the same BaseSystem. A journaled HFS scratch root supports the existing real freeze operation. Preserved executable modes for dyld and filesystem helpers.
* Apple fsck and both mount phases complete; cc_fips_test reports all userspace tests passed. This is not a FIPS certification of the kernel provider.

## Evidence

Kernel SHA256: `a873dec78e8bd50f01a5692fa29ab3b3b717b588efb46d3b0075d15779895d4b`.

Current review profile: `images/arm-bigsur-launchd-11`, with matching unstripped symbols. The source patch is `docs/arm-pthread-function-auth.patch`; audit patch `docs/arm-enable-real-audit.patch`. Full build output is `logs/kernel-build-function-auth.log`.

`logs/bigsur-launchd-early-acceptance.json` records four early-boot cold runs and final HFS readback hashes for twelve Apple programs/cache. `arm-interactive-function-auth-01` passes actual serial commands and post-exit PID1 survival. `arm-pthread-auth-test-01` uses raw registration/create syscalls: valid signed thread executes, tampered signed entry causes child SIGSEGV, PID1 keeps ticking.

## Earlier null-bootstrap failure (historical)

The earlier `rc.server` boot-task invocation of original Apple launchctl returned141 because that job inherited `XPC_NULL_BOOTSTRAP=1`; unsetting the environment variables for descendants did not replace the inherited bootstrap port. This is not evidence that every launchctl operation or all IPC fail. Current interactive-shell results are recorded below.

The root is deliberately incomplete. Optional boot tasks are missing; Sandbox root translation returns103; kern.osreleasetype is absent; APFS split-volume operations are unsupported. A userspace early-boot banner is not a full macOS boot.

## Reproduce

From `/mnt/build/ravynOS`:

```sh
python3 arm64/tools/run-pi3-probe.py --name NEW-UNIQUE-NAME --image-dir /mnt/build/ravynOS/arm64/images/arm-bigsur-launchd-11 --handoff handoff.img --boot-args boot-args.bin --seconds 25 --quiet-trace
```

Harness exit0 means capture completion; examine the raw log. Every probe owns/stops only its QEMU process. Quiet trace omits the every-exception stream that otherwise hits the trace-size cap during userspace.

## Scope

QEMU neoverse-v1 provides real PAuth instructions. The partial Pi5-core board exposes8GiB and four CPUs; Darwin currently uses one. This is not Cortex-A76 arm64e compatibility, full Pi5 emulation, physical Pi5 boot, SMP or GUI acceptance. X64 VMware checkpoints remain unchanged. Apple download provenance remains in ARM-BIGSUR.md.


## Clean-kernel service lifecycle — 2026-10-29

Removed temporary PID1 VFS open/read/readdir logging and rebuilt the functional Darwin 19.6 kernel. Clean kernel SHA256: `50b8d340aa4f54ceedfb17ed51498ffa328d16a2be993d094631511ef44a133d`. The preserved trace-only diff is `docs/arm-launchd-io-traces.patch`.

On clean cold boot `arm-launchd-kickstart-clean-01-cold-b`, genuine Big Sur launchd runs as PID1, the RunAtLoad marker job runs under PID1, taskgated appears in `ps`, and the Apple Bash interactive job runs arithmetic and external Apple `echo`, `ls`, `ps`, and `sample` (sample exit0). The `org.ravyn.arm64-kickstart` LaunchDaemon is loaded with RunAtLoad false. `launchctl kickstart system/org.ravyn.arm64-kickstart` returns0 and starts Apple `/bin/sleep` as a PID1 child; `launchctl kill SIGTERM system/org.ravyn.arm64-kickstart` returns0 and the next `ps` confirms the child is gone. This is actual service start/stop control, not just PID1 boot or an echoed console command.

Explicit reload remains broken. Clean cold boot `arm-launchd-kickstart-clean-01-cold-a` records `launchctl bootout system/org.ravyn.arm64-kickstart` status0, then `launchctl bootstrap system /Library/LaunchDaemons/org.ravyn.arm64-kickstart.plist` returns5 (I/O error); subsequent kickstart reports113 (service not found). `launchctl print system` and `print system/<job>` return EPERM. Thus preloaded-job start/stop works, but explicit plist bootstrap and domain inspection remain open. Launchd still prints `No task-access server configured`, yet the warning does not block the demonstrated service lifecycle.

Apple `sample` now exits0 but reports missing task MIG endpoints3456 and3459 for dyld process-info notifications, then `task_start_peeking` invalid argument. Big Sur source definitions are in [Apple XNU task.defs](https://github.com/apple-oss-distributions/xnu/blob/xnu-7195.141.2/osfmk/mach/task.defs); 3455 and 4821 were backported and the newly reported IDs are not yet implemented. Reproduce the clean service cycle with:

```sh
python3 arm64/tools/run-launchd-service-lifecycle.py --name UNIQUE-COLD-RUN --profile arm64/images/arm-launchd-kickstart-clean-01 --seconds 65
```

Clean cold reports: `logs/arm-launchd-kickstart-clean-01-cold-a.json` (explicit bootstrap failure) and `logs/arm-launchd-kickstart-clean-01-cold-b.json` (service start/stop pass). Root image: `images/bigsur-launchd-kickstart-01.hfs`, SHA256 `940cd124e9d31db54915783e95f1b912b037c50d876763058cee20a4dab25439`.
