from pathlib import Path
import json,hashlib,difflib,re
r=Path("/mnt/build/ravynOS"); x=r/"src/ravynos/Kernel/xnu"; b=r/"build/monterey-mach-filter-before"
j=json.loads((r/"logs/monterey-mach-filter-source.json").read_text())
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
patch=""
for name in j["files"]:
 old=b/name; new=x/name
 patch+="".join(difflib.unified_diff(old.read_text().splitlines(True),new.read_text().splitlines(True),fromfile="a/"+name,tofile="b/"+name))
(r/"patches/monterey-mach-filter.patch").write_text(patch)
probe=r/"src/ravynos/Kernel/Extensions/RavynMacPolicyProbe/RavynMacPolicyProbe.cpp"
patch=""
for old,new,name in [(r/"build/mac-v80-probe-telemetry-baseline/RavynMacPolicyProbe.cpp",probe,"Kernel/Extensions/RavynMacPolicyProbe/RavynMacPolicyProbe.cpp"),(r/"build/mac-v80-probe-telemetry-baseline/mac-v80-probe.c",r/"tools/mac-v80-probe.c","tools/mac-v80-probe.c"),(r/"build/prelink-drivers-before-monterey-mach-filter.py",r/"tools/prelink-drivers.py","tools/prelink-drivers.py")]:
 patch+="".join(difflib.unified_diff(old.read_text().splitlines(True),new.read_text().splitlines(True),fromfile="a/"+name,tofile="b/"+name))
(r/"patches/monterey-mach-filter-probe.patch").write_text(patch)
log=r/"logs/monterey-mach-filter-boot.txt";s=log.read_text()
assert "MACV80_RESULT checks=58 failures=0" in s
assert all(t in s for t in ["TASKREAD_RESULT checks=25 failures=0","PROCINFO_RESULT checks=12 failures=0","IOPOL_RESULT checks=9 failures=0","CPU halted","hfs: unmount initiated"])
assert not re.search(r"MACV80_TEST .*pass=0",s)
report={"kernel_sha256":sha(r/"logs/kernel-monterey-mach-filter.bin"),"efi_sha256":sha(r/"images/services-monterey-mach-filter.vmdk"),"utility_sha256":sha(r/"images/monterey-mach-filter-utils.vmdk"),"boot_log":str(log),"boot_log_sha256":sha(log),"native_mac_checks":58,"native_regression_checks":46,"failures":0,"registration_checks":20,"mach_count":128,"kobj_count":391,"mach_callback_evaluations":6,"kobj_callback_evaluations":2,"halt":"native clean HFS unmount and CPU halted; exact halted VM stopped after state capture","full_modern_sandbox_loaded":False,"source_sha256":{name:sha(x/name) for name in j["files"]},"limitations":["Diagnostic callbacks remain registered until reboot; actual modern donor must use a separate candidate without this kext","Native concurrency/unload, 32-bit entry and corpse transfer not exercised","KOBJ routines absent from donor mapping fail closed with configured mask; stricter than reference","Masks borrowed from policy-owned lifetime, no retention or snapshot copy","Catalina backward boot pending","Actual donor ID-table coverage and remaining allocators/IOKit/message-filter dependencies incomplete"]}
(r/"logs/monterey-mach-filter-runtime.json").write_text(json.dumps(report,indent=2)+"\n")
print(json.dumps({k:v for k,v in report.items() if k!="source_sha256"},indent=2))