#!/usr/bin/env python3
"""Layer scratch restricted-file fixtures onto an immutable launchd test root."""
from pathlib import Path
import argparse,hashlib,json,re,shutil,subprocess
root=Path(__file__).resolve().parents[2]; arm=root/"arm64"
ap=argparse.ArgumentParser()
ap.add_argument("--base",required=True)
ap.add_argument("--name",required=True)
args=ap.parse_args()
assert re.fullmatch(r"[A-Za-z0-9_-]+",args.name)
base=Path(args.base).resolve(); images=(arm/"images").resolve()
assert base.is_file() and base.is_relative_to(images)
out=images/(args.name+".hfs"); assert not out.exists()
build=arm/"build"/args.name; build.mkdir(exist_ok=False)
tool=arm/"build/libdmg-hfsplus/hfs/hfsplus"
probe=arm/"build/sandbox-mutation-probe-01/probe"
assert probe.is_file()
def sha(path):
    h=hashlib.sha256()
    with path.open("rb") as stream:
        while chunk:=stream.read(1024*1024): h.update(chunk)
    return h.hexdigest()
base_sha=sha(base)
shutil.copyfile(base,out)
commands=[]
def run(argv):
    v=subprocess.run(list(map(str,argv)),check=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
    commands.append({"argv":list(map(str,argv)),"output":v.stdout})
    return v.stdout
def hfs(*argv): return run([tool,out,*argv])
prefix="/private/tmp/ravyn-sandbox-fixtures"
for path in [prefix,prefix+"/restricted-dir",prefix+"/restricted-empty-dir",prefix+"/ordinary-dir"]:
    hfs("mkdir",path); hfs("chmod","755",path)
fixtures={
    "restricted-file":b"R"*16384,
    "ordinary-file":b"O"*16384,
    "replacement-file":b"N"*16384,
    "restricted-dir/inside":b"I"*16384,
    "restricted-dir/preexisting-unflagged":b"U"*16384,
}
readbacks=[]
for name,data in fixtures.items():
    local=build/name.replace("/","-"); local.write_bytes(data)
    target=prefix+"/"+name
    hfs("add",str(local),target); hfs("chmod","644",target)
    rb=local.with_name(local.name+".readback")
    hfs("extract",target,str(rb)); assert rb.read_bytes()==data
    readbacks.append({"path":target,"sha256":sha(rb)})
hfs("add",str(probe),"/bin/ravyn-mutation-probe");hfs("chmod","755","/bin/ravyn-mutation-probe")
rb=build/"probe.readback";hfs("extract","/bin/ravyn-mutation-probe",str(rb));assert rb.read_bytes()==probe.read_bytes()
flagged=[prefix+"/restricted-file",prefix+"/restricted-dir",prefix+"/restricted-dir/inside",prefix+"/restricted-empty-dir"]
run([arm/"build/mark-hfs-restricted",out,*flagged])
all_paths=[prefix+"/"+name for name in fixtures]+[prefix+"/restricted-dir",prefix+"/restricted-empty-dir",prefix+"/ordinary-dir"]
inspected=run([arm/"build/inspect-hfs-bsdflags",out,*all_paths])
for path in all_paths:
    matches=[line for line in inspected.splitlines() if line.startswith(path+": ")]
    assert len(matches)==1,(path,matches)
    expected="0x00080000" if path in flagged else "0x00000000"
    assert "bsdFlags="+expected in matches[0],matches[0]
assert sha(base)==base_sha,"base changed while preparing derivative"
meta={
    "base":str(base),"base_sha256":base_sha,"image":str(out),"image_sha256":sha(out),
    "probe":str(probe),"probe_sha256":sha(probe),"probe_readback_sha256":sha(rb),
    "fixture_readbacks":readbacks,"flagged_paths":flagged,"flag_inspection":inspected,
    "fixture_contract":{
        "inside":"offline bit reflects the SF_RESTRICTED inheritance expected of newly created children in XNU",
        "preexisting-unflagged":"deliberately populated before only its parent is marked; isolates the parent-directory MAC check",
        "inheritance_runtime_tested":False,
        "scope":"disposable scratch fixtures; no Apple program, plist trust, entitlement, or signature is modified",
    },
    "commands":commands,"runtime_tested":False,
}
(build/"build.json").write_text(json.dumps(meta,indent=2)+"\n")
print(json.dumps({k:meta[k] for k in ["base","base_sha256","image","image_sha256","probe_sha256","flag_inspection"]},indent=2))
