from pathlib import Path
import re,json,hashlib,subprocess,py_compile
r=Path("/mnt/build/ravynOS");x=r/"src/ravynos/Kernel/xnu";b=r/"build/monterey-mac-v80-telemetry-before";hashfile=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
report=json.loads((r/"logs/monterey-mac-v80-telemetry-source.json").read_text());parts=[]
for f in report["files"]:
 q=subprocess.run(["diff","-u","--label","a/"+f,"--label","b/"+f,str(b/f),str(x/f)],capture_output=True,text=True);assert q.returncode==1,(f,q.returncode);parts.append(q.stdout)
(r/"patches/monterey-mac-v80-telemetry.patch").write_text("".join(parts))
probe=r/"src/ravynos/Kernel/Extensions/RavynMacPolicyProbe/RavynMacPolicyProbe.cpp"
q=subprocess.run(["diff","-u","--label","a/Kernel/Extensions/RavynMacPolicyProbe/RavynMacPolicyProbe.cpp","--label","b/Kernel/Extensions/RavynMacPolicyProbe/RavynMacPolicyProbe.cpp",str(r/"build/mac-v80-probe-operations-baseline/RavynMacPolicyProbe.cpp"),str(probe)],capture_output=True,text=True);assert q.returncode==1
(r/"patches/monterey-mac-v80-telemetry-probe.patch").write_text(q.stdout)
q=subprocess.run(["diff","-u","--label","a/tools/prelink-drivers.py","--label","b/tools/prelink-drivers.py",str(r/"build/prelink-drivers-before-mac-v80-telemetry.py"),str(r/"tools/prelink-drivers.py")],capture_output=True,text=True);assert q.returncode==1
(r/"patches/monterey-mac-v80-telemetry-prelink.patch").write_text(q.stdout)
for label,p in [("kext",probe),("user",r/"tools/mac-v80-probe.c")]:
 (r/f"tools/write-mac-v80-telemetry-{label}-probe.py").write_text("from pathlib import Path\np=Path("+repr(str(p))+")\np.write_bytes("+repr(p.read_bytes())+")\n")
# Full population is typed, but whole donor initialization is still untested.
audit=json.loads((r/"logs/monterey-mac-v80-operations-prototype-audit.json").read_text())
assert audit["donor_not_admitted"][0]["slot"]==200
s=(x/"security/mac_policy_v80.h").read_text();ref=(r/"src/apple-xnu-8020.140.41-reference/security/mac_policy.h").read_text()
def canon(s):
 s=re.sub(r"/\*.*?\*/","",s,flags=re.S)
 return " ".join(re.search(r"typedef void mpo_thread_telemetry_t\([^;]*;",s,re.S)[0].split())
assert canon(s)==canon(ref)
audit.update({"new_reference_prototypes_equal":9,"donor_admitted_callbacks":149,"donor_not_admitted":[],"typed_new":10,"rejected_nonzero_slots":63,"full_donor_loaded":False,"native_tested":"36 diagnostic MAC cases including real3/203-frame telemetry; not exact donor policy initialization/profile validation"})
(r/"logs/monterey-mac-v80-telemetry-prototype-audit.json").write_text(json.dumps(audit,indent=2)+"\n")
boot=r/"logs/monterey-mac-v80-telemetry-boot.txt";s=boot.read_text()
for marker in ["MACV80_RESULT checks=36 failures=0","TASKREAD_RESULT checks=25 failures=0","PROCINFO_RESULT checks=12 failures=0","IOPOL_RESULT checks=9 failures=0","CPU halted","TELEMETRY error=0 length=708 valid=1 frames=3","TELEMETRY error=0 length=2308 valid=1 frames=203"]:
 assert marker in s,marker
j={"kernel_sha256":hashfile(r/"logs/kernel-monterey-mac-v80-telemetry.bin"),"efi_sha256":hashfile(r/"images/services-monterey-mac-v80-telemetry.vmdk"),"utility_sha256":hashfile(r/"images/monterey-mac-v80-telemetry-utils.vmdk"),"boot_log":str(boot),"boot_log_sha256":hashfile(boot),"native_mac_checks":36,"native_regression_checks":46,"failures":0,"telemetry_records":[{"bytes":708,"user_frames":3},{"bytes":2308,"user_frames":203}],"telemetry_record_validation":["matching MACF flag, record magics and packed headers","current process PID and uniqueid","thread record has positive user frames and no kernel frames","optional dispatch field accounted","frame extent equals full record length","each frame nonzero and in x86_64 user address range"],"halt":"clean HFS unmount and CPU halted","full_modern_sandbox_loaded":False,"source_sha256":{f:hashfile(x/f) for f in report["files"]},"limitations":["Native lazy-init allocation failure and stack-overflow callback not injected;15 extracted-source modeled state tests cover failure/free/unlock paths","No concurrent unload or sampling stress acceptance","Stack walk grows by128 entries up to1280, then reports EOVERFLOW instead of partial record","Quota/copy/IOKit allowed diagnostic boundaries still reach preexisting unsupported implementations","Other modern filter/allocator/IOKit dependencies remain incomplete"]}
(r/"logs/monterey-mac-v80-telemetry-runtime.json").write_text(json.dumps(j,indent=2)+"\n")
report.update({"native_tested":True,"source_sha256":j["source_sha256"]});(r/"logs/monterey-mac-v80-telemetry-source.json").write_text(json.dumps(report,indent=2)+"\n")
for name in ["prepare-mac-v80-telemetry.py","extend-mac-v80-telemetry-probe.py","finish-mac-v80-telemetry-probe.py","build-mac-v80-telemetry-probe.py","test-mac-v80-telemetry-layout.py","test-mac-v80-telemetry-arguments.py","test-mac-v80-telemetry-state.py","write-mac-v80-telemetry-kext-probe.py","write-mac-v80-telemetry-user-probe.py"]:
 py_compile.compile(str(r/"tools"/name),doraise=True)
print(json.dumps({k:v for k,v in j.items() if k not in ["limitations","source_sha256","telemetry_record_validation"]},indent=2))
