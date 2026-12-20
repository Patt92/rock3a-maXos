from pathlib import Path
r=Path("/mnt/build/ravynOS");p=r/"tools/record-mac-v80-signatures.py"
s=p.read_text(encoding="utf-8-sig").replace('assert (x/"security/mac_policy.h").read_bytes()==(r/"src/ravynos/Kernel/xnu/security/mac_policy.h").read_bytes()','assert subprocess.run(["git","-C",str(r/"src/ravynos"),"diff","--exit-code","--","Kernel/xnu/security/mac_policy.h"],capture_output=True).returncode==0')
# Recording historic stage must not be rerun after next-stage modifications.
p.write_text(s)
p=r/"NOTES.md"
s="""
### 2026-10-21 — Eight changed MAC callback signatures; native argument-sensitive enforcement

Added exact pinned v80 typedefs and typed dispatch for all eight changed signatures populated by the Monterey Sandbox: file set length, fsctl/socket/vnode ioctl command widths, sysctl name length, proc debug identity, getattrlist options and both searchfs attrlists. Legacy structs/tables/exported function signatures remain unchanged. Full-argument internal entry points now receive actual BSD arguments; searchfs uses the validated kernel returnattrs allocation rather than its user address. Unrepresentable legacy command widths are rejected when a legacy hook exists; negative file-set lengths are rejected. A legacy searchfs caller without returnattrs fails closed if a modern hook needs it. No changed callbacks are cast into the legacy shadow.

Actual extracted dispatch macros and mac_error_select pass39 host argument cases under UBSan: all eight signatures, static/dynamic/mixed policy lists, wide-command preservation and legacy rejection, missing modern search attrs and denial precedence. This models list locking; it is not native concurrency coverage. Exact all-eight reference prototypes match mechanically. Updated actual-header translator passes338 layout/admission checks:254 unchanged mappings,8 explicitly dispatched fields,73 rejected nonzero slots. The actual full donor remains rejected with10 populated unsupported callbacks. Reports logs/monterey-mac-v80-signatures-{layout-tests,argument-tests,prototype-audit}.json.

Native test driver now checks real getattrlist options and legacy commonattr flags, restricted to mac-v80-probe. User getattrlist(/bin/echo,FSOPT_NOFOLLOW) reaches both callbacks; modern receives options1 and deniesEACCES13. FILEID request options0 is deniedEPERM1 by legacy. OBJTYPE options0 succeeds. All7 MAC tests pass including previous4 signal cases, and25 task-read+12 procinfo+9 low-space policy regressions re-pass. Native halt cleanly unmounts HFS and reaches CPU halted. Other seven changed paths have build/host argument coverage, not all-operation native acceptance. Report logs/monterey-mac-v80-signatures-runtime.json; boot logs and VMX/NVRAM/VMware log retained. EFI SHA2565909fe9e8627df6d6c8c9d2300867d9742ddd5fb1bd7f7b0790ba65bcc23d61a. Separate prior accepted artifacts preserved; exact halted VM stopped, unrelated Catalina/AuraDE untouched.

Reproducible patch patches/monterey-mac-v80-signatures.patch and probe delta saved. Source backups build/monterey-mac-v80-signatures-before. First preparation stopped at an exact whitespace match in socket source, restored only snapshotted files, corrected recipe and reapplied. Initial diagnostic build used unavailable current_proc declaration; corrected to public proc_selfpid/proc_name. Its stale diagnostic prelink attempt was never booted; accepted EFI uses rebuilt probe and uniquely named v2 cache. Compile attempts/logs retained. No modern Sandbox loaded or profile changed.

Next incremental operation is modern __mac_syscall authorization before policy lookup/handler. Implementation and diagnostic deny/no-side-effect checks are in progress in a separate candidate. Full modern Sandbox filter/allocator/IOKit dependencies, remaining new hooks, Catalina backward regression and the main Monterey desktop goal remain incomplete.
"""
with p.open("a") as f:f.write(s)
p=r/"PLAN.md";s=p.read_text()
needle="Full Monterey Sandbox still requests18 non-admitted callbacks and is not loaded."
replacement="Eight changed-signature callbacks now use exact typed dispatch and real full-argument BSD call sites, leaving10 populated non-admitted donor callbacks;338 host layout and39 argument checks pass. Native getattrlist option-sensitive modern denial, legacy denial and allow pass, alongside4 signal tests and46 regressions; other changed paths lack complete native coverage. See logs/monterey-mac-v80-signatures-runtime.json. Full Monterey Sandbox is not loaded."
assert needle in s;s=s.replace(needle,replacement)
p.write_text(s)
