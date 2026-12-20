from pathlib import Path
import json,hashlib,subprocess,shutil,py_compile,re
r=Path("/mnt/build/ravynOS");x=r/"src/ravynos/Kernel/xnu";hashfile=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
boot=r/"logs/monterey-mac-v80-operations-v2-boot.txt";s=boot.read_text()
for marker in ["MACV80_RESULT checks=32 failures=0","TASKREAD_RESULT checks=25 failures=0","PROCINFO_RESULT checks=12 failures=0","IOPOL_RESULT checks=9 failures=0","CPU halted","task_expose_deny_filters_own_task rc=0 errno=0 pass=1","COPYFILE target_present=1 mode=600 flags=1 error=13","GET_TASK flavor=1 identity_valid=1 error=13"]:
 assert marker in s,marker
audit=json.loads((r/"logs/monterey-mac-v80-operations-prototype-audit.json").read_text());audit["native_tested"]="all eight newly admitted callbacks; boundary allow may reach existing filesystem/user-client unsupported result"
(r/"logs/monterey-mac-v80-operations-prototype-audit.json").write_text(json.dumps(audit,indent=2)+"\n")
j={"kernel_sha256":hashfile(r/"logs/kernel-monterey-mac-v80-operations-v2.bin"),"efi_sha256":hashfile(r/"images/services-monterey-mac-v80-operations-v2.vmdk"),"utility_sha256":hashfile(r/"images/monterey-mac-v80-operations-v2-utils.vmdk"),"boot_log":str(boot),"boot_log_sha256":hashfile(boot),"native_mac_checks":32,"native_regression_checks":46,"failures":0,"halt":"clean HFS unmount and CPU halted","full_modern_sandbox_loaded":False,"remaining_donor_callbacks":audit["donor_not_admitted"],"limitations":["Allow quota query reaches HFS EOPNOTSUPP45; no quota support claim","Allow kernel copyfile reaches FAT EOPNOTSUPP45; libc fallback copy unaffected","Allow diagnostic IOKit service open reaches unsupported user-client type; no client implementation claim","Allowed unknown NECP and memory-control actions reach EINVAL; no full action semantics claim","Existing conservative legacy CONTROL authorization is retained for READ","No native unload/concurrency race acceptance","Full donor still rejected; telemetry/filter/allocator/IOKit method dependencies incomplete"],"native_side_effect_proofs":["Denied copy keeps both existing file contents","Denied quota does not copy out","Denied NECP ADD precedes bad-buffer copyin","READ denied while CONTROL allowed, real identity uniqueid/pid/version validated","Denied expose removes own process from actual processor_set_tasks output","Policy syscall denial leaves atomic counter unchanged"]}
(r/"logs/monterey-mac-v80-operations-runtime.json").write_text(json.dumps(j,indent=2)+"\n")
probe=r/"src/ravynos/Kernel/Extensions/RavynMacPolicyProbe"
parts=[]
for f in ["RavynMacPolicyProbe.cpp","Info.plist"]:
 q=subprocess.run(["diff","-u","--label","a/Kernel/Extensions/RavynMacPolicyProbe/"+f,"--label","b/Kernel/Extensions/RavynMacPolicyProbe/"+f,str(r/"build/mac-v80-probe-syscall-baseline"/f),str(probe/f)],capture_output=True,text=True);assert q.returncode==1;parts.append(q.stdout)
(r/"patches/monterey-mac-v80-operations-probe.patch").write_text("".join(parts))
assert (r/"tools/prelink-drivers.py").read_bytes()==(r/"build/prelink-drivers-before-mac-v80-operations.py").read_bytes()
# Ensure every saved stage script parses, including embedded patch source.
for name in ["prepare-mac-v80-vfs.py","prepare-mac-v80-operations.py","prepare-mac-v80-taskflavor.py","test-mac-v80-operations-layout.py","test-mac-v80-operations-arguments.py","build-mac-v80-operations-probe.py","prepare-mac-v80-operations-prelink.py","write-mac-v80-operations-kext-probe.py","write-mac-v80-operations-user-probe.py"]:
 py_compile.compile(str(r/"tools"/name),doraise=True)
s=(r/"tools/prepare-mac-v80-operations.py").read_text()
for m in re.finditer(r"^exec\((.*)\)$",s,re.M):
 import ast
 compile(ast.literal_eval(m[1]),"embedded-operation-default-fix","exec")
print(json.dumps({k:v for k,v in j.items() if k not in ["limitations","native_side_effect_proofs","remaining_donor_callbacks"]},indent=2))
