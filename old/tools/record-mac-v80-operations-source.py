from pathlib import Path
import json,re,subprocess,hashlib,py_compile
r=Path("/mnt/build/ravynOS");x=r/"src/ravynos/Kernel/xnu"
sets=[("vfs",r/"build/monterey-mac-v80-vfs-before"),("operations",r/"build/monterey-mac-v80-operations-before"),("taskflavor",r/"build/monterey-mac-v80-taskflavor-before")]
for name,b in sets:
 files=json.loads((r/f"logs/monterey-mac-v80-{name}-source.json").read_text())["files"];parts=[]
 # An earlier-stage patch must end at the immediately following stage's
 # snapshot when a later stage touches the same file.
 nexts=[q[1] for q in sets[sets.index((name,b))+1:]]
 for f in files:
  after=next((n/f for n in nexts if (n/f).exists()),x/f)
  q=subprocess.run(["diff","-u","--label","a/"+f,"--label","b/"+f,str(b/f),str(after)],capture_output=True,text=True);assert q.returncode==1,(f,name);parts.append(q.stdout)
 (r/f"patches/monterey-mac-v80-{name}.patch").write_text("".join(parts))
# Correct runtime-discovered unknown-command default in the operation recipe.
p=r/"tools/prepare-mac-v80-operations.py";s=p.read_text()
needle='(r/"logs/monterey-mac-v80-operations-source.json")'
i=s.index(needle)
fix=r'''p=x/"bsd/kern/kern_memorystatus.c";s=p.read_text();a=s.index("memorystatus_control(struct proc");end=s.index("\\n/* Coalition support */",a);part=s[a:end]
old="\\tdefault:\\n\\t\\tbreak;\\n\\t}\\n\\nout:";assert part.count(old)==1
part=part.replace(old,"\\tdefault:\\n\\t\\terror = EINVAL;\\n\\t\\tbreak;\\n\\t}\\n\\nout:")
p.write_text(s[:a]+part+s[end:])
'''
compile(fix,'operation-recipe-default-fix','exec')
# repr safely encodes source of the patch to avoid multiline quote escapes.
s=s[:i]+"exec("+repr(fix)+")\n"+s[i:];p.write_text(s)
p=r/"tools/prepare-mac-v80-operations-prelink.py"
p.write_text('''from pathlib import Path
import plistlib
r=Path("/mnt/build/ravynOS")
p=r/"src/ravynos/Kernel/Extensions/RavynMacPolicyProbe/Info.plist"
j=plistlib.loads(p.read_bytes())
j["OSBundleLibraries"]["com.apple.kpi.private"]="19.0.0"
p.write_bytes(plistlib.dumps(j))
print("Use existing genuine private KPI definitions; no interface symbols added.")
''')
# Final probe sources can be restored exactly without rerunning prior edits.
for label,p in [("kext",r/"src/ravynos/Kernel/Extensions/RavynMacPolicyProbe/RavynMacPolicyProbe.cpp"),("user",r/"tools/mac-v80-probe.c")]:
 data=p.read_bytes()
 (r/f"tools/write-mac-v80-operations-{label}-probe.py").write_text("from pathlib import Path\np=Path("+repr(str(p))+")\np.write_bytes("+repr(data)+")\n")
 py_compile.compile(str(r/f"tools/write-mac-v80-operations-{label}-probe.py"),doraise=True)
# Audit all populated new/changed callbacks against pinned actual prototypes.
old=json.loads((r/"logs/monterey-mac-v80-syscall-prototype-audit.json").read_text())
implemented={62,63,82,83,97,98,198,201};remaining=[q for q in old["donor_not_admitted"] if q["slot"] not in implemented]
assert len(remaining)==1 and remaining[0]["slot"]==200
def canon(text,name):
 text=re.sub(r"/\*.*?\*/","",text,flags=re.S)
 m=re.search(r"typedef\s+([^;{}]*?\b"+name+r"\s*\([^;{}]*?\))\s*;",text,re.S);assert m,name
 return " ".join(m[1].split()).replace("mac_policy_task_flavor_v80_t","mach_task_flavor_t")
hdr=(x/"security/mac_policy_v80.h").read_text();ref=(r/"src/apple-xnu-8020.140.41-reference/security/mac_policy.h").read_text()
for q in old["donor_not_admitted"]:
 if q["slot"] in implemented:assert canon(hdr,q["R_name"]+"_t")==canon(ref,q["R_name"]+"_t"),q["R_name"]
j={"new_reference_prototypes_equal":8,"donor_populated":149,"donor_admitted_callbacks":148,"donor_not_admitted":remaining,"typed_unchanged":254,"typed_changed":8,"typed_new":9,"rejected_nonzero_slots":64,"native_tested":"pending corrected candidate","legacy_layout_preserved":True}
assert subprocess.run(["git","-C",str(r/"src/ravynos"),"diff","--exit-code","--","Kernel/xnu/security/mac_policy.h"],capture_output=True).returncode==0
(r/"logs/monterey-mac-v80-operations-prototype-audit.json").write_text(json.dumps(j,indent=2)+"\n")
for p in [r/"tools/prepare-mac-v80-operations.py",r/"tools/prepare-mac-v80-operations-prelink.py"]:py_compile.compile(str(p),doraise=True)
print("Saved three ordered kernel patches, exact final probe writers, and eight-prototype audit.")
