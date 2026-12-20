from pathlib import Path
import json,re,hashlib,difflib
r=Path("/mnt/build/ravynOS");p=r/"logs/monterey-donor-map-boot.txt";s=p.read_text()
assert "MACV80_RESULT checks=59 failures=0" in s and "CPU halted" in s
pairs=json.loads((r/"logs/monterey-donor-filter-audit-v1.json").read_text())["index_table"]["pairs"]
rows=[dict(index=int(a),message_id=int(b),return_code=int(c)) for a,b,c in re.findall(r"RAVYN-FILTER_DONOR index=(\d+) message=(\d+) rc=(\d+)",s)]
assert len(rows)==365 and all(v["index"]==i and v["message_id"]==pairs[i]["message_id"] for i,v in enumerate(rows))
assert sum(v["return_code"]==0 for v in rows)==349 and sum(v["return_code"]==2 for v in rows)==16
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
report={"donor_sha256":"1a8465056f12799d6de02a5f42836d62411e4bf9edcfc654799fa5a45184f2c1","kernel_sha256":sha(r/"logs/kernel-monterey-mach-filter.bin"),"efi_sha256":sha(r/"images/services-monterey-donor-map.vmdk"),"utility_sha256":sha(r/"images/monterey-donor-map-utils.vmdk"),"native_entries":365,"mapped_to_real_handlers":349,"absent_native_handlers":16,"unexpected_errors":0,"native_mac_checks":59,"native_regression_checks":46,"failures":0,"rows":rows,"boot_log":str(p),"boot_log_sha256":sha(p),"halt":"native clean HFS unmount and CPU halted; exact VM stopped after state capture","limitations":["Only registration coverage; not execution/ABI acceptance of every MIG operation","Diagnostic maps after masks cleared; actual donor must use its own callbacks in separate candidate","Missing message handlers remain absent and return ENOENT; donor itself ignores these individual results","Full modern Sandbox still not loaded"]}
(r/"logs/monterey-donor-map-runtime.json").write_text(json.dumps(report,indent=2)+"\n")
baseline=r/"build/monterey-mach-filter-native-baseline";patch=""
for old,new,name in [(baseline/"RavynMacPolicyProbe.cpp",r/"src/ravynos/Kernel/Extensions/RavynMacPolicyProbe/RavynMacPolicyProbe.cpp","Kernel/Extensions/RavynMacPolicyProbe/RavynMacPolicyProbe.cpp"),(baseline/"mac-v80-probe.c",r/"tools/mac-v80-probe.c","tools/mac-v80-probe.c")]:
 patch+="".join(difflib.unified_diff(old.read_text().splitlines(True),new.read_text().splitlines(True),fromfile="a/"+name,tofile="b/"+name))
(r/"patches/monterey-donor-map-probe.patch").write_text(patch)
print(json.dumps({k:v for k,v in report.items() if k!="rows"},indent=2))
print("missing:",[v["message_id"] for v in rows if v["return_code"]])
for fname in ["osfmk/kern/zalloc.c","osfmk/kern/zalloc.h","osfmk/kern/kalloc.h"]:
 p=r/"src/apple-xnu-8020.140.41-reference"/fname;lines=p.read_text().splitlines()
 matches=[i for i,v in enumerate(lines) if (fname.endswith("zalloc.c") and any(v.startswith(t) for t in ["zalloc_ro_mut(","zalloc_ro_mut_atomic(","zone_require_ro(","zone_create_ro("])) or (fname.endswith("zalloc.h") and any(v.startswith(t) for t in ["zalloc_ro(","zfree_ro(","zone_create_ro("])) or (fname.endswith("kalloc.h") and any(t in v for t in ["struct kalloc_type_view {","struct kalloc_type_var_view {","kalloc_type_get_size("]))]
 for i in matches:print(fname,i+1,"\n".join(lines[max(0,i-5):i+45]))