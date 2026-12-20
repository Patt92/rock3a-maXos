#!/usr/bin/env python3
"""Verify Apple's Monterey InstallAssistant package and extract SharedSupport.dmg."""
from pathlib import Path
import base64, gzip, hashlib, json, struct, subprocess, urllib.request, xml.etree.ElementTree as ET, zlib

ROOT = Path(__file__).resolve().parent.parent
FOLDER = ROOT / "downloads/monterey-recovery"
MANIFEST = FOLDER / "manifest.json"
manifest = json.loads(MANIFEST.read_text())
meta = manifest["full_installer"]
pkg = Path(meta["downloaded_path"])
cnkl_path = FOLDER / "InstallAssistant.pkg.integrityDataV1"
assert pkg.is_file(), f"Installer package not found: {pkg}"
assert pkg.stat().st_size == meta["expected_bytes"], f"Package is incomplete: {pkg.stat().st_size}/{meta['expected_bytes']} bytes"

# CNKL method 2 ends with SHA-256(header + chunk table). The package's XAR
# signature is separately authenticated against Apple's root below.
cnkl = cnkl_path.read_bytes()
magic, header_size, version, method, sig_method, count, chunk_offset, sig_offset = struct.unpack_from("<4sIBBBxQQQ", cnkl)
assert (magic, header_size, version, method) == (b"CNKL", 36, 1, 1)
assert chunk_offset == 36 and sig_offset == chunk_offset + 36 * count
assert len(cnkl) == sig_offset + 32
assert hashlib.sha256(cnkl[:sig_offset]).digest() == cnkl[sig_offset:]
assert sig_method == 2, f"Unexpected CNKL signature method {sig_method}; review before trusting it"
package_sha1 = hashlib.sha1()
with pkg.open("rb") as src:
    for index in range(count):
        length, expected = struct.unpack_from("<I32s", cnkl, chunk_offset + 36 * index)
        block = src.read(length)
        assert len(block) == length, f"Short package chunk {index + 1}"
        assert hashlib.sha256(block).digest() == expected, f"SHA-256 mismatch in package chunk {index + 1}"
        package_sha1.update(block)
    assert not src.read(1), "Package is larger than its CNKL description"
actual_sha1 = package_sha1.hexdigest()
catalog_sha1_matches = actual_sha1.lower() == meta["catalog_sha1"].lower()

# Parse and authenticate the XAR table of contents.
with pkg.open("rb") as src:
    header = src.read(28)
    xar_magic, xar_header_size, xar_version, toc_size, toc_plain_size, checksum_alg = struct.unpack(">4sHHQQI", header)
    assert (xar_magic, xar_header_size, xar_version, checksum_alg) == (b"xar!", 28, 1, 1)
    toc_compressed = src.read(toc_size)
    toc = zlib.decompress(toc_compressed)
    assert len(toc) == toc_plain_size
    tree = ET.fromstring(toc)
    sig_node = tree.find("./toc/signature")
    assert sig_node is not None and sig_node.attrib.get("style") == "RSA"
    heap = 28 + toc_size
    src.seek(heap + int(sig_node.findtext("offset")))
    signature_bytes = src.read(int(sig_node.findtext("size")))

certificates = tree.findall(".//{http://www.w3.org/2000/09/xmldsig#}X509Certificate")
assert len(certificates) >= 2
cert_der = [base64.b64decode(cert.text) for cert in certificates]
root_cert = FOLDER / "AppleIncRootCertificate.cer"
if not root_cert.exists():
    urllib.request.urlretrieve("https://www.apple.com/appleca/AppleIncRootCertificate.cer", root_cert)
assert cert_der[-1] == root_cert.read_bytes(), "XAR chain root differs from Apple Inc. Root Certificate downloaded from apple.com"
verify_dir = ROOT / "build/monterey-installer-verify"
verify_dir.mkdir(parents=True, exist_ok=True)
for i, der in enumerate(cert_der):
    der_path = verify_dir / f"cert-{i}.der"
    der_path.write_bytes(der)
    subprocess.run(["openssl", "x509", "-inform", "DER", "-in", str(der_path), "-out", str(verify_dir / f"cert-{i}.pem")], check=True)
