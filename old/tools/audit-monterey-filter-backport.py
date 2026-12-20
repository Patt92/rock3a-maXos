from pathlib import Path
import subprocess,json
r=Path("/mnt/build/ravynOS");old=r/"src/ravynos/Kernel/xnu";ref=r/"src/apple-xnu-8020.140.41-reference"
groups={
"mask_api":["proc_get_syscall_filter_mask_size","proc_set_syscall_filter_mask","proc_set_syscall_filter_callbacks","proc_set_syscall_filter_index","proc_set_filter_message_flag"],
"task_state":["task_get_mach_trap_filter_mask","task_get_mach_kobj_filter_mask","task_copy_filter_masks","task_transfer_mach_filter_bits","TF_FILTER_MSG"],
"trap_enforcement":["mac_task_mach_trap_evaluate","mach_trap_returns_port"],
"kobject_enforcement":["ipc_kobject_set_kobjidx","KOBJ_IDX_NOT_SET","mac_task_kobj_msg_evaluate"],
"ipc_messages":["mach_msg_filter_register_callback","mach_msg_fetch_filter_policy","task_get_filter_msg_flag"]
}
j={"source_roots":{"current":str(old),"reference":str(ref)},"groups":{}}
for group,patterns in groups.items():
 j["groups"][group]={}
 for label,root in [("current",old),("reference",ref)]:
  cmd=["rg","-n","--glob","*.c","--glob","*.h"]+sum((["-e",p] for p in patterns),[])+[str(root)]
  q=subprocess.run(cmd,capture_output=True,text=True);assert q.returncode in [0,1]
  j["groups"][group][label]=q.stdout.splitlines()
j["constraints"]=[
"masklen is operation-count API, while storage is a bit string; do not confuse entries and byte count",
"mask bit1 means fast allow; bit0 requests policy evaluation; denial must bypass handler",
"preserve legacy UNIX mask pointer API and source/binary proc/task field offsets",
"reference mask setters borrow pointers; do not copy mutable masks and accidentally retain stale allow bits",
"fork/exec/corpse transfer and profile-owned mask lifetime must be audited before loading real donor",
"modern thread_ro/proc_ro layouts must not replace legacy task/proc structs wholesale",
"register callback pair transactionally and validate before publishing any state; reference partial failure can leave first callback installed",
"kernel-object map is a mapping from actual MIG message ID to profile filter index, not a fake constant365",
"absent MIG IDs must return ENOENT through the public setter; verify actual donor behavior on missing native routines",
"port-returning Mach traps must return NULL on denial; status-returning traps must preserve real error",
"kernel-object denied reply must remain a correctly formed MIG reply with real RetCode",
"message-filter flags alone provide no filtering; send/receive service-label policy and port rights lifetime are separate"
]
(r/"logs/monterey-filter-backport-callsite-audit.json").write_text(json.dumps(j,indent=2)+"\n")
md="""# Next compatibility phase: syscall and IPC filters

The MAC callback bridge is implemented and diagnostically tested; it does not provide these backends. The pinned donor still cannot load. Exact source-callsite inventory is in monterey-filter-backport-callsite-audit.json.

Current source has only the UNIX mask setter/size API; MACH/KOBJ counts, callback registration and index mapping do not exist. Reference implementations span bsd/kern/kern_proc.c, osfmk/kern/task.c, osfmk/i386/bsd_i386.c, osfmk/kern/ipc_kobject.c and osfmk/ipc/mach_msg.c. The three masks are different decision paths. Message service labels are a further lifetime problem, not equivalent to the kobject index.

Implementation gates:

1. Pin the exact callback descriptor and all donor registrations, including whether UNIX callback is NULL, all365 ID/index pairs, duplicates/unknown native IDs and ownership of profile masks.
2. Add separate private legacy-compatible task state, with explicit initialization, fork/exec transfer and lifetime rules. Preserve all existing struct offsets and old UNIX behavior. The mask length parameter counts operations; actual bitmap storage is rounded bits.
3. Publish callback registration transactionally. Validate category/index/count bounds and reject unimplemented paths. Do not add counts as standalone success indicators.
4. Add actual Mach trap decisions for both dispatch variants, preserving argument marshaling and NULL vs status denial returns. Add actual MIG kobject mapping/decision/reply handling without replacing the legacy table ABI.
5. Implement independent message send/receive/service-label ownership using exact reference callback version. Port right creation/copy/move/destruction and callback retains/releases require native stress.
6. Native diagnostic policy must deny real operations before side effects and allow working operations; verify default behavior, fast-allow bits, explicit evaluation bits, invalid categories/lengths/indices, duplicate callback registration, fork/exec inheritance and cleanup. Rerun legacy UNIX/Catalina and existing82 checks.

Reference registration currently can publish the Mach callback before discovering a duplicate kobject callback. Avoid that partial-publication bug in the backport. Reference mask pointers are borrowed; copying them without proving immutability could leave a stale fast-allow bit after a policy update. Preserve owner-managed lifetime or add a correctly synchronized stronger ownership model.

Read-only planning evidence only. No backend symbols or category counts were added by this audit.
"""
(r/"logs/monterey-filter-backport-design.md").write_text(md)
print("Saved exact current/reference enforcement callsites and concrete backend gates.")
