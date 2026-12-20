#!/usr/bin/env python3
"""Extract the manifest's full OS image from the verified local restore ZIP."""
from pathlib import Path
import hashlib,json,plistlib,time,zipfile
r=Path(__file__).resolve().parents[2];out=r/"arm64/downloads/bigsur-11.6-20G165"
record=json.loads((out/"full-restore-fetch.json").read_text())
ipsw=Path(record["path"]);assert record["reference_sha256_matches"] and ipsw.stat().st_size==record["bytes"]
manifest=plistlib.loads((out/"BuildManifest.plist").read_bytes())
members={identity["Manifest"]["OS"]["Info"]["Path"] for identity in manifest["BuildIdentities"]}
assert members=={"018-62224-020.dmg"}
member=members.pop();expected=manifest["BuildIdentities"][0]["Manifest"]["OS"]["Digest"].hex()
target=out/"OS.dmg";partial=out/"OS.dmg.partial";assert not target.exists() and not partial.exists()
count=0;h256=hashlib.sha256();h384=hashlib.sha384();started=time.monotonic();progress=1024**3
with zipfile.ZipFile(ipsw) as archive:
    info=archive.getinfo(member)
    with archive.open(info) as source,partial.open("xb") as output:
        while chunk:=source.read(8*1024**2):
            output.write(chunk);count+=len(chunk);h256.update(chunk);h384.update(chunk)
            if count>=progress:
                print(f"{count}/{info.file_size} OS image bytes extracted",flush=True);progress=count+1024**3
    assert count==info.file_size
    crc=info.CRC
partial.rename(target)
data={"ipsw":str(ipsw),"ipsw_sha256":record["sha256"],"zip_member":member,"path":str(target),"bytes":count,
      "sha256":h256.hexdigest(),"sha384":h384.hexdigest(),"manifest_os_digest":expected,
      "manifest_sha384_matches":h384.hexdigest()==expected,"zip_crc32_verified":True,"zip_crc32":hex(crc),
      "elapsed_seconds":time.monotonic()-started,"guest_booted":False,"image_signature_verified":False}
(out/"OS-extraction.json").write_text(json.dumps(data,indent=2)+"\n")
print(json.dumps(data,indent=2),flush=True)
