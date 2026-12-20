from pathlib import Path
import json,shutil
r=Path("/mnt/build/ravynOS")
note="""
### 2026-10-21 — Real Mach-trap and kernel-object filtering; native104 checks pass

Implemented actual MACH/KOBJ syscall-filter categories with operation-count mask lengths, policy-owned borrowed mask pointers, acquire/release publication and private appended task fields. Existing legacy offsets remain intact. Fork and exec copy pointers; explicit NULL initialization prevents stray inherited state. Callback registration validates the complete request before immutable-pair publication under a dedicated mutex; duplicate requests cannot partly install another callback. Unsupported nonNULL UNIX callback requests reject ENOTSUP; exact donor has NULL there. Existing UNIX MAC path retained.

Native Mach dispatch checks run after argument munging and before handlers in both32/64 paths. Denial returns status or NULL for the six native port-return traps. Native MIG dispatch uses real message-ID hash entries and bounded indices; absent IDs return ENOENT. Configured masks fail closed for unmapped legacy MIG routines, a conservative difference from the reference. Existing MIG reply construction/disposal preserved; denied handlers not called. Count is actual359 native MIG routines plus pinned32 extension reserve=391, not a fabricated365.

Stock VMware native probe passes58 MAC/filter checks plus25 task-read+12 procinfo+9 low-space regressions=104, zero failures. Setup20 checks include transactional duplicate rollback and invalid masks/indices. Actual denied semaphore_signal returns8 and leaves semaphore unsignalled; allowed signal returns0 and timedwait consumes it. Denied host_self returnsNULL; allowed/fast-allow returns genuine port. Fork AND exec child retain deny mask. Genuine host_info message200 at diagnostic index7 returns8 with untouched output on denial and genuine host data on allow/fast-allow. Missing mapping denies; clearing restores native default. Six Mach and two KOBJ callback evaluations observed. Native clean HFS unmount/done/CPU halted; saved VMX/NVRAM/vmware.log then stopped only exact halted VM. Current vmrun list shows preserved Catalina running; AuraDE was already absent from running list, not stopped by this checkpoint.

EFI images/services-monterey-mach-filter.vmdk SHA25688b43769202c702050c5fed677d473fdd52ee37a625cdd34205f4856d71836aa; utility SHA25608a4227252047f157624966a638bc78f99617e7354beb25781d52ccb63259a9f; kernel SHA25679a31a77454712cb14488639c86f61276cf8684c10d55b1eea34a37de2df49f5. Runtime logs/monterey-mach-filter-runtime.json and boot.txt. Previous telemetry artifacts retained. Patches/monterey-mach-filter.patch and -probe.patch save exact source/prelink deltas; build/monterey-mach-filter-before snapshots11 kernel files and mac-v80-probe-telemetry-baseline preserves old probe.

Actual extracted14 backend functions pass225 host cases under UBSan, including lengths/categories, NULL clears, bounds, missing callbacks fail-closed, borrowed pointer mutation, pointer inheritance, collision lookup, all128 trap classifications and40 eight-thread registration races. Host locks/task/MIG structures are modeled: not native concurrency/unload, 32-bit dispatch or corpse transfer acceptance. Native mask storage comes from permanently resident diagnostic kext; actual policy lifetime still must match exact donor. Diagnostic globally registers callbacks until reboot and MUST be omitted from real donor candidate to avoid duplicate registration panic.

Exact selected-input inventory43 executables now defines17 of32 formerly kernel-only-missing imports;15 still absent. See logs/monterey-mach-filter-sandbox-provider-matrix.json. No modern Sandbox linked/loaded, no profile bypass and no notifyd fix claimed. Donor read-only audit recovered exact32-byte callback descriptor and365 unique increasing ID/index pairs, donor SHA2561a8465056f12799d6de02a5f42836d62411e4bf9edcfc654799fa5a45184f2c1. Direct mask paths show construction/copy/AND before publication; lifetime remains policy-owned, not a stale snapshot. See logs/monterey-donor-filter-audit-v1.json/.md; full REA evidence separate.

Next native audit maps all365 exact donor IDs after filter tests with masks cleared, recording real absent routines. Remaining real message-filter/proc flags, typed/data/RO allocators, IOUserClient filter lifecycle, object ABI and exact v80 binding precede modern Sandbox initialization and unchanged182-op allow/deny profiles. Catalina backward boot/SMP reliability, Monterey services/desktop/apps, packaging and final alternative-DE coexistence remain incomplete.
"""
with (r/"NOTES.md").open("a") as f:f.write(note)
p=r/"PLAN.md";s=p.read_text().replace("The latest tested diagnostic candidate is images/services-monterey-mac-v80-telemetry.vmdk (SHA2565d89f8c4c0ea0a13fc765768a865d0ac57ba18da838abacd406feac994519fa2)","The latest tested diagnostic candidate is images/services-monterey-mach-filter.vmdk (SHA25688b43769202c702050c5fed677d473fdd52ee37a625cdd34205f4856d71836aa)")
s=s.replace("Exact selected-input inventory defines15 of32 earlier missing imports;17 remain absent. Implement actual syscall/Mach/kobject filter categories, state ownership/enforcement, RO/typed/data allocators and IOUserClient method/trap filter lifetimes, then verified exact-module registration binding.","Actual MACH/KOBJ registration, mask publication/inheritance, trap status/port denial and MIG pre-handler decisions now pass58 MAC/filter+46 native regressions;225 extracted-source host cases pass under UBSan. Exact selected-input inventory defines17 of32 earlier missing imports;15 remain absent. Full365 donor-ID native coverage remains next; configured unmapped native MIG calls fail closed. Implement remaining IPC message filters/proc state, RO/typed/data allocators and IOUserClient method/trap filter lifetimes, then verified exact-module registration binding.")
s=s.replace("See logs/monterey-mac-v80-telemetry-runtime.json, logs/monterey-mac-v80-telemetry-sandbox-provider-matrix.json","See logs/monterey-mach-filter-runtime.json, logs/monterey-mach-filter-sandbox-provider-matrix.json")
p.write_text(s)
b=r/"build/monterey-mach-filter-native-baseline";b.mkdir()
for p in [r/"src/ravynos/Kernel/Extensions/RavynMacPolicyProbe/RavynMacPolicyProbe.cpp",r/"tools/mac-v80-probe.c",r/"build/mac-v80-probe/mac-v80-probe"]:shutil.copy2(p,b/p.name)
pairs=json.loads((r/"logs/monterey-donor-filter-audit-v1.json").read_text())["index_table"]["pairs"]
p=r/"src/ravynos/Kernel/Extensions/RavynMacPolicyProbe/RavynMacPolicyProbe.cpp";s=p.read_text()
table="static const int donor_filter_ids[365]={"+",".join(str(v["message_id"]) for v in pairs)+"};\n"
assert len(pairs)==365 and all(v["index"]==i for i,v in enumerate(pairs))
s=s.replace("static int filter_command(",table+"static int filter_command(")
needle=" if(callnum==741){mach_filter_mask[29>>3]|=1U<<(29&7);return 0;}"
assert needle in s
extra=r'''
 if(callnum==742){
  int mapped=0,missing=0,unexpected=0;
  for(int index=0;index<365;index++){
   int error=proc_set_syscall_filter_index(2,donor_filter_ids[index],index);
   mapped+=error==0;missing+=error==ENOENT;unexpected+=error!=0&&error!=ENOENT;
   IOLog("RAVYN-FILTER_DONOR index=%d message=%d rc=%d\n",index,donor_filter_ids[index],error);
  }
  int result[4]={365,mapped,missing,unexpected};
  IOLog("RAVYN-FILTER_DONOR_RESULT entries=%d mapped=%d missing=%d unexpected=%d\n",365,mapped,missing,unexpected);
  return copyout(result,arg,sizeof(result));
 }
'''
s=s.replace(needle,needle+extra).replace("callnum<=741","callnum<=742");p.write_text(s)
p=r/"tools/mac-v80-probe.c";s=p.read_text();needle=' printf("MACV80_RESULT checks=%d failures=%d\\n",checks,failures);return failures?1:0;'
assert needle in s
s=s.replace(needle,r'''
 int donor_mapping[4]={0};rc=filter_cmd(742,donor_mapping);
 opcheck("filter_donor_mapping_audit",rc==0&&donor_mapping[0]==365&&donor_mapping[1]+donor_mapping[2]==365&&donor_mapping[3]==0,rc,errno,&checks,&failures);
 printf("MACV80_OBSERVE donor_mapping entries=%d mapped=%d missing=%d unexpected=%d\n",donor_mapping[0],donor_mapping[1],donor_mapping[2],donor_mapping[3]);
'''+needle);p.write_text(s)
print("Saved checkpoint; appended365-ID native diagnostic.")