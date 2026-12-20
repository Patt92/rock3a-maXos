#!/usr/bin/env python3
"""Fetch the pinned full Apple 11.6 restore archive and verify its recorded hash."""
from pathlib import Path
import datetime,hashlib,json,os,time,urllib.request
root=Path(__file__).resolve().parents[2]
out=root/"arm64/downloads/bigsur-11.6-20G165"
meta=json.loads((out/"firmware-index.json").read_text())
assert meta["version"]=="11.6" and meta["buildid"]=="20G165"
url=meta["url"];assert url.startswith("https://updates.cdn-apple.com/")
target=out/"UniversalMac_11.6_20G165_Restore.ipsw"
partial=target.with_suffix(".ipsw.partial")
assert not target.exists() and not partial.exists()
assert os.statvfs(out).f_bavail*os.statvfs(out).f_frsize>meta["filesize"]+1024**3
digest=hashlib.sha256();count=0;started=time.monotonic();next_report=256*1024**2
request=urllib.request.Request(url,headers={"Accept-Encoding":"identity"})
headers={}
try:
    with urllib.request.urlopen(request,timeout=60) as response,partial.open("xb") as f:
        assert response.status==200
        headers=dict(response.headers)
        if response.headers.get("Content-Length"):assert int(response.headers["Content-Length"])==meta["filesize"]
        while chunk:=response.read(4*1024**2):
            f.write(chunk);digest.update(chunk);count+=len(chunk)
            if count>=next_report:
                print(f"{count}/{meta['filesize']} bytes ({100*count/meta['filesize']:.1f}%)",flush=True)
                next_report=count+256*1024**2
    assert count==meta["filesize"]
    assert digest.hexdigest()==meta["sha256sum"]
except Exception as exc:
    (out/"full-restore-fetch-failure.json").write_text(json.dumps({"url":url,"partial":str(partial),"bytes":count,"error":repr(exc),"elapsed_seconds":time.monotonic()-started},indent=2)+"\n")
    raise
partial.rename(target)
record={"url":url,"path":str(target),"bytes":count,"sha256":digest.hexdigest(),"reference_sha256":meta["sha256sum"],"reference_sha256_matches":True,
        "reference":"pinned local firmware-index.json from prior IPSW inventory","retrieved_utc":datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "elapsed_seconds":time.monotonic()-started,"headers":headers,"apple_image_signature_verified":False,
        "scope":"Full archive acquired; image parsing, staging, trust/signature validation and guest boot are separate gates"}
(out/"full-restore-fetch.json").write_text(json.dumps(record,indent=2)+"\n")
print(json.dumps(record,indent=2),flush=True)
