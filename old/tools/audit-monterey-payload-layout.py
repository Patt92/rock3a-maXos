#!/usr/bin/env python3
"""Audit the Monterey payload shard path set and preserve OTA link metadata."""
import argparse
import hashlib
import json
import unicodedata
from collections import Counter
from pathlib import Path
from zipfile import ZipFile

def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(8 * 1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--archive", required=True, type=Path)
    ap.add_argument("--staged-lists", required=True, type=Path)
    ap.add_argument("--old-lists", required=True, type=Path)
    ap.add_argument("--output", required=True, type=Path)
    args = ap.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    all_paths = []
    per_shard = {}
    unsafe = []
    for number in range(36):
        name = f"payload.{number:03d}"
        p = args.staged_lists / f"{name}.paths.txt"
        if not p.is_file():
            p = args.old_lists / f"monterey-yaa-payload-{number:03d}.list.txt"
        if not p.is_file():
            raise FileNotFoundError(f"missing listing: {name}")
        paths = p.read_text(encoding="utf-8", errors="replace").splitlines()
        per_shard[name] = {"list_path": str(p), "path_count": len(paths), "sha256": sha256(p)}
        all_paths.extend(paths)
        for item in paths:
            q = Path(item)
            if item and (q.is_absolute() or ".." in q.parts or "\x00" in item):
                unsafe.append({"shard": name, "path": item})
    folded = {}
    for item in all_paths:
        if item:
            folded.setdefault(unicodedata.normalize("NFD", item).casefold(), []).append(item)
    case_collisions = [values for values in folded.values() if len(set(values)) > 1]
    frequencies = Counter(all_paths)
    duplicate_paths = [{"path": path, "count": count} for path, count in frequencies.items() if count > 1]
    metadata_dir = args.output / "ota-metadata"
    metadata_dir.mkdir(exist_ok=True)
    with ZipFile(args.archive) as z:
        members = {
            "links.txt": "AssetData/payloadv2/links.txt",
            "firmlinks_payload": "AssetData/payloadv2/firmlinks_payload",
            "post.bom": "AssetData/post.bom",
        }
        metadata = {}
        for filename, member in members.items():
            target = metadata_dir / filename
            with z.open(member) as source, target.open("wb") as dest:
                while True:
                    chunk = source.read(8 * 1024 * 1024)
                    if not chunk:
                        break
                    dest.write(chunk)
            metadata[filename] = {"member": member, "size": target.stat().st_size, "sha256": sha256(target)}
    link_lines = (metadata_dir / "links.txt").read_text(encoding="utf-8", errors="replace").splitlines()
    link_counts = Counter(line[:1] for line in link_lines if line)
    report = {
        "zip": str(args.archive.resolve()),
        "shard_count": len(per_shard),
        "total_listed_paths": len(all_paths),
        "empty_root_entries": all_paths.count(""),
        "potential_unicode_casefold_collisions": len(case_collisions),
        "casefold_collision_examples": case_collisions[:10],
        "unique_paths": len(frequencies),
        "duplicate_path_count": len(duplicate_paths),
        "duplicate_examples": duplicate_paths[:100],
        "unsafe_path_count": len(unsafe),
        "unsafe_examples": unsafe[:100],
        "per_shard": per_shard,
        "ota_metadata": metadata,
        "links_txt_line_count": len(link_lines),
        "links_txt_prefix_counts": dict(link_counts),
        "firmlinks_extraction_not_yet_applied": True,
    }
    report_path = args.output / "payload-layout-audit.json"
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: report[k] for k in (
        "shard_count", "total_listed_paths", "unique_paths",
        "duplicate_path_count", "unsafe_path_count", "links_txt_line_count",
        "links_txt_prefix_counts", "ota_metadata"
    )}, indent=2))
    if unsafe or duplicate_paths:
        return 2
    return 0

if __name__ == "__main__":
    raise SystemExit(main())