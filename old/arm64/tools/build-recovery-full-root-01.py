#!/usr/bin/env python3
"""Stage the full original recovery filesystem and its Data template on HFS."""
from pathlib import Path
import copy,datetime,hashlib,json,subprocess
r=Path(__file__).resolve().parents[2];a=r/"arm64";b=a/"build/recovery-base-full-01"
items=json.loads((b/"metadata.json").read_text())
records={d["Path"]:dict(d,source=d["Path"]) for d in items}
template="System/Library/Templates/Data"
# Populate the Data namespace from Apple's actual initial-data template.
for d in items:
 if d["Path"].startswith(template+"/"):
  path="System/Volumes/Data/"+d["Path"][len(template)+1:]
  records[path]=dict(d,Path=path,source=d["Path"])
# A mounted writable Data root has its own metadata, not the system mountpoint's.
records["System/Volumes/Data"].update({"BSD Flags":"","User ID":"0","Group ID":"0","Mode":"drwxr-xr-x"})
aliases=[]
for line in (b/"files/usr/share/firmlinks").read_text().splitlines():
 if not line.strip():continue
 src,dst=line.split();src=src.lstrip("/");target="System/Volumes/Data/"+dst
 if src not in records:continue
 current=records[src]
 if current["kind"]=="link":continue
 if current["kind"]!="dir":raise ValueError(current)
 moved=[(p,d) for p,d in list(records.items()) if p==src or p.startswith(src+"/")]
 for path,d in moved:
  new=target+path[len(src):]
  if new not in records:records[new]=dict(d,Path=new)
  elif d["kind"]!="dir":
   other=records[new]
   if (other["kind"],other.get("size"))!=(d["kind"],d.get("size")):raise ValueError(("alias collision",path,new))
  del records[path]
 link=dict(current,kind="link",Mode="lrwxr-xr-x",Path=src)
 link["Symbolic Link"]="/"+target;records[src]=link;aliases.append({"path":"/"+src,"target":"/"+target})
# Ensure all generated ancestors exist as ordinary directory records.
for path in list(records):
 for parent in Path(path).parents:
  name=parent.as_posix()
  if name=="." or name in records:continue
  records[name]={"Path":name,"kind":"dir","Mode":"drwxr-xr-x","User ID":"0","Group ID":"0","BSD Flags":"","Modified":"2020-01-01 00:00:00","source":""}
flagsmap={"UF_COMPRESSED":0,"SF_RESTRICTED":0x80000,"SF_NOUNLINK":0x100000,"UF_HIDDEN":0x8000}
def mode(text,kind):
 result={"file":0o100000,"dir":0o040000,"link":0o120000}[kind]
 for i,bit in enumerate([0o400,0o200,0o100,0o040,0o020,0o010,0o004,0o002,0o001]):
  if text[i+1] not in "-ST":result|=bit
 for i,ch,bit in [(3,"sS",0o4000),(6,"sS",0o2000),(9,"tT",0o1000)]:
  if text[i] in ch:result|=bit
 return result
rows=[]
ordered=sorted(records.values(),key=lambda d:({"dir":0,"file":1,"link":2}[d["kind"]],d["Path"].count("/"),d["Path"]))
for d in ordered:
 flags=0
 for name in d.get("BSD Flags","").split():flags|=flagsmap[name]
 date=datetime.datetime.fromisoformat(d.get("Modified","2020-01-01 00:00:00")).replace(tzinfo=datetime.timezone.utc)
 fields=[d["kind"][0] if d["kind"]!="link" else "l",format(mode(d["Mode"],d["kind"]),"o"),d.get("User ID","0"),d.get("Group ID","0"),format(flags,"x"),str(int(date.timestamp())+2082844800),"/"+d["Path"],d.get("source",""),d.get("Symbolic Link","")]
 assert all("\t" not in x and "\n" not in x for x in fields)
 rows.append("\t".join(fields))
manifest=b/"import.tsv";manifest.write_text("\n".join(rows)+"\n")
(b/"import-records.json").write_text(json.dumps(ordered,indent=2)+"\n")
src=a/"src/libdmg-hfsplus";lib=a/"build/libdmg-hfsplus";exe=b/"import-hfs"
subprocess.run(["cc","-O2","-Wall","-Wextra","-I"+str(src/"includes"),str(a/"tools/import-recovery-hfs.c"),str(lib/"hfs/libhfs.a"),str(lib/"common/libcommon.a"),"-lz","-o",str(exe)],check=True)
image=a/"images/bigsur-recovery-full-01.hfs";assert not image.exists()
with image.open("xb") as f:f.truncate(2560*1024**2)
with (a/"logs/recovery-base-full-01-format.log").open("w") as log:
 subprocess.run([str(a/"src/hfsprogs/newfs_hfs.tproj/newfs_hfs"),"-J","-U","0","-G","0","-M","755","-v","RavynRecovery",str(image)],check=True,stdout=log,stderr=subprocess.STDOUT)
with (a/"logs/recovery-base-full-01-import.log").open("w") as log:
 subprocess.run([str(exe),str(image),str(b/"files"),str(manifest)],check=True,stdout=log,stderr=subprocess.STDOUT)
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
record={"source":str(a/"downloads/bigsur-11.6-20G165/BaseSystem.dmg"),"source_sha256":sha(a/"downloads/bigsur-11.6-20G165/BaseSystem.dmg"),"image":str(image),"image_sha256":sha(image),"image_bytes":image.stat().st_size,"record_count":len(rows),"aliases":aliases,"template_population":True,"UF_COMPRESSED_stripped_for_decompressed_data":True,"BSD_ownership_mode_flags_preserved":True,"APFS_or_firmlink_semantics":False,"original_metadata":str(b/"metadata.json"),"import_manifest_sha256":sha(manifest),"runtime_booted":False}
(b/"build.json").write_text(json.dumps(record,indent=2)+"\n")
print(json.dumps(record,indent=2),flush=True)
