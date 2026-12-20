from pathlib import Path
import json,re,subprocess,hashlib,shutil
r=Path("/mnt/build/ravynOS");x=r/"src/ravynos/Kernel/xnu";b=r/"build/monterey-mac-v80-signatures-before"
source=json.loads((r/"logs/monterey-mac-v80-signatures-source.json").read_text())
def canon(text,name):
 text=re.sub(r"/\*.*?\*/","",text,flags=re.S)
 m=re.search(r"typedef\s+([^;{}]*?\b"+name+r"\s*\([^;{}]*?\))\s*;",text,re.S);assert m,name
 return " ".join(m[1].split())
ref=(r/"src/apple-xnu-8020.140.41-reference/security/mac_policy.h").read_text()
new=(x/"security/mac_policy_v80.h").read_text()
for name in source["callbacks"].values():
 typ="mpo_"+name
 assert canon(new,typ+"_v80_t").replace(typ+"_v80_t",typ+"_t")==canon(ref,typ+"_t"),name
audit=json.loads((r/"logs/monterey-mac-v80-prototype-audit.json").read_text())
remaining=[q for q in audit["donor_not_admitted"] if q["slot"] not in {int(k) for k in source["callbacks"]}]
assert len(remaining)==10
report={"exact_reference_prototypes":8,"unchanged_typed_callbacks":254,"changed_typed_callbacks":8,"reject_slots":73,"donor_populated":149,"donor_not_admitted":remaining,"legacy_header_changed_by_stage":False}
assert subprocess.run(["git","-C",str(r/"src/ravynos"),"diff","--exit-code","--","Kernel/xnu/security/mac_policy.h"],capture_output=True).returncode==0
(r/"logs/monterey-mac-v80-signatures-prototype-audit.json").write_text(json.dumps(report,indent=2)+"\n")
parts=[]
for name in source["files"]:
 p=subprocess.run(["diff","-u","--label","a/"+name,"--label","b/"+name,str(b/name),str(x/name)],capture_output=True,text=True);assert p.returncode==1,(name,p.returncode);parts.append(p.stdout)
(r/"patches/monterey-mac-v80-signatures.patch").write_text("".join(parts))
p=r/"src/ravynos/Kernel/Extensions/RavynMacPolicyProbe/RavynMacPolicyProbe.cpp"
q=subprocess.run(["diff","-u","--label","a/Kernel/Extensions/RavynMacPolicyProbe/RavynMacPolicyProbe.cpp","--label","b/Kernel/Extensions/RavynMacPolicyProbe/RavynMacPolicyProbe.cpp",str(r/"build/mac-v80-probe-signals-baseline/RavynMacPolicyProbe.cpp"),str(p)],capture_output=True,text=True);assert q.returncode==1
(r/"patches/monterey-mac-v80-signatures-probe.patch").write_text(q.stdout)
# Save a complete modern probe recipe for the new stage, leaving the initial
# stage's recipe and patches consistent with its accepted historical snapshot.
(r/"tools/write-mac-v80-signatures-probe.py").write_text("from pathlib import Path\np=Path("+repr(str(p))+")\np.write_text("+repr(p.read_text())+")\n")
boot=r/"logs/monterey-mac-v80-signatures-boot.txt";text=boot.read_text()
for marker in ["MACV80_RESULT checks=7 failures=0","TASKREAD_RESULT checks=25 failures=0","PROCINFO_RESULT checks=12 failures=0","IOPOL_RESULT checks=9 failures=0","CPU halted","options=1 error=13"]:
 assert marker in text,marker
j={"kernel_sha256":hashlib.sha256((r/"logs/kernel-monterey-mac-v80-signatures.bin").read_bytes()).hexdigest(),"efi_sha256":hashlib.sha256((r/"images/services-monterey-mac-v80-signatures.vmdk").read_bytes()).hexdigest(),"utility_sha256":hashlib.sha256((r/"images/monterey-mac-v80-signatures-utils.vmdk").read_bytes()).hexdigest(),"boot_log":str(boot),"boot_log_sha256":hashlib.sha256(boot.read_bytes()).hexdigest(),"native_mac_checks":7,"native_regression_checks":46,"failures":0,"halt":"clean HFS unmount and CPU halted","full_modern_sandbox_loaded":False,"scope":"native changed-signature getattrlist allow/deny and dual-ABI signal enforcement; other seven changed arguments host-tested; no native all-callback or concurrency acceptance"}
(r/"logs/monterey-mac-v80-signatures-runtime.json").write_text(json.dumps(j,indent=2)+"\n")
source["files"]={f:hashlib.sha256((x/f).read_bytes()).hexdigest() for f in source["files"]};source["native_tested"]="getattrlist changed signature; seven other changed paths build/host coverage only"
(r/"logs/monterey-mac-v80-signatures-source.json").write_text(json.dumps(source,indent=2)+"\n")
print(json.dumps(j,indent=2));print("Exact donor still has ten non-admitted callbacks.")
