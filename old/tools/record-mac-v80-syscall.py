from pathlib import Path
import subprocess,json,re,hashlib,shutil
r=Path("/mnt/build/ravynOS");x=r/"src/ravynos/Kernel/xnu";b=r/"build/monterey-mac-v80-syscall-before"
files=["security/mac_policy_v80.h","security/mac_internal.h","security/mac_base.c"]
parts=[]
for name in files:
 q=subprocess.run(["diff","-u","--label","a/"+name,"--label","b/"+name,str(b/name),str(x/name)],capture_output=True,text=True);assert q.returncode==1;parts.append(q.stdout)
(r/"patches/monterey-mac-v80-syscall.patch").write_text("".join(parts))
probe=r/"src/ravynos/Kernel/Extensions/RavynMacPolicyProbe/RavynMacPolicyProbe.cpp"
q=subprocess.run(["diff","-u","--label","a/Kernel/Extensions/RavynMacPolicyProbe/RavynMacPolicyProbe.cpp","--label","b/Kernel/Extensions/RavynMacPolicyProbe/RavynMacPolicyProbe.cpp",str(r/"build/mac-v80-probe-getattr-baseline/RavynMacPolicyProbe.cpp"),str(probe)],capture_output=True,text=True);assert q.returncode==1
(r/"patches/monterey-mac-v80-syscall-probe.patch").write_text(q.stdout)
(r/"tools/write-mac-v80-syscall-probe.py").write_text("from pathlib import Path\np=Path("+repr(str(probe))+")\np.write_text("+repr(probe.read_text())+")\n")
old=json.loads((r/"logs/monterey-mac-v80-signatures-prototype-audit.json").read_text())
remaining=[q for q in old["donor_not_admitted"] if q["slot"]!=113];assert len(remaining)==9
def canon(text,name):
 text=re.sub(r"/\*.*?\*/","",text,flags=re.S)
 m=re.search(r"typedef\s+([^;{}]*?\b"+name+r"\s*\([^;{}]*?\))\s*;",text,re.S);assert m
 return " ".join(m[1].split())
ref=(r/"src/apple-xnu-8020.140.41-reference/security/mac_policy.h").read_text()
assert canon((x/"security/mac_policy_v80.h").read_text(),"mpo_proc_check_syscall_mac_t")==canon(ref,"mpo_proc_check_syscall_mac_t")
assert subprocess.run(["git","-C",str(r/"src/ravynos"),"diff","--exit-code","--","Kernel/xnu/security/mac_policy.h"],capture_output=True).returncode==0
old.update({"typed_new_callbacks":1,"reject_slots":72,"donor_not_admitted":remaining,"new_callback_prototype_equal":True})
(r/"logs/monterey-mac-v80-syscall-prototype-audit.json").write_text(json.dumps(old,indent=2)+"\n")
boot=r/"logs/monterey-mac-v80-syscall-boot.txt";text=boot.read_text()
for marker in ["MACV80_RESULT checks=12 failures=0","TASKREAD_RESULT checks=25 failures=0","PROCINFO_RESULT checks=12 failures=0","IOPOL_RESULT checks=9 failures=0","CPU halted","mac_syscall_denied_no_side_effect rc=0 errno=0 effects=0 pass=1","mac_syscall_allow_effect rc=0 errno=0 effects=1 pass=1","RAVYN-MACV80_REGISTER reject=45 expected=45 unchanged=1 legacy=0 modern=0 initialized=2 original_ops_retained=1"]:
 assert marker in text,marker
assert "RAVYN-MACV80_SYSCALL_HANDLER call=701" not in text
hashfile=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
j={"kernel_sha256":hashfile(r/"logs/kernel-monterey-mac-v80-syscall.bin"),"efi_sha256":hashfile(r/"images/services-monterey-mac-v80-syscall.vmdk"),"utility_sha256":hashfile(r/"images/monterey-mac-v80-syscall-utils.vmdk"),"boot_log":str(boot),"boot_log_sha256":hashfile(boot),"native_mac_checks":12,"native_regression_checks":46,"failures":0,"halt":"clean HFS unmount and CPU halted","full_modern_sandbox_loaded":False,"remaining_donor_callbacks":remaining,"source_sha256":{name:hashfile(x/name) for name in files},"probe_sha256":hashfile(probe),"scope":"native signals/getattrlist plus modern policy-syscall authorization before target lookup; denied handler has no counter or copyout effect; allowed handler changes real counter. Other seven changed signatures have host/build coverage only; no concurrent unload stress."}
(r/"logs/monterey-mac-v80-syscall-runtime.json").write_text(json.dumps(j,indent=2)+"\n")
print(json.dumps({k:v for k,v in j.items() if k not in ["remaining_donor_callbacks","source_sha256"]},indent=2))
# Pinned source evidence for the next operations; read-only paths/line numbers.
refroot=r/"src/apple-xnu-8020.140.41-reference";locs={}
for q in remaining:
 name=q["R_name"];bare=name.removeprefix("mpo_")
 hits=[]
 for folder in ["security","bsd","osfmk","iokit"]:
  z=subprocess.run(["rg","-n","--glob","*.[ch]","--glob","*.cpp","--glob","*.h",bare,str(refroot/folder)],capture_output=True,text=True)
  hits.extend(z.stdout.splitlines()[:24])
 locs[name]=hits
(r/"logs/monterey-mac-v80-remaining-callsite-audit.json").write_text(json.dumps(locs,indent=2)+"\n")
print("Saved nine remaining callback reference-callsite inventories.")
