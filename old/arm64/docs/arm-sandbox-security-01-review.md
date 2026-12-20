# Restricted-file and root job-creation candidate review

2026-10-30. The kernel build and one bounded cold reference regression pass. No macOS27 runtime test is part of this slice.

## Scope

Provider edit: src/ravynos/Kernel/xnu/bsd/kern/kern_ravyn_rootless.c only. Prior source: arm64/build/source-before/arm-sandbox-mutation-01/. Isolated diff: arm64/docs/arm-sandbox-mutation-01.patch.

The ravyn_rootless_compat=1 registration gate, CSR behavior and prior process-info MAC check remain. Unsupported selectors, operation strings, flags, filters and reserved fields return errors. This limited experimental policy does not implement complete Apple Sandbox profiles, SIP exceptions, verified entitlements or authenticated system volumes.

## Source proof: mmap vnode and maximum protections

- bsd/kern/kern_mman.c:358 obtains fp_lookup. The type switch admits DTYPE_VNODE; lines378-379 obtain fg_data as vp and acquire its vnode iocount.
- Lines472-473 invoke mac_file_check_mmap while the fileproc reference and vnode iocount are held. Error cleanup puts the vnode afterward.
- security/mac_file.c:216 dispatches the hook with a local maximum-protection value and forbids increasing it.
- bsd/kern/kern_mman.c:686-694 passes the resulting maxprot into vm_map_enter_mem_object_control.
- osfmk/vm/vm_map.c:5853-5856 rejects protections beyond the mapping's maximum. bsd/kern/kern_mman.c:965-971 maps that failure to EACCES for mprotect.

The candidate checks DTYPE_VNODE before using fg_data. For restricted MAP_SHARED it removes VM_PROT_WRITE from maxprot, rejects initial write protection with EPERM, and admits read-only shared mapping with a nonwritable maximum. MAP_PRIVATE is untouched by this hook.

## Source proof: requested file flags

bsd/vfs/vfs_syscalls.c:6605-6613 puts raw requested chflags values into va_flags. Lines6569-6576 call mac_vnode_check_setflags BEFORE vnode_authattr validates/masks the request. fchflags uses the same path. bsd/vfs/vfs_attrlist.c:4427-4433 unpacks requested ATTR_CMN_FLAGS then invokes that hook.

bsd/sys/stat.h:496-502 defines SF_SUPPORTED=0x009f0000, including SF_RESTRICTED=0x00080000. A root add attempt is meaningful. The candidate denies adding the bit to an ordinary inode and denies changing flags on a restricted inode. Requested flags never establish trusted origin.

ATTR_FILE_DATALENGTH is outside ATTR_FILE_SETMASK (bsd/sys/attr.h:515-525). setattrlist rejects this size attribute with EINVAL before MAC dispatch; the probe requires that on both classes. Actual size mutation coverage uses truncate/ftruncate/O_TRUNC. The valid setattrlist metadata case is labeled ATTR_CMN_ACCESSMASK.

## Source proof: namespace identity

security/mac_policy.h documents actual vnode identities for create's parent, unlink/link's parent/object, rename's source parent/object and destination parent/optional target, and exchangedata's two objects. security/mac_vfs.c:1033,1104,1592,1799 dispatches those exact objects. The candidate checks each affected object's or parent's restricted bit, handling a null rename target.

Create, clone and UNIX bind guard their destination parent. Existing VFS clone logic strips the source restricted bit (bsd/vfs/vfs_syscalls.c:7839-7840). Write, truncate, metadata and xattr hooks check the referenced object. No executable name or path prefix authorizes a mutation.

The ordinary new-child inheritance invariant is documented in bsd/vfs/vfs_subr.c:8726-8730,8859-8860. The fixture builder marks restricted-dir/inside accordingly. A distinct preexisting-unflagged child is deliberately populated offline before only its parent is marked; this isolates parent-directory checks. This is a fixture contract, not runtime inheritance acceptance.

## Root-only job creation

arm64/logs/arm-launchd-bootstrap-gdb-01.txt proves the selector2 request: job-creation, authenticated submitter PID and exec generation, no filter/argument, flags0x40000000, remaining words0, PID1 broker. Native launchctl submits the real request; API-1 or denied1 both refuse it.

The candidate admits only that exact layout, self/PID1 broker, referenced live PID and matching generation, real kernel-root subject AND broker credentials. This is our explicit root-only compatibility rule; Apple's private profile/entitlement rules are not reproduced. Fork/exec authorization remains in bsd/kern/kern_fork.c:440 and bsd/kern/kern_exec.c:5348. The query does not change service rootless trust.

The regression executes genuine root launchctl bootout/bootstrap/print/kickstart/ps/kill and requires the real process to have PPID1/UID0. It then checks a separate valid job absent, execs genuine launchctl bootstrap as UID501, and checks it remains absent. The direct UID501 query must deny1. Missing-file bootstrap must still fail.

## Probe matrix

arm64/tools/sandbox-mutation-probe.c compiles and links exit0 with scalar ARM64, -Wall -Wextra -Werror. Linker output contains its default missing /System/Library/Frameworks search-directory warning; no framework is imported. Exact compiler output/hashes: arm64/logs/sandbox-mutation-probe-build-01.json and arm64/build/sandbox-mutation-probe-01/compiler-output.txt.

