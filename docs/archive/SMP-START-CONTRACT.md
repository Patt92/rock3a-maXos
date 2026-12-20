# SMP startup contract candidate (2026-10-21)

Status: source, host tests, split ACPI build and XNU build pass. Native four-CPU
boot/registration and clean halts are observed; per-CPU execution acceptance
remains incomplete after probe setup failures. Existing
2/4/8-vCPU native results in `SMP-DIAGNOSIS.md` belong to the earlier candidate
and are not evidence for this change. No running VM or preserved image was
modified by this work.

## Observed source defects

1. `cpu_topology_start_cpu()` discarded the real `processor_start()` result and
   returned success after a failed launch. ACPI consequently forced the IOCPU
   object to Running. A registry object could therefore claim a processor was
   running despite an underlying start failure.
2. ACPI skipped the BSP's second `ml_processor_register()` phase. That phase is
   responsible for binding `cpu_datap(0)->cpu_id` to its IOCPU, finalizing XNU's
   topology, and invoking the BSP machine-init callback. On a one-CPU machine,
   topology finalization was never invoked at all.
3. ACPI manually invoked `initCPU()` for CPUs before they started, and the real
   machine callback set the state back to Uninitialized. Repeated machine-init
   callbacks also repeatedly incremented the interrupt controller's enabled
   count.
4. `ml_processor_register()` accepted arbitrary MADT x2APIC IDs, while the
   underlying LAPIC maps contain only 256 entries. The map's checks are asserts.
   It also counted registration attempts before allocation succeeded, so a
   failed registration followed by a retry inflated the topology-sort count.
   Inspection of `cpu_data_alloc()` also establishes that registration does not
   fully roll back reserved CPU slots and topology resources after failure.

These are source-established defects. They are not claimed to explain the old
eight-CPU WindowServer crash or the captured sleep panic. The original PID 1
allocator failure was already fixed by registering all CPUs before releasing
commpage initialization.

## Change

The BSP now takes the same required second registration phase as the APs.
`processor_start(master_processor)` runs machine initialization on the existing
boot context; it does not reset the BSP. CPU Running state is published only
from the real machine-init callback. Interrupt preparation is separate and
idempotent. The topology wrapper returns the real launch result, validates its
logical index, and registration rejects unsupported LAPIC IDs/null outputs
before map access, enforces the compiled CPU-array bound, and counts successful
registrations only. A registration failure latches its real error and rejects
later registration/start attempts until reboot, so partial CPU state is never
fed into topology sorting. This does not claim recovery from native allocation
failure.

The narrow delta is `patches/smp-start-contract.patch`. Exact before snapshots
are under `build/smp-start-contract-before`; hashes and byte-identical patch
replay evidence are in `logs/smp-start-contract-prepare.json`.

## Validation

`python3 tools/test-smp-start-contract.py` extracts the actual ACPI CPU startup
region, CPU init/interrupt/registration methods, machine registration function,
and topology-start wrapper. It compiles them with ASan and UBSan against modeled
IOKit, topology sorting, allocation, and processor-start boundaries.

523 scenarios / 158,091 assertions pass: modeled 1/2/4/8/16/32/64 CPUs, dense and
sparse APIC IDs with reversed firmware order and BSP last, failure at every
registration/start position, actual BSP/IOCPU association, CPU state only after
successful callback, idempotent interrupt setup, invalid LAPIC IDs/null outputs,
logical/registration bounds, and failed-registration retry/start rejection. Both exact old
functions are negative controls: the old topology wrapper fails CPU 1 launch
failure propagation, and the old registration function wrongly accepts a
post-failure retry. Positive cases retain ASan leak checks; the negative controls disable
leak reporting because the expected assertion exits before fixture cleanup.

This is host control-flow coverage, not a native scheduler, CPU-race, hardware,
or sleep/resume test. `logs/smp-start-contract-host.json` preserves all cases,
extracted-source hashes, compiler arguments, and the two expected failures.
Python compilation, source `git diff --check`, and `git apply --check` plus
byte-identical five-file replay pass.

## Native gate and limitations

Run `python3 tools/build-smp-start-contract.py` only after coordinating the
single heavy-build slot. It preserves the previous kernel, ACPI bundle and
kernel logs, builds the split ACPI platform and then XNU serially, and writes
unique candidate artifacts plus `logs/smp-start-contract-build.json`.

The serialized build completed with both commands exiting 0. XNU rebuilt
`cpu_topology.o` and `machine_routines.o` and linked `kernel.unstripped`.
Both outputs are verified x86_64 Mach-O files:

- `build/kernel-smp-start-contract-unstripped`, 17,421,032 bytes,
  SHA256 `81097bc03f07deeb63e98d38b547a659c69cdab97216608469cf86f40678c54a`.
- `build/smp-start-contract/RavynACPIPlatform.kext/Contents/MacOS/RavynACPIPlatform`,
  142,224 bytes, SHA256
  `50dbf443b32a0e37f8782f5b3cbd0a9bc9a54506b547a73c0d0a04e709bffd04`.

