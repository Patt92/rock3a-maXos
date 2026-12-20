from pathlib import Path
import json,shutil,subprocess
r=Path("/mnt/build/ravynOS");x=r/"src/ravynos/Kernel/xnu";b=r/"build/monterey-mac-v80-before"
recipe=r/"tools/prepare-mac-v80-backport.py";t=recipe.read_text().replace('"config/Private.exports"','"config/MACFramework.exports"');recipe.write_text(t)
p=x/"config/MACFramework.exports";(b/"config").mkdir(exist_ok=True);shutil.copy2(p,b/"config/MACFramework.exports")
t=p.read_text();assert "_mac_policy_register_v80" not in t;t=t.replace("_mac_policy_register\n","_mac_policy_register\n_mac_policy_register_v80\n",1);p.write_text(t)
audit=json.loads((r/"logs/monterey-sandbox-mac-slot-diff.json").read_text());old={q["name"]:q for q in audit["layouts"]["C"]};changed={q["name"] for q in audit["same_slot_signature_changes"]}
compatible=[q for q in audit["layouts"]["R"] if q["name"] in old and q["type"]==old[q["name"]]["type"] and q["name"] not in changed and not q["name"].startswith("mpo_reserved")];allowed={q["slot"] for q in compatible}
files=["security/mac_internal.h","security/mac_base.c","security/mac_audit.c","security/mac_vfs.c","config/MACFramework.exports","security/mac_policy_v80.h"]
patch=[]
for name in files:
 q=subprocess.run(["diff","-u","--label","a/"+name,"--label","b/"+name,str(b/name) if (b/name).exists() else "/dev/null",str(x/name)],capture_output=True,text=True);assert q.returncode==1;patch.append(q.stdout)
(r/"patches/monterey-mac-v80-initial.patch").write_text("".join(patch))
j={"compatible_typed_callbacks":len(compatible),"rejected_slots":335-len(compatible),"compatible":[q["name"] for q in compatible],"unsupported":[q for q in audit["layouts"]["R"] if q["slot"] not in allowed],"source_files":files,"scope":"Explicit version80 entry point, conservative typed mapping and shadow lifecycle; does not admit full Monterey Sandbox yet","legacy_structs_changed":False,"runtime":"UNTESTED"}
(r/"logs/monterey-mac-v80-source.json").write_text(json.dumps(j,indent=2)+"\n")
print("Generated",len(compatible),"typed mappings;",335-len(compatible),"nonzero slots rejected")