Cold-02 passes the complete76-check path, with0 failures. The existing10 permission checks and3 job-creation checks also pass.

| Surface | Restricted/denied | Ordinary/allowed controls |
| --- | --- | --- |
| Data and size | write, truncate, ftruncate, O_TRUNC | actual write, truncate, ftruncate |
| Trust bit | chflags/fchflags removal and forging; setattrlist removal/forging | UF_HIDDEN set/clear and flag readbacks |
| Metadata | setattrlist access mask, chmod, chown, utimes, setxattr, removexattr | same valid calls on ordinary inode |
| Shared mappings | writable denied; read mapping allowed but mprotect write denied EACCES | writable map persists bytes; read-to-write promotion succeeds |
| Private mapping | writable private map allowed; file remains unchanged | ordinary VM semantics retained |
| Namespace | restricted source/target/parent rename/unlink/link/create/mkdir/symlink/rmdir/exchangedata | ordinary create/rename/link/unlink/mkdir/rmdir |
| Integrity | original16KiB data, size and bit checked before/after | shared-map changes read back |

ACL, clone and UNIX-bind hooks are source/type-checked by the kernel build; this probe does not establish runtime acceptance for those three subpaths. Raw block-device I/O, privileged filesystem ioctls, unmount/remount, named streams and broader volume identity remain audit/test gaps. No comprehensive tamper-proof-system claim is made.

## Build and profile

Build command: python3 arm64/tools/build-sandbox-security-kernel-01.py --name arm-sandbox-security-kernel-01. It acquires a project lock, rejects competing kernel build/project ARM QEMU processes, backs up shared outputs, then invokes python3 arm64/tools/build-kernel.py build.

Logs/command/driver output/preservation guards: arm64/build/arm-sandbox-security-kernel-01/. Build exit0. Accepted b470 kernel/symbols, accepted HFS and both derivative HFS hashes remain unchanged.

- Kernel SHA256: 879970fb0728e675d2df4680d84d1fab26b9c9f2b6e050b0a3b7c027be286e5a.
- Matching symbols SHA256: 8148cfb3dc30cf1f4eb299f62d831ae7067b40e41b863cc97cef7b35c146eb20.
- Combined HFS arm64/images/bigsur-sandbox-security-01.hfs SHA256: 8000694ca0c5f209c7b8c7de889232d4f1bfd73aa0a72d51e9fc799866ce342d.
- Fixture builder/readback manifest: arm64/tools/build-sandbox-mutation-root-01.py and arm64/build/bigsur-sandbox-security-01/build.json.
- Unique profile: arm64/images/arm-sandbox-security-01. Complete inputs.json includes copied symbols, source digest, HFS source, all file digests and accepted unchanged boot arguments.
- Runner: arm64/tools/run-launchd-bootstrap-regression-01.py with --mutation-probe, this profile, --expected-kernel-sha256 matching above, --name UNIQUE, --seconds85.
- Parser-only evidence: arm64/logs/arm-launchd-bootstrap-parser-check-01.json; 18 captured/synthetic cases checked independently of guest execution.

Cold-01 ran this candidate but is harness-incomplete, not kernel acceptance. At stage3/90.09s the1842-byte input produced818 BELs, leaving1024 accepted characters and dropping the end/newline. No suite status or mutation execution appeared; no panic appeared. QEMU cleanup exited0 and the PID is gone. All base/derivative HFS hashes remain unchanged. Evidence: arm64/logs/arm-sandbox-security-cold-01.json, -serial.raw, and -harness-review.json. No second run has started. Scope remains Big Sur11.6 on Darwin19.6, neoverse-v1 reference, Darwin cpus1, partial Pi5-core model. No Mac hardware, native A76/Pi5, macOS27, SMP or GUI acceptance.

## Verified cold-02 result

After the owner repaired and separately checked UART transport (eight prompt/sentinel-gated groups, max316 bytes, paced writes), the reviewed cold-02 completed in7.928 seconds. All27 runner checks pass; guest mutation76/0/status0, existing permissions10/0, job-creation3/0. This is one passing bounded cold run, not repeated/stress acceptance.

Root launchctl bootout/bootstrap/print/kickstart/kill returns0; the real reloaded sleep is PID48/PPID1/UID0 and is absent after kill. The Library service remains system service0. UID501's direct query denies1; genuine UID501 bootstrap returns5, and the separate job remains absent113 before/after. A missing plist still returns5. Port9, RunAtLoad, original process-info negatives and interactive completion pass.

Guest checks verify all16384 original restricted bytes and the bit intact after attempted mutations. Post-run actual profile ramdisk.img and source HFS SHA256 are both8000694ca0c5f209c7b8c7de889232d4f1bfd73aa0a72d51e9fc799866ce342d. All profile file digests match; preserved b470 and base HFS digests match. QEMU PID475402 cleanup exit0; process gone. No panic observed.

Complete report/raw/host logs: arm64/logs/arm-sandbox-security-cold-02.json, -serial.raw, -host.txt. Consolidated manifest with all76 pass labels, all27 checks and actual post-run hashes: arm64/logs/arm-sandbox-security-acceptance-01.json.

The ACL/clone/UNIX-bind runtime subpaths remain untested, as do general profile installation/evaluation, capability tokens, modern security and authenticated-volume semantics. No additional QEMU was run.
