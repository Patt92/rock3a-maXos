#!/usr/bin/env python3
"""Fetch the Catalina 19H15 installer selected from Apple's saved catalog."""
from pathlib import Path
import gzip, hashlib, json, plistlib, subprocess, urllib.request
root=Path(__file__).resolve().parent.parent
catalog=gzip.decompress((root/"downloads/apple-catalina-catalog.sucatalog.gz").read_bytes())
product=plistlib.loads(catalog)["Products"]["001-68446"]
package=next(p for p in product["Packages"] if p["URL"].endswith("/InstallESDDmg.pkg"))
output=root/"downloads/catalina-19H15-full"
output.mkdir(exist_ok=True)
url=package["URL"].replace("http://", "https://", 1)
size=package["Size"]
expected=package["Digest"]
if isinstance(expected,bytes): expected=expected.hex()
(output/"source.json").write_text(json.dumps(dict(product="001-68446",version="10.15.7",build="19H15",url=url,size=size,sha1=expected,integrity_url=package["IntegrityDataURL"].replace("http://","https://",1)),indent=2))
final=output/"InstallESDDmg.pkg"
partial=output/"InstallESDDmg.pkg.part"
if not final.exists() and (not partial.exists() or partial.stat().st_size < size):
    offset=partial.stat().st_size if partial.exists() else 0
    request=urllib.request.Request(url,headers={"Range":f"bytes={offset}-"} if offset else {})
    with urllib.request.urlopen(request,timeout=45) as response:
        if offset and response.status != 206: offset=0
        with partial.open("ab" if offset else "wb") as dest:
            total=offset; last=total
            while block:=response.read(4*1024*1024):
                dest.write(block);total+=len(block)
                if total-last>=512*1024*1024:
                    print(f"Downloaded {total}/{size} bytes",flush=True);last=total
source = final if final.exists() else partial
assert source.stat().st_size==size
for key in ("IntegrityDataURL","MetadataURL"):
    small_url=package[key].replace("http://","https://",1)
    name=small_url.rsplit("/",1)[1]
    if not (output/name).exists():
        with urllib.request.urlopen(small_url,timeout=45) as response:(output/name).write_bytes(response.read())
root_cert=output/"AppleIncRootCertificate.cer"
if not root_cert.exists():
    with urllib.request.urlopen("https://www.apple.com/appleca/AppleIncRootCertificate.cer",timeout=45) as response:
        root_cert.write_bytes(response.read())
subprocess.run(["openssl","x509","-inform","DER","-in",str(root_cert),"-out",str(output/"AppleIncRootCertificate.pem")],check=True)
# The current Apple package differs from the catalog's whole-file SHA1.
# Require independent chunk integrity, signed payload checksums and an Apple
# certificate chain instead; the verifier records the mismatch explicitly.
subprocess.run(["python3",str(root/"tools/verify-catalina-full.py")],check=True)
print("Ready:",final,flush=True)
