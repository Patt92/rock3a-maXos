from pathlib import Path
import json,hashlib,difflib,shutil,subprocess,sys
r=Path("/mnt/build/ravynOS");x=r/"src/ravynos/Kernel/xnu";b=r/"build/monterey-iokit-allocator-before"
j=json.loads((r/"logs/monterey-iokit-allocator-source.json").read_text());files=j["files"]
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
patch=""
for n in files:patch+="".join(difflib.unified_diff((b/n).read_text().splitlines(True),(x/n).read_text().splitlines(True),fromfile="a/"+n,tofile="b/"+n))
(r/"patches/monterey-iokit-allocator.patch").write_text(patch)
before=r/"build/monterey-iokit-allocator-probe-before";patch=""
for old,new,n in [(before/"RavynMacPolicyProbe.cpp",r/"src/ravynos/Kernel/Extensions/RavynMacPolicyProbe/RavynMacPolicyProbe.cpp","Kernel/Extensions/RavynMacPolicyProbe/RavynMacPolicyProbe.cpp"),(before/"mac-v80-probe.c",r/"tools/mac-v80-probe.c","tools/mac-v80-probe.c"),(before/"prelink-drivers.py",r/"tools/prelink-drivers.py","tools/prelink-drivers.py")]:
 patch+="".join(difflib.unified_diff(old.read_text().splitlines(True),new.read_text().splitlines(True),fromfile="a/"+n,tofile="b/"+n))
(r/"patches/monterey-iokit-allocator-probe.patch").write_text(patch)
log=r/"logs/monterey-iokit-allocator-boot.txt";s=log.read_text();assert all(v in s for v in ["RAVYN-ALLOCATOR_RESULT checks=612 failures=0 fixed=66 variable=17","MACV80_RESULT checks=60 failures=0","TASKREAD_RESULT checks=25 failures=0","PROCINFO_RESULT checks=12 failures=0","IOPOL_RESULT checks=9 failures=0","hfs: unmount initiated","CPU halted"]);assert "RAVYN-ALLOCATOR_FAIL" not in s
report={"kernel_sha256":sha(r/"logs/kernel-monterey-iokit-allocator.bin"),"efi_sha256":sha(r/"images/services-monterey-iokit-allocator.vmdk"),"utility_sha256":sha(r/"images/monterey-iokit-allocator-utils.vmdk"),"boot_log":str(log),"boot_log_sha256":sha(log),"native_allocator_checks":612,"native_mac_checks":60,"native_regression_checks":46,"failures":0,"fixed_descriptor_shapes":66,"variable_descriptor_shapes":17,"host_checks":1105,"host_sanitizer":"UBSan","source_sha256":{n:sha(x/n) for n in files},"halt":"native clean HFS unmount and CPU halted; exact VM stopped after saved VMX/NVRAM/vmware.log","full_modern_sandbox_loaded":False,"limitations":["Only unprocessed external type descriptors implemented; modern processed zone/heap descriptors reject explicitly","Diagnostic reproduces all83 raw descriptor scalar/type metadata, not actual modern donor load/relocation/scan","Data heap separate zones and physical-memory-sized permanent VA submap, no pointer-heap fallback; no modern allocator hardening parity claimed","Native OOM and malformed-free panic paths not injected; modeled host tests cover those","Native allocator concurrency and long-running accounting/leak stress untested","Remaining RO/message/IOUserClient backends, object ABI and Catalina backward regression pending"]}
(r/"logs/monterey-iokit-allocator-runtime.json").write_text(json.dumps(report,indent=2)+"\n")
# Reproduce all kernel edits from exact pre-stage files in an isolated copy.
w=r/"build/monterey-iokit-allocator-recipe-replay";w.mkdir()
for n in files:
 p=w/"src/ravynos/Kernel/xnu"/n;p.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(b/n,p)
(w/"logs").mkdir();(w/"build").mkdir()
src=(r/"tools/prepare-monterey-iokit-allocator.py").read_text().replace('r=Path("/mnt/build/ravynOS")','r=Path('+repr(str(w))+')',1)
p=w/"prepare.py";p.write_text(src);t=subprocess.run([sys.executable,str(p)],capture_output=True,text=True)
checks=[{"file":n,"matches_tested_source":sha(w/"src/ravynos/Kernel/xnu"/n)==sha(x/n)} for n in files] if t.returncode==0 else []
replay={"exit":t.returncode,"stdout":t.stdout,"stderr":t.stderr,"files":checks,"all_match":bool(checks) and all(v["matches_tested_source"] for v in checks)}
(r/"logs/monterey-iokit-allocator-recipe-replay.json").write_text(json.dumps(replay,indent=2)+"\n")
print(json.dumps({k:v for k,v in report.items() if k!="source_sha256"},indent=2));print("Recipe replay:",json.dumps(replay));assert replay["all_match"]