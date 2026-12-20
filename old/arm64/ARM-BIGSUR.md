# Big Sur ARM64 userspace

## Big Sur ARM64 Apple userspace checkpoint - 2026-10-28

Unmodified Apple Big Sur 11.6 / 20G165 dyld, arm64e shared cache, echo and Bash now execute on the Darwin19.6 kernel in a separate PAuth-capable QEMU neoverse-v1 reference profile. Echo exits0 on two cold boots; a three-child run exits0 each time and verifies an IB-signed pointer survives fork in both parent and child. Apple Bash3.2.57 runs arithmetic42, external Apple echo and ls /bin, prints SHELL COMPLETE and exits0 on two cold boots. PID1 remains our static diagnostic launcher and keeps ticking after reaping the real Apple processes. This is genuine Apple command-line userspace execution, NOT an Apple launchd boot, desktop, interactive-shell acceptance, or Pi5 CPU/hardware support.

The Cortex-A76 core model lacks PAuth (ISAR1=0000000000100001). Initial unmodified echo correctly returned EBADARCH86. Added opt-in ravyn_arm64e=1 gated by real instruction/generic PAuth capability, process-independent IA/DA keys, task-owned IB/DB/GA keys with fork inheritance and exec renewal, per-EL0-return restoration, and architectural HCR.API/APK in reference handoff. IA/IB/DA/DB roundtrip/tamper and GA determinism checks pass in the real guest. QEMU max's FPAC tamper exception exposed a missing user-exception case; handler added, dedicated child negative acceptance remains open.

Mapped-cache faults identified three real ABI gaps: arm64e subtype must select a separate shared region; dynamically created slide contexts must preserve authentication metadata; v3 authenticated rebases must be signed for user-mode keys, with address/diversity modifiers. Implemented IA/DA shared-cache signing with privileged key/control save/restore and IRQ masking; unsupported process-dependent B-key cache rebases return a real error. Then allowed EL0 architectural counter reads (CNTVOFF0, real54MHz counter) while keeping timer programming privileged. Finally libobjc's47bit pointer-stripping mask exposed the old38bit/4KiB table geometry. BCM bring-up now uses native16KiB,47bit tables; A76 own diagnostic PID1 still passes. Current native16KiB image fails early on Pi3 A53; keep pre-native4KiB image arm-bigsur-child-08 (kernel c6bc82..., matching symbols) for that control and implement distinct build profiles later.

Also fixed ARM pmap removal of invalid PTEs on physical RAM starting0: explicitly require a valid descriptor before treating extracted PA0 as a managed mapping. This resolved child-exit kernel panics; the pre-native4K Pi3 control pi3-zero-pa-fix-01 reached PID1. No PV assertion was suppressed. Native16K Pi3 attempt is not accepted.

Input Apple BaseSystem streamed directly from Apple UniversalMac11.6 restore IPSW; ZIP member CRC passes, full IPSW hash/signature not verified. Seven extracted Apple binaries/cache in the accepted HFS root read back with exact original hashes. REA dyld overview evidence ev_7dbfac7cb6bbb98ee552acf860be22d6c4f0b3642657f9fe40d80bdd0ff7cb1e; shell/header/disassembly/runtime observations also come from ordinary LLVM/7z/QEMU tools. Download/provenance and source patch are saved. No Apple executable/cache byte patches, PAuth bypass, unlocked VMware, or x64 disk changes.

Accepted kernel ac1c4f5c0ab1250d7700d772986bb3ae57d347eba602b645d67c803204614754. Accepted profile arm64/images/arm-bigsur-shell-01 with matching symbols; logs arm-bigsur-shell-01 and arm-bigsur-shell-01-cold-b; report arm64/logs/bigsur-arm64-userspace-acceptance.json. Full instructions/limitations ARM-BIGSUR.md. Overall goal incomplete. Next: interactive shell, broader process/thread/key-lifecycle correctness, real Apple launchd, separate4K/16K targets, then Pi5 software arm64e support, SMP/peripherals and GUI. X64-REMAINING unchanged.

Replay the accepted scripted shell on a fresh QEMU instance:

```sh
python3 /mnt/build/ravynOS/arm64/tools/run-pi3-probe.py --name UNIQUE --image-dir /mnt/build/ravynOS/arm64/images/arm-bigsur-shell-01 --handoff handoff.img --boot-args boot-args.bin --seconds 15
```

The CPU override is recorded in inputs.json and passed by the runner. This is a neoverse-v1 reference CPU, never a Pi5 CPU acceptance. For new profiles use prepare-pi3-kernel.py --board pi5-core --reference-cpu neoverse-v1 --arm64e-reference plus --ramdisk PATH and a new --name. Keep the accepted input directory immutable. Current default build-kernel.py build produces the native16KiB BCM development kernel; a legacy4KiB target still needs its own profile. The source overlay docs/bigsur-arm64-reference.patch is against the prior diagnostic checkpoint, not clean upstream ravynOS.

Payload acquisition tools inspect-bigsur-ipsw.py/fetch-bigsur-base.py preserve Apple URL/range/CRC/hash metadata. BaseSystem extraction used 7z, and host HFS tools built under this workspace staged the unchanged payloads. Runtime root construction scripts build-bigsur-child.py, build-bigsur-repeat.py and build-bigsur-shell.py record the exact static diagnostic launcher sources. They are checkpoint scripts that refuse existing output media. Earlier failure candidates and logs remain available for causal comparison.

Passing Bash -c is a command-line compatibility milestone. It does not prove full POSIX, all Mach interfaces, pthread/workqueue behavior under stress, a secure general arm64e implementation, real launchd/service startup, GUI frameworks, native Pi5 devices, or physical hardware boot.


## 2026-10-29 update

Interactive Apple Bash now passes real serial dialogue. Genuine Apple launchd passes early boot after real audit enablement, signed pthread argument authentication and journaled boot-task root completion. Full service bootstrap remains blocked on launchctl error141. See ARM-LAUNCHD.md and logs/bigsur-launchd-early-acceptance.json for current evidence and limitations.