An initial ACPI attempt failed because the concurrently added opaque
`IOUCFilterPolicy` declaration was hidden behind `XNU_KERNEL_PRIVATE`, while
the public expansion storage mentioned it. The header owner moved only the
forward declaration outside that guard; this SMP worker did not modify the
IOUserClient source. The original failure log/report are retained under
`build/smp-start-contract-failed-acpi-1`. The accepted build reports and complete
logs are under `logs/smp-start-contract-*` and `logs/kernel-smp-start-contract*`.
All five SMP source hashes match before and after the build. Previous artifacts
remain under `build/smp-start-contract-artifacts-before` (kernel SHA256
`b985328553b965dd796e03b08e074d95370f3e1a4bd40e611dd80874c765239e`,
ACPI executable SHA256
`0db007d63d17890cc917bfe95301e084c55bac86939d6a5d05966944a8d269a8`).
No VM was booted.

## Isolated native four-CPU trial (2026-10-21)

The exact candidate was subsequently packaged with 69 frozen private bundle
inputs and the preserved corrected graphics family. FAT cache SHA256 is
`01f2454eebaa6bf0ece5493e51c6b50c20c2e22de6285f5b68d1dc5ee1cf91ac`;
EFI VMDK SHA256 is
`205e4898f0d3b47b43c8db7d5dc83f72c8552c621d1ebe85198bb19a1598c176`.
The VM copy still has that exact EFI hash after both trials.

A new `vmware/smp-start-contract-4cpu` profile used an independent stock
vmware-vdiskmanager monolithicSparse conversion of the stopped diagnostic
Catalina root. The disk has parentCID ffffffff and no backing file. It used
four cores in one socket, 8 GiB RAM, its own COM1 pipe and VNC5934. The preserved
running shared-window Catalina profile was untouched.

Both cold boots reached a responsive native Catalina shell. The first boot
records BSP APIC0 bound on the boot context; native sysctl active/logical/
physical maxima are four, and IOCPU registry numbers 0..3 are all Running.
Automatic sleep settings were set/read back as zero, with a 2048 MiB task cap.
Both trials ended in native HFS unmount, done and CPU halted before powering
off that exact halted clone. Final VMX/NVRAM/vmware.log are preserved under
`logs/smp-start-contract-4cpu-final-state`. The after-stop `vmrun` capture shows
only the preserved shared-window Catalina profile.

**No new per-CPU execution pass is accepted.** The first long-line serial
transfer stalled amid boot chatter; after stopping only that local collector,
guest Ctrl-C restored the shell. A short-line transfer reconstructed the
exact expected MD5 `181bfca4e0a1c656dbf20e9f3ed57d53`. Its invocation omitted the
required count argument and exited2 before testing. The next cold boot cleared
`/tmp`; the corrected `smp-acceptance 4` invocation therefore found no binary
and exited127. These are setup failures, not observed CPU-worker failures.
`logs/smp-start-contract-runtime.json` deliberately has passed=false and empty
per_cpu results. Native per-core execution, GUI interaction and eight CPUs
remain unaccepted for this candidate. Captured VNC retained the boot console
while native WindowServer/loginwindow processes were present.

The later reusable `images/smp-start-contract-utils.vmdk` is a 16 MiB FAT16
whole-disk utility (volume RAVYNSMP), mirrored into the Windows `images/`
directory. SHA256 is
`7d238a3210d1564e06e2a123d2c740aa78da6f55bc199a595eb46903cba903da`.
It contains the exact existing probe (SHA256
`43ed794c20550c88cb1bb6601a5c0e044309dc624ba8236898f08446f72b5386`),
provenance, instructions and `run-4cpu.sh`. The runner verifies source/copy MD5,
copies into `/private/var/tmp/smp-start-contract`, passes argument4, and prints
the explicit result. It does not halt. qemu-img check, full raw/VMDK/raw byte
roundtrip, extracted-probe identity, shell syntax and mirror hashes pass;
`logs/smp-start-contract-utils.json` records them. Utility preparation did not
start or modify any VM/VMX. Any later trial must first identify/mount the FAT
volume read-only and confirm the guest binary hashes before executing it.

Native regression must use an isolated stopped test profile, retain the
one-CPU baseline, and verify BSP binding and Running IOCPU state, actual
per-CPU `smp-acceptance` execution at 1/2/4/8 CPUs, desktop/edit persistence,
native reboot and clean halt. Sparse/high IDs and more than eight CPUs are not
native-accepted by the host model.

System S3 sleep/resume remains unsupported. `ACPICPU::haltCPU()` and the ACPI
platform sleep transition still lack an implementation. No panic was removed,
CPU stop fabricated, or root-domain capability introduced. Keep automatic
sleep disabled in the isolated desktop profile. The existing XNU
`IOPMSetSleepSupported` platform query is graphics-conditional and is bypassed
by emergency paths; it does not establish a complete permanent platform veto.
