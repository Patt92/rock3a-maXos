"""Inventory defined external Mach-O symbols in the exact current prelink inputs."""
from pathlib import Path
import argparse,hashlib,json,plistlib,struct
r=Path("/mnt/build/ravynOS")
parser=argparse.ArgumentParser()
parser.add_argument("--command",default="logs/kernelcache-monterey-service-names-command.txt")
parser.add_argument("--output-prefix",default="monterey-sandbox-provider-matrix")
args=parser.parse_args();assert Path(args.output_prefix).name==args.output_prefix
command_path=r/args.command
assert command_path.resolve().is_relative_to(r.resolve())
def symbols(path):
 data=path.read_bytes();base=0
 if data[:4] in (bytes.fromhex("cafebabe"),bytes.fromhex("bebafeca")):
  endian=">" if data[:4]==bytes.fromhex("cafebabe") else "<"
  count=struct.unpack_from(endian+"I",data,4)[0]
  slices=[struct.unpack_from(endian+"IIIII",data,8+i*20) for i in range(count)]
  matches=[s for s in slices if s[0]==0x1000007]
  assert matches,path
  base=matches[0][2]
 assert data[base:base+4]==bytes.fromhex("cffaedfe"),path
 ncmds=struct.unpack_from("<I",data,base+16)[0];p=base+32;tab=None
 for i in range(ncmds):
  cmd,size=struct.unpack_from("<II",data,p);assert size>=8 and p+size<=len(data)
  if cmd==2:tab=struct.unpack_from("<IIII",data,p+8)
  p+=size
 assert tab,path
 symoff,nsyms,stroff,strsize=tab;names={}
 for i in range(nsyms):
  idx,typ,sect,desc,value=struct.unpack_from("<IBBHQ",data,base+symoff+16*i)
  if typ&0xe0 or not typ&1 or typ&0xe==0:continue
  assert idx<strsize
  end=data.index(b"\0",base+stroff+idx,base+stroff+strsize)
  name=data[base+stroff+idx:end].decode("utf-8")
  names[name]={"address":hex(value),"n_type":typ}
 return names,hashlib.sha256(data).hexdigest()
command=command_path.read_text().splitlines()
providers=[];p=Path(command[2]);assert p.is_file(),command[:4]
syms,sha=symbols(p);providers.append({"path":str(p.relative_to(r)),"identifier":"source-kernel","sha256":sha,"symbols":syms})
for name in command[3:]:
 bundle=Path(name);info=plistlib.loads((bundle/"Contents/Info.plist").read_bytes())
 if info.get("OSKernelResource") or not info.get("CFBundleExecutable"):continue
 p=bundle/"Contents/MacOS"/info["CFBundleExecutable"]
 if not p.is_file():continue
 syms,sha=symbols(p)
 providers.append({"path":str(p.relative_to(r)),"identifier":info["CFBundleIdentifier"],"version":info.get("CFBundleVersion"),"sha256":sha,"symbols":syms})
missing=(r/"logs/monterey-sandbox-import-missing.txt").read_text().splitlines()
rows=[{"symbol":name,"defined_in_selected_inputs":[{k:v for k,v in provider.items() if k!="symbols"}|provider["symbols"][name] for provider in providers if name in provider["symbols"]]} for name in missing]
report={"input_command":str(command_path.relative_to(r)),"providers_examined":len(providers),"imports_examined":len(rows),"defined_in_selected_inputs":sum(bool(row["defined_in_selected_inputs"]) for row in rows),"not_defined_in_selected_inputs":sum(not row["defined_in_selected_inputs"] for row in rows),"rows":rows,"limitations":["defined symbol does not establish call ABI, authorization semantics, ownership or reachability through KPI interface","current inputs contain Catalina dependencies; modern Sandbox not linked or loaded by this audit","private/local symbols are excluded; no resolution claim for dynamic aliases","inventory is the exact recorded prelink command, not every possible donor binary"]}
(r/"logs"/(args.output_prefix+".json")).write_text(json.dumps(report,indent=2)+"\n")
lines=["# Monterey Sandbox import providers in current prelink inputs","",f"Scanned {len(providers)} actual executables; excluded pseudo KPI interfaces.", "", "| Import | Current defining input |","|---|---|"]
for row in rows:lines.append("| "+row["symbol"]+" | "+(", ".join(x["identifier"]+" "+str(x.get("version","")) for x in row["defined_in_selected_inputs"]) or "No definition in selected inputs")+" |")
lines+=["","A definition is not ABI or semantic compatibility. No symbols were added, no drivers replaced, and no enforcement checks bypassed.","","Full input paths, versions, file hashes and symbol addresses are in "+args.output_prefix+".json."]
(r/"logs"/(args.output_prefix+".md")).write_text("\n".join(lines)+"\n")
print(json.dumps({k:v for k,v in report.items() if k!="rows"},indent=2))
