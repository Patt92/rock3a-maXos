#!/usr/bin/env python3
"""Validate and decode Core.pkg PBZX; preserve and verify an existing prefix.

PBZX is a block-size header, then (decoded size, stored size, bytes) records
through the XAR Payload boundary. Equal sizes mean raw data. There are no flags.
See logs/catalina-pbzx-record-inspection.json for this signed payload's records.
"""
from pathlib import Path
from collections import Counter
import hashlib, json, lzma, os, stat, struct
import xml.etree.ElementTree as ET
import zlib

root = Path(__file__).resolve().parent.parent
package = root / "build/catalina-installer/InstallESD/Packages/Core.pkg"
output = root / "build/catalina-CorePayload.cpio"
partial = output.with_suffix(".cpio.part")
report_path = root / "logs/catalina-core-payload-verification.json"

def require(condition, detail):
    if not condition:
        raise ValueError(detail)

with package.open("rb") as source:
    header = source.read(28)
    magic, hs, version, compressed_size, plain_size, algorithm = struct.unpack(">4sHHQQI", header)
    require((magic, hs, version) == (b"xar!", 28, 1), "Unsupported XAR header")
    toc = zlib.decompress(source.read(compressed_size))
    require(len(toc) == plain_size, "TOC size mismatch")
    entry = next(e for e in ET.fromstring(toc).findall("./toc/file") if e.findtext("name") == "Payload")
    data = entry.find("data")
    length = int(data.findtext("length"))
    require(data.find("encoding").attrib["style"] == "application/octet-stream", "Unexpected XAR encoding")
    begin = hs + compressed_size + int(data.findtext("offset"))
    end = begin + length
    require(end <= package.stat().st_size, "Payload outside package")
    expected = data.findtext("archived-checksum")
    source.seek(begin)
    payload_digest = hashlib.sha1()
    remaining = length
    while remaining:
        blob = source.read(min(8 * 1024 * 1024, remaining))
        require(bool(blob), "Truncated payload")
        payload_digest.update(blob)
        remaining -= len(blob)
    require(payload_digest.hexdigest() == expected, "Archived Payload checksum mismatch")
    print("Verified archived Payload SHA1", expected, flush=True)

    source.seek(begin)
    require(source.read(4) == b"pbzx", "Not PBZX")
    block_size = struct.unpack(">Q", source.read(8))[0]
    require(0 < block_size <= 64 * 1024 * 1024, "Unsupported block size")
    records = []
    decoded_total = 0
    while source.tell() < end:
        require(end - source.tell() >= 16, "Truncated record header")
        record_offset = source.tell()
        decoded_size, stored_size = struct.unpack(">QQ", source.read(16))
        require(0 < decoded_size <= block_size, "Invalid decoded size")
        require(0 < stored_size <= 64 * 1024 * 1024, "Invalid stored size")
        require(source.tell() + stored_size <= end, "Record exceeds Payload boundary")
        records.append((record_offset, decoded_size, stored_size, decoded_total))
        decoded_total += decoded_size
        source.seek(stored_size, 1)
    require(source.tell() == end, "PBZX boundary mismatch")
    require(not (output.exists() and partial.exists()), "Both output and partial exist")
    target = output if output.exists() else partial
    existed = target.exists()
    prefix_size = target.stat().st_size if existed else 0
    require(prefix_size in {r[3] for r in records} | {decoded_total}, "Partial does not end at a chunk boundary")
    require(not output.exists() or prefix_size == decoded_total, "Completed output has wrong size")
    cpio_digest = hashlib.sha256()
    prefix_digest = hashlib.sha256()
    raw_chunks = 0
    with target.open("r+b" if existed else "x+b") as dest:
        for index, (offset, decoded_size, stored_size, decoded_offset) in enumerate(records):
            source.seek(offset + 16)
            chunk = source.read(stored_size)
            require(len(chunk) == stored_size, "Truncated chunk")
            if stored_size == decoded_size:
                decoded = chunk
                raw_chunks += 1
            else:
                decoder = lzma.LZMADecompressor(format=lzma.FORMAT_XZ, memlimit=128 * 1024 * 1024)
                decoded = decoder.decompress(chunk, max_length=decoded_size + 1)
                require(decoder.eof and not decoder.unused_data, "XZ stream boundary mismatch")
            require(len(decoded) == decoded_size, "Decoded size mismatch")
            if index == 0:
                require(decoded.startswith(b"070707"), "Expected odc CPIO")
            if decoded_offset < prefix_size:
                require(dest.read(decoded_size) == decoded, f"Existing prefix differs in chunk {index}")
                prefix_digest.update(decoded)
            else:
                require(dest.tell() == decoded_offset, "Output offset mismatch")
                dest.write(decoded)
            cpio_digest.update(decoded)
            if (index + 1) % 64 == 0 or index + 1 == len(records):
                print(f"Validated {index + 1}/{len(records)} chunks; {decoded_offset + decoded_size} decoded bytes", flush=True)
        dest.flush()
        os.fsync(dest.fileno())
        require(dest.tell() == decoded_total, "Output size mismatch")
    print("Decoded byte stream verified; inspecting CPIO", flush=True)

