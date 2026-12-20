from pathlib import Path
import json,shutil
r=Path("/mnt/build/ravynOS")
s=(r/"logs/monterey-child-logdiag-observer-output.txt").read_text()
before,after=s.split("OBSERVER_CHILD_ONLY_LOGGING_DIAGNOSTIC",1)
report={"source":"monterey-child-logdiag-observer-output.txt","baseline_timeouts":before.count("timeout=1"),"child_only_environment":{"ASL_DISABLE":"1","OS_ACTIVITY_MODE":"disable"},"diagnostic_timeouts":after.count("timeout=1"),"observer_completed":"RAVYN_SERVICE_OBSERVER_END" in s,"result":"No successful launchctl query; these per-child settings did not provide diagnostic access. Cause of diagnostic-child timeout not independently re-symbolized in this run.","system_logging":"unchanged","vm_shutdown":"observer finished; exact experimental VM hard-stopped after preservation; not a native-halt acceptance test","image_check":"qemu-img check exit0"}
(r/"logs/monterey-child-logdiag-runtime.json").write_text(json.dumps(report,indent=2)+"\n")
b=r/"logs/monterey-child-logdiag-v2-utils-build.json";j=json.loads(b.read_text());j["runtime"]="monterey-child-logdiag-runtime.json";b.write_text(json.dumps(j,indent=2)+"\n")
with (r/"NOTES.md").open("a") as f:f.write("""
Child-only logging diagnostic completed: unchanged baseline5/5 queries and diagnostic3/3 queries all hit their5-second limits; observer finished normally. No query access gained. Do not infer these children took the same stack without independently sampling them. Utility runtime copy passes qemu-img check. Preserved exact VMX/NVRAM/vmware.log before stopping only the experimental VM; native halt not tested by this capture. Current experimental VM is off. Report logs/monterey-child-logdiag-runtime.json. Next work follows notifyd's incomplete spawn transition; no logging/environment workaround promoted.
""")
for p in (r/"PLAN.md",r/"NOTES.md"):shutil.copy2(p,Path("/mnt/c/Users/Whoever/Documents/ravynOS")/p.name)
print(json.dumps(report,indent=2))
