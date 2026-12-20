# Sandbox coverage and compatibility-family audit

2026-10-30. This is a source and shipped-client coverage audit, plus one narrowly scoped provider candidate. It does not establish complete Apple Sandbox or macOS27 compatibility. Current runtime family: Darwin19.6 kernel, Big Sur11.6/20G165 userspace, neoverse-v1 reference CPU, Darwin cpus1, partial Pi5-core QEMU model. Native Pi5/A76, Mac hardware, SMP and GUI remain separate gates.

## Available source and exact release mapping

Apple's [macOS26.5 release manifest](https://github.com/apple-oss-distributions/distribution-macOS/blob/macos-265/release.json) explicitly maps xnu to xnu-12377.121.6. Its gitlink is ac9718fb1af618d5ce8678d0dc6e8a58f252216f. Apple's macOS11 branch manifest identifies macOS11.5 and xnu-7195.141.2, gitlink776661b72c2db9861865df68d309f6f35faccff4; it is a useful Big Sur family reference, not proof that the11.6 private Sandbox component is identical.

Fresh official GitHub API inventory captured23 distribution branches and166 tags. Branches stop at rel/macOS-26; no macos-27 tag appeared in the complete tag inventory. The newest XNU tag observed is xnu-12377.121.6. Thus the public source comparison is Darwin19 versus Big Sur11.5 reference versus macOS26.5. Exact macOS27 implementation source was not available in this official inventory. An apple-oss-distributions/Sandbox repository lookup returned404, and Sandbox is not a project in the inspected release manifests. A private implementation must not be invented from a public function name.