# Inventory only; never create filesystem objects from archive paths.
inventory_path = root / "logs/catalina-core-cpio-inventory.jsonl"
top = Counter()
types = Counter()
matches = []
entries = 0
file_bytes = 0
with target.open("rb") as archive, inventory_path.open("w") as inventory:
    while True:
        offset = archive.tell()
        header = archive.read(76)
        require(len(header) == 76 and header[:6] == b"070707", f"Invalid odc header at {offset}")
        widths = (6, 6, 6, 6, 6, 6, 6, 11, 6, 11)
        values = []
        cursor = 6
        for width in widths:
            field = header[cursor:cursor + width]
            require(all(c in b"01234567" for c in field), "Non-octal CPIO field")
            values.append(int(field, 8))
            cursor += width
        dev, ino, mode, uid, gid, nlink, rdev, mtime, namesize, size = values
        require(0 < namesize <= 1024 * 1024, "Invalid CPIO name length")
        name_data = archive.read(namesize)
        require(len(name_data) == namesize and name_data[-1:] == b"\0", "Invalid CPIO name")
        name = name_data[:-1].decode("utf-8", "surrogateescape")
        if name == "TRAILER!!!":
            require(size == 0, "Nonempty CPIO trailer")
            trailer_offset = offset
            trailer_end = archive.tell()
            padding = archive.read()
            require(not padding.strip(b"\0"), "Nonzero bytes after CPIO trailer")
            break
        require(archive.tell() + size <= decoded_total, "CPIO file exceeds archive")
        record = {"name": name, "offset": offset, "data_offset": archive.tell(),
                  "size": size, "mode": oct(mode), "uid": uid, "gid": gid, "nlink": nlink}
        inventory.write(json.dumps(record, ensure_ascii=True) + "\n")
        top[name.removeprefix("./").split("/")[0]] += 1
        types[oct(stat.S_IFMT(mode))] += 1
        if stat.S_ISREG(mode) and (name.endswith("/Finder") or name.endswith("/WindowServer")):
            matches.append(record)
        archive.seek(size, 1)
        entries += 1
        file_bytes += size
require(target.stat().st_size == decoded_total, "Final size mismatch")
if target == partial:
    partial.rename(output)
report = {"output": str(output), "cpio_bytes": decoded_total, "cpio_sha256": cpio_digest.hexdigest(),
          "pbzx_bytes": length, "payload_sha1": expected, "chunks": len(records),
          "block_size": block_size, "final_chunk_decoded_bytes": records[-1][1],
          "raw_chunks": raw_chunks, "preserved_prefix_bytes": prefix_size,
          "preserved_prefix_sha256": prefix_digest.hexdigest(),
          "prefix_validation": "Every existing byte compared to freshly decoded signed Payload chunks",
          "cpio_format": "odc (070707)", "cpio_entries": entries, "cpio_file_data_bytes": file_bytes,
          "cpio_trailer_offset": trailer_offset, "cpio_trailer_end": trailer_end,
          "cpio_zero_padding_bytes": len(padding), "top_level_entry_counts": dict(top),
          "mode_type_counts": dict(types), "desktop_executables": matches,
          "inventory": str(inventory_path), "extracted_os_tree": False}
report_path.write_text(json.dumps(report, indent=2) + "\n")
print(json.dumps(report, indent=2), flush=True)
