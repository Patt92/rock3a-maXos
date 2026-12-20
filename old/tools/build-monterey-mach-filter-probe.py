from pathlib import Path
import json,os,subprocess,hashlib
r=Path("/mnt/build/ravynOS");w=r/"build/mac-v80-probe";w.mkdir(exist_ok=True)
s=r/"tools/mac-v80-probe.c";b=w/"mac-v80-probe"
base=json.loads((r/"logs/iopol-lowspace-probe-v2-build.json").read_text())
cmd=[str(s) if p==str(r/"tools/iopol-lowspace-probe.c") else str(b) if p==str(r/"build/iopol-lowspace-probe-v2/iopol-probe") else p for p in base["command"]]
cmd += ["-fno-omit-frame-pointer","-fno-optimize-sibling-calls"]
env=os.environ.copy();env["LD_LIBRARY_PATH"]=str(r/"build/host/lib")+":"+str(r/"build/Toolchains/Default.xctoolchain/usr/lib")
p=subprocess.run(cmd,env=env,capture_output=True,text=True)
j={"command":cmd,"exit_code":p.returncode,"stdout":p.stdout,"stderr":p.stderr,"source_sha256":hashlib.sha256(s.read_bytes()).hexdigest(),"runtime":"UNTESTED"}
if p.returncode==0:j["binary_sha256"]=hashlib.sha256(b.read_bytes()).hexdigest()
(r/"logs/mac-v80-probe-build.json").write_text(json.dumps(j,indent=2)+"\n")
print(json.dumps(j,indent=2));raise SystemExit(p.returncode)