Official [Apple release guidance](https://developer.apple.com/news/?id=k1mtkt1k) says macOS27 is Apple-silicon-only. This constrains the eventual target; it does not supply the private Sandbox ABI.

All focused source/API/doc downloads, URLs, retrieval times and SHA256 digests are in arm64/downloads/sandbox-audit-20261030/provenance-*.json. The failed guessed __sandbox_ms.s URL is retained as404; the actual public alias is in libsyscall/Platforms/syscall.map. No full new XNU tree was cloned or built, and no macOS27 runtime was started.

## Framework syscall contract versus private selectors

Both public XNU references retain syscall381 as __mac_syscall(policy, call, arg). The public syscall map aliases __sandbox_ms to it and __sandbox_msp to __mac_set_proc. The public [MAC dispatcher](https://github.com/apple-oss-distributions/xnu/blob/xnu-12377.121.6/security/mac_base.c) checks the caller's MAC syscall permission, finds the named registered policy, and invokes that policy's mpo_policy_syscall. This establishes transport and policy isolation; it does not publish the private Sandbox selector ABI.

The provider's accepted baseline has only selector2 for exact file-write-data and process-info-pidinfo forms. The candidate adds only the observed no-filter audit form of job-creation, with an explicit root-only rule. Unknown selectors and query forms remain unsupported.

The shipped Big Sur client was inspected without executing it or changing shared REA state: existing ipsw dyld extraction and LLVM tools produced derived Mach-O inspection artifacts from the unchanged pinned cache. Evidence is in arm64/build/sandbox-audit-client-20261030/{provenance.json,selector-calls.json,*symbols.txt,*disassembly.txt}. It contains40 direct __sandbox_ms callsites across libsandbox.1.dylib and libsystem_sandbox.dylib. Nearby immediate arguments expose the following26 numeric values. These are observed client callsites with enclosing symbol labels, not a complete kernel selector enumeration or authorization specification.

| Value | Observed Big Sur client label/use | Provider state |
| --- | --- | --- |
| 0 | sandbox_apply / sandbox_apply_container path | No profile installation |
| 1 | sandbox_init_with_parameters preflight | Unsupported; exact kernel behavior unestablished |
| 2 | sandbox_check_common and rootless/trust helpers | Only three exact operation strings/layouts in candidate |
| 3 | sandbox_note | Unsupported |
| 4 | container_path_for_pid / audit_token | Unsupported |
| 5 | extension_issue | Unsupported |
| 6 | extension_consume | Unsupported |
| 7 | extension release variants | Unsupported |
| 8 | extension_update_file | Unsupported |
| 10 / 11 | suspend / unsuspend | Unsupported |
| 12 | passthrough_access | Unsupported |
| 13 | set_container_path variants | Unsupported |
| 15 | user_state_item_buffer_send | Unsupported |
| 16 | inspect_subsystem | Unsupported; policy-name provenance is partly dynamic |
| 21 | check_bulk | Unsupported; cannot infer layout from selector2 |
| 22 | compile_named / builtin_query | Unsupported |
| 28 / 29 | reference retain/release | Unsupported |
| 30 | init_from_pid | Unsupported |
| 46 | root translation / network-approval helper labels | Unsupported; subcommand semantics unresolved |
| 51 | proc_getprofilename / proc_getcontainer | Unsupported |
| 52 / 53 | message filter queries / release | Unsupported |
| 259 / 260 | protected-volume / protected-directory / datavault helper labels | Unsupported; private rootless contracts unresolved |

The table is deliberately bounded to observed direct calls and literal argument evidence. Missing numbers are unknown, not unused. Enclosing LLVM symbol labels can include private helper bodies; they do not prove a public selector name. No unobserved selector was implemented from Internet tables.

For selector2, result0 means an allowed query result, result1 denied, and syscall error is a distinct API failure. GDB demonstrates launchd's helper accepts only API0; unsupported API-1 and denied1 both refuse import. The query's supplied PID/generation is resolved against live kernel process state; caller-provided UIDs, entitlement booleans and operation flags never become authority.

## Rule and profile formats

Two unmodified Big Sur plaintext profiles were extracted from the project's preserved Apple BaseSystem.dmg only for inspection:

- System/Library/Sandbox/Profiles/system.sb, SHA256ad376bbfd11de661800fed586e6d87fb1ea99950ad109ee18eaf1d6c3961d6b8.
- System/Library/Sandbox/Profiles/application.sb, SHA256d7f27fc7213305901b37d4cb778850ad1e0c5d728b09be55de70312a165a5267.

They are under arm64/build/sandbox-audit-client-20261030/profiles/. They demonstrate versioned Scheme-style forms, default denial, definitions, imports/parameters, Boolean filters, literal/subpath/regex-like path filters, operation families, entitlements and extension classes. An entitlement expression in source is not evidence that an arbitrary input dictionary should be trusted.

The clients also demonstrate named compilation, application of compiled/container profiles and builtin-profile queries. The exact serialized bytecode, operation-ID table, filter encodings, verifier requirements and per-release revisions are not established by public XNU or SDK docs. Supporting a few readable expressions or returning success from profile application would not establish a sandbox.

Apple's [App Sandbox documentation](https://developer.apple.com/documentation/security/app-sandbox) and [configuration guidance](https://developer.apple.com/documentation/xcode/configuring-the-macos-app-sandbox) describe a real resource confinement contract. [File access documentation](https://developer.apple.com/documentation/security/accessing-files-from-the-macos-app-sandbox) includes containers and revocable security-scoped resource access, alongside independent filesystem authorization. These public contracts give acceptance requirements, not private bytecode layouts.

## MAC hook inventory and callsite coverage

The machine-readable inventory arm64/downloads/sandbox-audit-20261030/mac-hook-inventory.json enumerates every field in each inspected mac_policy_ops vector:

| Source | MAC_POLICY_OPS_VERSION | Vector fields |
| --- | --- | --- |
| Current ravynOS Darwin19 tree | 62 | 335 |
| Public xnu-7195.141.2 | 75 | 335 |
| Public xnu-12377.121.6 | 93 | 335 |

Identical vector length does not mean ABI equivalence. Reserved slots have become typed hooks, old task hooks changed, and signatures/labels/callsite behavior differ. Current security/mac_policy_v80.h is a separate typed compatibility effort for an earlier family; it is not permission to register an arbitrary newer policy as version62 or80.

The candidate registers20 callbacks including its syscall callback. That is a statement about one provider's initialized fields, not a security-coverage percentage. It allocates no per-credential Sandbox label slot, attaches no process profiles, and supplies no general evaluator.

| Family / trigger | Existing source dispatch | Current provider coverage / gap |
| --- | --- | --- |
| Policy requests | security/mac_base.c::__mac_syscall | Narrow exact queries only; no profile loader |
| Data and file-size mutation | security/mac_vfs.c; vfs_syscalls truncate/ftruncate; vfs_vnops and kern_descrip | Candidate guards restricted inodes; ordinary DAC remains |
| Shared file mappings | kern_mman.c -> security/mac_file.c | Candidate denies restricted shared writes and lowers maxprot; private mapping preserved |
| Metadata/xattr | vfs_syscalls, vfs_attrlist, vfs_xattr -> mac_vnode_check_* | Candidate blocks restricted object mutations and flag forging/removal |
| Namespace | vfs_subr/vfs_syscalls -> create/link/unlink/rename/exchange/clone | Candidate checks affected vnode/parent identities; no general path-filter evaluator |
| Process creation/exec | kern_fork.c::mac_proc_check_fork; kern_exec.c::mac_vnode_check_exec, inheritance/credential transitions | Framework present; provider has no per-process profile inheritance/evaluator |
| Proc info and task ports | proc_info.c; security/mac_process.c and mac_mach.c; task/VM access paths | One root-only advisory proc-info query; full taskgated/MAC delegation parity unestablished |
| Launchd jobs and Mach names | Launchd's audit-token queries plus existing Mach/task framework | Exact root job-creation compatibility only; no general mach-lookup/register policy |
| Network/POSIX IPC | socket framework, posix_shm.c and corresponding MAC families | No provider network, shm or semaphore confinement |
| IOKit | IOUserClient.cpp calls mac_iokit_check_open_service/open/properties | No provider IOKit class/property policy |
| System operations | MAC system/sysctl/mount hooks | No general provider rules or authenticated-volume model |
| Modern launch constraints | Latest mac_process.c::mac_proc_check_launch_constraints, latest kern_exec and task-special-port paths | Absent from this provider/family; requires exact structures, verified signing policy and callsites |

The complete latest header adds launch constraints, task special/exception-port checks, service-port derive notification, iopolicysys checks, newer credential transitions, graft/remount and vnode operations. The full names/line references and removed/replaced slots are in the inventory JSON. Porting a vector without its real callsites would still leave gaps.

## Prioritized gap matrix and acceptance path

| Priority | Gap | Concrete next implementation/acceptance gate |
| --- | --- | --- |
| P0 | Restricted-bit integrity through alternate mutation routes | Finish candidate cold probes: denied writes/size/flags/shared-mmap/namespace; ordinary controls and unchanged restricted bytes; explicitly test remaining ACL/clone/UNIX-bind paths |
| P0 | Trust originates from manually seeded HFS metadata | Keep experimental opt-in; establish who may seed/change trust, authenticated boot/system-volume identity and privileged raw-device/ioctl/remount boundaries before claiming SIP/system trust |
| P0 | Missing general profile installation | Recover exact selector0/1 arguments and matched compiled-profile format; bounded kernel verifier; reject malformed/unknown profile features; never report installed unless a real policy exists |
| P1 | Missing per-process labels and lifecycle | Immutable policy state, credential labels, fork inheritance, exec transitions and teardown; concurrency, PID reuse and dropped-credential negatives |
| P1 | Missing shared evaluator for query and enforcement | Versioned operation/filter schema; one decision engine used by explicit queries and every real MAC hook; compare query answer with actual denied syscall |
| P1 | Mach/service delegation | Authenticate submitter tokens against live PID/generation and kernel credentials; preserve taskgated/task-port authorization; default-deny unsupported job/Mach operations; test forged/stale/foreign identities |
| P1 | Extension capabilities and user intent | Exact issue/consume/release ABI, unforgeable object-bound tokens, bounded lifetimes/revocation/reference accounting and verified broker authority; guessed strings cannot grant access |
| P1 | File identity and filter semantics | Correct inode/mount/generation identity, canonical aliases and symlink/hardlink/rename behavior; race tests; coherent fd/path queries and namespace enforcement |
| P2 | Network, IPC, IOKit, signals/debugging, sysctls, mount operations | Implement and test typed hook families incrementally with real allowed/denied operations and neutral ordinary controls |
| P2 | Modern policy/KPI ABI | Separate versioned adapters and full callsite inventory for each supported family; reject unrecognized policy versions; preserve MAC error composition |
| P2 | Modern code signing / launch constraints | Match public XNU26.5 structures and actual verified signature/entitlement providers; no platform flag or entitlement fabrication |
| P3 | Exact macOS27 private contracts unavailable here | Pin official source/SDK and owned shipped artifacts when available, rebuild the delta matrix, then authorize a later runtime program; no27 runtime claim now |

A credible broad-support design uses a userspace compiler to produce a strict, versioned policy representation and a bounded kernel verifier/evaluator. The kernel never evaluates arbitrary Scheme text or trusts a supplied entitlement dictionary. Profile application must define whether it narrows an existing policy, inheritance rules and atomic transition behavior. Bytecode parsing, operation IDs, filter semantics and extension authority must first be backed by exact matched artifacts or source. Unknown encoding/feature combinations remain explicit errors.

Each family should progress through decode/verify, immutable profile state, query/evaluator agreement, actual hook enforcement, lifecycle/race negatives and cold daemon/app regressions. Existing MAC decisions remain composed; default success for unknown operations or a broad permissive entitlement bridge is excluded.

## One kernel versus multiple macOS releases

One kernel binary can support more than one userspace release if it implements the required ABI superset or explicit versioned adapters. That is a compatibility engineering result, not something established by changing kern.osrelease or an Xcode deployment target.

Keep the current Darwin19/Big Sur reference as a measured development family. Maintain separate per-release userspace roots, dyld caches, signature/AMFI inputs, Sandbox/KPI versions, Mach/syscall definitions, driver sets and test manifests. A modern family based on the latest public XNU26.5 source is a major port/rebase program with its own platform bring-up. The eventual Apple-silicon-only27 target should have a separate delta matrix until its exact source/private contracts are established.

Xcode's minimum deployment target governs an app's OS/library availability contract. It does not make a Darwin19 kernel implement newer Mach, VM, code-signing, driver, profile or security semantics. A supported range must be stated by tested releases and explicit limits for each architecture/security family.

## Candidate implementation and current evidence

The candidate source/proof/runtime matrix is in arm64/docs/arm-sandbox-security-01-review.md; source/patch digests are in arm64/logs/arm-sandbox-security-01-source-review.json. The single coordinated kernel build passed; candidate kernel879970fb... and matching symbols8148cfb3... are isolated in arm64/build/arm-sandbox-security-kernel-01/ and profile arm64/images/arm-sandbox-security-01.

The first cold run, arm64/logs/arm-sandbox-security-cold-01.json, is harness-incomplete: an1842-byte bulk UART command produced818 BELs and stopped at stage3, consistent with1024-byte input capacity. No mutation/status records appeared; no panic appeared; QEMU cleanup exited0. All accepted/derivative HFS hashes remain unchanged. It is neither a kernel pass nor evidence that these policy hooks fail. The owner repaired and separately checked the transport before the reviewed cold-02.

No PLAN.md or NOTES.md was edited by this slice while other agents were active. No commit or push was made.


Cold-02 passes all27 runner checks: mutation76/0, existing permission10/0, job-creation3/0, actual root bootstrap/start/stop and UID501 refusal with no registered job. The reloaded service remains system service0; missing-file bootstrap fails5. Guest restricted data/flag integrity and all post-run source/profile/HFS digests pass. QEMU cleanup exits0 with the PID gone. Full acceptance: arm64/logs/arm-sandbox-security-acceptance-01.json. This is one bounded passing reference boot; the untested runtime paths and broader profile/security gaps above remain open.