(verify_dir / "intermediates.pem").write_bytes(b"".join((verify_dir / f"cert-{i}.pem").read_bytes() for i in range(1, len(cert_der))))
(verify_dir / "toc-compressed.bin").write_bytes(toc_compressed)
(verify_dir / "signature.bin").write_bytes(signature_bytes)
subprocess.run(["openssl", "x509", "-inform", "DER", "-in", str(root_cert), "-out", str(verify_dir / "AppleIncRootCertificate.pem")], check=True)
subprocess.run(["openssl", "x509", "-in", str(verify_dir / "cert-0.pem"), "-pubkey", "-noout", "-out", str(verify_dir / "signer-public.pem")], check=True)
subprocess.run(["openssl", "dgst", "-sha1", "-verify", str(verify_dir / "signer-public.pem"), "-signature", str(verify_dir / "signature.bin"), str(verify_dir / "toc-compressed.bin")], check=True)
subprocess.run(["openssl", "verify", "-CAfile", str(verify_dir / "AppleIncRootCertificate.pem"), "-untrusted", str(verify_dir / "intermediates.pem"), str(verify_dir / "cert-0.pem")], check=True)

shared_support_path = FOLDER / "SharedSupport.dmg"
shared_support_sha1 = None
with pkg.open("rb") as src:
    for entry in tree.findall("./toc/file"):
        name = entry.findtext("name")
        data_info = entry.find("data")
        length = int(data_info.findtext("length"))
        offset = heap + int(data_info.findtext("offset"))
        encoding = data_info.find("encoding").attrib.get("style")
        archived_hash = hashlib.sha1()
        extracted_hash = hashlib.sha1()
        if encoding == "application/x-gzip":
            src.seek(offset)
            raw = src.read(length)
            assert len(raw) == length
            archived_hash.update(raw)
            try:
                # XAR packages label these payloads application/x-gzip, but
                # Apple packages may contain either zlib-wrapped deflate or a
                # gzip member. Inspect by decoding with zlib first, then gzip.
                decoded = zlib.decompress(raw)
            except zlib.error:
                decoded = gzip.decompress(raw)
            extracted_hash.update(decoded)
        else:
            dest = shared_support_path.open("wb") if name == "SharedSupport.dmg" else None
            try:
                src.seek(offset)
                remaining = length
                while remaining:
                    block = src.read(min(4 * 1024 * 1024, remaining))
                    assert block, f"Unexpected EOF in XAR payload {name}"
                    remaining -= len(block)
                    archived_hash.update(block)
                    extracted_hash.update(block)
                    if dest:
                        dest.write(block)
            finally:
                if dest:
                    dest.close()
        assert archived_hash.hexdigest() == data_info.findtext("archived-checksum"), f"XAR archived checksum mismatch: {name}"
        assert extracted_hash.hexdigest() == data_info.findtext("extracted-checksum"), f"XAR extracted checksum mismatch: {name}"
        print(f"Verified signed XAR payload: {name} ({length} bytes)", flush=True)
        if name == "SharedSupport.dmg":
            shared_support_sha1 = archived_hash.hexdigest()

assert shared_support_path.is_file() and shared_support_path.stat().st_size > 0
report = {
    "package": str(pkg),
    "package_bytes": pkg.stat().st_size,
    "catalog_sha1": meta["catalog_sha1"],
    "actual_sha1": actual_sha1,
    "catalog_sha1_matches": catalog_sha1_matches,
    "cnkl_chunks_verified": count,
    "cnkl_method": sig_method,
    "xar_rsa_signature_verified": True,
    "apple_root_chain_verified": True,
    "apple_root_certificate_sha256": hashlib.sha256(root_cert.read_bytes()).hexdigest(),
    "all_xar_payload_checksums_verified": True,
    "shared_support_path": str(shared_support_path),
    "shared_support_bytes": shared_support_path.stat().st_size,
    "shared_support_sha1": shared_support_sha1,
}
(FOLDER / "verification.json").write_text(json.dumps(report, indent=2) + "\n")
manifest["full_installer"]["downloaded_bytes"] = pkg.stat().st_size
manifest["full_installer"]["verification"] = report
manifest["full_installer"]["shared_support_bytes"] = shared_support_path.stat().st_size
MANIFEST.write_text(json.dumps(manifest, indent=2) + "\n")
print(json.dumps(report, indent=2), flush=True)
