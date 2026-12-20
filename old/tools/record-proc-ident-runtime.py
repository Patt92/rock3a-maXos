from pathlib import Path
import json,re,hashlib,plistlib,struct
r=Path("/mnt/build/ravynOS")
s=(r/"logs/monterey-proc-ident-boot.txt").read_text()
expected={"TASKREAD_RESULT":25,"PROCINFO_RESULT":12,"IOPOL_RESULT":9}
for name,count in expected.items():assert f"{name} checks={count} failures=0" in s
assert "CPU halted" in s and "done" in s
interfaces={}
for bundle,required in [("com.apple.kpi.bsd",["_proc_find_ident"]),("com.apple.kpi.private",["_proc_isinitproc","_proc_is_translated"])]:
 path=r/"build/prelink/pseudo"/(bundle+".kext")/"Contents/MacOS"/bundle
 assert path.exists(),path
 data=path.read_bytes()
 assert all(name.encode()+b"\0" in data for name in required)
 interfaces[bundle]={"names_present":required,"sha256":hashlib.sha256(data).hexdigest()}
j={"image":"images/services-monterey-proc-ident.vmdk","sha256":hashlib.sha256((r/"images/services-monterey-proc-ident.vmdk").read_bytes()).hexdigest(),"kernel":"logs/kernel-monterey-proc-ident.bin","kernel_sha256":hashlib.sha256((r/"logs/kernel-monterey-proc-ident.bin").read_bytes()).hexdigest(),"log":"monterey-proc-ident-boot.txt","native_regression":{"task_read":25,"extended_proc_info":12,"iopol":9,"failures":0,"clean_native_halt":True},"new_helper_tests":{"host":"monterey-proc-ident-host-tests.json","checks":14,"scope":"extracted exact source function bodies, controlled process/lifetime model, UBSan","native_direct_helper_test":False},"KPI_interfaces":interfaces,"sandbox_named_profile":"still fails; modern driver not loaded","limitations":["Existing native probes validate regression only; they do not directly invoke new proc_find_ident or simulate actual PID-reuse races.","Full modern Sandbox support, callback bridge, enforcement, read-only/typed allocators and filtering remain incomplete.","Current native boot is single-user; no new multiuser or desktop acceptance."]}
(r/"logs/monterey-proc-ident-runtime.json").write_text(json.dumps(j,indent=2)+"\n")
source=r/"logs/monterey-proc-ident-source.json";report=json.loads(source.read_text());report["runtime"]="monterey-proc-ident-runtime.json";report["source_after"]={str(p.relative_to(r/"src/ravynos/Kernel/xnu")):hashlib.sha256(p.read_bytes()).hexdigest() for p in [r/"src/ravynos/Kernel/xnu"/name for name in ("bsd/kern/kern_proc.c","bsd/sys/proc.h","bsd/sys/proc_internal.h","config/BSDKernel.exports","config/Private.exports")]};source.write_text(json.dumps(report,indent=2)+"\n")
for file in ("services-monterey-proc-ident-build.json","services-monterey-proc-ident.json","monterey-proc-ident-regression-utils-build.json"):
 p=r/"logs"/file
 if p.exists():
  q=json.loads(p.read_text());q["runtime"]="monterey-proc-ident-runtime.json";p.write_text(json.dumps(q,indent=2)+"\n")
print(json.dumps(j,indent=2))
