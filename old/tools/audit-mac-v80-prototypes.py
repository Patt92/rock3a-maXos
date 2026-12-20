from pathlib import Path
import json,re
r=Path("/mnt/build/ravynOS");x=r/"src/ravynos/Kernel/xnu";reference=r/"src/apple-xnu-8020.140.41-reference"
s=json.loads((r/"logs/monterey-mac-v80-source.json").read_text());audit=json.loads((r/"logs/monterey-sandbox-mac-slot-diff.json").read_text())
def canon(p,kind):
 text=re.sub(r"/\*.*?\*/","",p.read_text(),flags=re.S)
 m=re.search(r"typedef\s+([^;{}]*?\b"+re.escape(kind)+r"\s*\([^;{}]*?\))\s*;",text,re.S)
 assert m,kind
 return " ".join(m[1].split())
same=0
for q in audit["layouts"]["R"]:
 if q["name"] in s["compatible"]:
  assert canon(x/"security/mac_policy.h",q["type"])==canon(reference/"security/mac_policy.h",q["type"]),q["name"]
  same+=1
pop=json.loads((r/"logs/monterey-sandbox-binary-ops.json").read_text())["populated_slots"]
unmapped=[q for q in pop if q["R_name"] not in s["compatible"]]
j={"compatible_full_prototypes_equal":same,"donor_populated":len(pop),"donor_supported":len(pop)-len(unmapped),"donor_not_admitted":unmapped,"source_layout_unchanged":(x/"security/mac_policy.h").read_bytes()==(r/"build/monterey-mac-v80-before/security/mac_policy.h").read_bytes() if (r/"build/monterey-mac-v80-before/security/mac_policy.h").exists() else "source header not edited; tracked diff checked separately"}
(r/"logs/monterey-mac-v80-prototype-audit.json").write_text(json.dumps(j,indent=2)+"\n")
print("All",same,"full prototypes match; exact Sandbox has",len(unmapped),"non-admitted populated callbacks.")
