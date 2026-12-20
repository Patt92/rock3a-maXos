#!/usr/bin/env python3
"""Verify Apple's signed XAR and integrity chunks, then extract its DMG."""
from pathlib import Path
import base64, hashlib, json, struct, subprocess, xml.etree.ElementTree as ET, zlib
root=Path(__file__).resolve().parent.parent
folder=root/"downloads/catalina-19H15-full"
package=folder/"InstallESDDmg.pkg"
if not package.exists(): package=folder/"InstallESDDmg.pkg.part"
metadata=json.loads((folder/"source.json").read_text())
assert package.stat().st_size==metadata["size"]
chunks=(folder/"InstallESDDmg.pkg.integrityDataV1").read_bytes()
magic,hs,version,method,signature_type,count,offset,sigoffset=struct.unpack_from("<4sIBBBxQQQ",chunks)
assert (magic,hs,version,method,signature_type)==(b"CNKL",36,1,1,2)
assert sigoffset==offset+36*count and hashlib.sha256(chunks[:sigoffset]).digest()==chunks[sigoffset:]
with package.open("rb") as source:
    for index in range(count):
        length,expected=struct.unpack_from("<I32s",chunks,offset+index*36)
        data=source.read(length)
        assert len(data)==length and hashlib.sha256(data).digest()==expected,index
    assert not source.read(1)
with package.open("rb") as source:
    header=source.read(28)
    magic,hs,version,tocsize,plain_size,algorithm=struct.unpack(">4sHHQQI",header)
    assert (magic,hs,version,algorithm)==(b"xar!",28,1,1)
    compressed=source.read(tocsize)
    toc=zlib.decompress(compressed)
    assert len(toc)==plain_size
    tree=ET.fromstring(toc)
    sig=tree.find("./toc/signature")
    assert sig.attrib["style"]=="RSA"
    heap=28+tocsize
    source.seek(heap+int(sig.findtext("offset")))
    signature=source.read(int(sig.findtext("size")))
certificates=tree.findall(".//{http://www.w3.org/2000/09/xmldsig#}X509Certificate")
assert base64.b64decode(certificates[-1].text)==(folder/"AppleIncRootCertificate.cer").read_bytes()
for index,certificate in enumerate(certificates):
    der=folder/f"cert-{index}.der";pem=folder/f"cert-{index}.pem"
    der.write_bytes(base64.b64decode(certificate.text))
    subprocess.run(["openssl","x509","-inform","DER","-in",str(der),"-out",str(pem)],check=True)
(folder/"intermediates.pem").write_bytes(b"".join((folder/f"cert-{i}.pem").read_bytes() for i in range(1,len(certificates))))
(folder/"toc-compressed.bin").write_bytes(compressed)
(folder/"signature.bin").write_bytes(signature)
subprocess.run(["openssl","x509","-in",str(folder/"cert-0.pem"),"-pubkey","-noout","-out",str(folder/"signer-public.pem")],check=True)
subprocess.run(["openssl","dgst","-sha1","-verify",str(folder/"signer-public.pem"),"-signature",str(folder/"signature.bin"),str(folder/"toc-compressed.bin")],check=True)
subprocess.run(["openssl","verify","-CAfile",str(folder/"AppleIncRootCertificate.pem"),"-untrusted",str(folder/"intermediates.pem"),str(folder/"cert-0.pem")],check=True)
# Every payload checksum below is protected by the validated XAR signature.
with package.open("rb") as source:
    for entry in tree.findall("./toc/file"):
        name=entry.findtext("name");info=entry.find("data")
        assert info.find("encoding").attrib.get("style")=="application/octet-stream"
        length=int(info.findtext("length"));assert length==int(info.findtext("size"))
        source.seek(heap+int(info.findtext("offset")))
        digest=hashlib.sha1();remaining=length
        dest=folder/"InstallESD.dmg.part" if name=="InstallESD.dmg" else None
        stream=dest.open("wb") if dest else None
        try:
            while remaining:
                data=source.read(min(4*1024*1024,remaining));assert data
                remaining-=len(data);digest.update(data)
                if stream:stream.write(data)
        finally:
            if stream:stream.close()
        assert digest.hexdigest()==info.findtext("archived-checksum"),name
        assert digest.hexdigest()==info.findtext("extracted-checksum"),name
        if dest:dest.rename(folder/"InstallESD.dmg")
        print("Verified signed payload:",name,length,digest.hexdigest(),flush=True)
actual=hashlib.file_digest(package.open("rb"),"sha1").hexdigest()
report={"catalog_sha1":metadata["sha1"],"actual_package_sha1":actual,"catalog_sha1_matches":actual==metadata["sha1"],"sha256_integrity_chunks_verified":count,"xar_rsa_signature_verified":True,"apple_root_certificate_chain_verified":True,"all_signed_payload_checksums_verified":True}
(folder/"verification.json").write_text(json.dumps(report,indent=2))
if package.suffix==".part": package.rename(folder/"InstallESDDmg.pkg")
print(json.dumps(report),flush=True)
