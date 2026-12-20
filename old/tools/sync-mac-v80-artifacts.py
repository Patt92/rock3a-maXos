from pathlib import Path
import json,subprocess,hashlib
r=Path("/mnt/build/ravynOS");x=r/"src/ravynos/Kernel/xnu";b=r/"build/monterey-mac-v80-before"
p=r/"tools/prepare-mac-v80-backport.py";t=p.read_text();lines=t.splitlines()
for i,line in enumerate(lines):
 if line.startswith('p=x/"security/Makefile";'):
  lines[i]='p=x/"security/Makefile";t=p.read_text();needle='+repr("\tmac_policy.h\n")+';assert needle in t;t=t.replace(needle,'+repr("\tmac_policy.h \\\n\tmac_policy_v80.h\n")+',1);p.write_text(t)'
p.write_text("\n".join(lines)+"\n")
p=r/"tools/prepare-mac-v80-probe-kext.py";t=p.read_text()
begin=t.index('(d/"RavynMacPolicyProbe.cpp").write_text(');end=t.index('\ninfo={',begin)
content=(r/"src/ravynos/Kernel/Extensions/RavynMacPolicyProbe/RavynMacPolicyProbe.cpp").read_text()
t=t[:begin]+'(d/"RavynMacPolicyProbe.cpp").write_text(r'+repr(content)+')\n'+t[end:]
# repr produces escaped text, so a raw prefix would retain escapes; remove it.
t=t.replace('.write_text(r'+repr(content)+')','.write_text('+repr(content)+')')
p.write_text(t)
files=["security/mac_internal.h","security/mac_base.c","security/mac_audit.c","security/mac_vfs.c","security/Makefile","config/MACFramework.exports","security/mac_policy_v80.h"]
parts=[]
for name in files:
 q=subprocess.run(["diff","-u","--label","a/"+name,"--label","b/"+name,str(b/name) if (b/name).exists() else "/dev/null",str(x/name)],capture_output=True,text=True);assert q.returncode==1;parts.append(q.stdout)
(r/"patches/monterey-mac-v80-initial.patch").write_text("".join(parts))
parts=[]
for name in ("Makefile","Info.plist","RavynMacPolicyProbe.cpp"):
 p=r/"src/ravynos/Kernel/Extensions/RavynMacPolicyProbe"/name
 q=subprocess.run(["diff","-u","--label","/dev/null","--label","b/Kernel/Extensions/RavynMacPolicyProbe/"+name,"/dev/null",str(p)],capture_output=True,text=True);assert q.returncode==1;parts.append(q.stdout)
(r/"patches/monterey-mac-v80-probe-kext.patch").write_text("".join(parts))
p=r/"tools/prelink-drivers.py"
q=subprocess.run(["diff","-u","--label","a/tools/prelink-drivers.py","--label","b/tools/prelink-drivers.py",str(r/"build/prelink-drivers-before-mac-v80.py"),str(p)],capture_output=True,text=True);assert q.returncode==1
(r/"patches/monterey-mac-v80-prelink.patch").write_text(q.stdout)
p=r/"logs/monterey-mac-v80-source.json";j=json.loads(p.read_text());j["source_files"]=files;j["source_sha256"]={name:hashlib.sha256((x/name).read_bytes()).hexdigest() for name in files};p.write_text(json.dumps(j,indent=2)+"\n")
print("Recipes and source patches synchronized with tested inputs.")
