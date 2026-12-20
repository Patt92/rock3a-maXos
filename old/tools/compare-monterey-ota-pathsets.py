#!/usr/bin/env python3
"""Cross-check a macOS OTA's payloadv2 archive paths against post.bom and links.txt."""
import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path
from zipfile import ZipFile

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--audit-dir", required=True, type=Path)
    p.add_argument("--staged-lists", required=True, type=Path)
    p.add_argument("--old-lists", required=True, type=Path)
    p.add_argument("--bom-list", required=True, type=Path)
    a = p.parse_args()
    paths = []
    per_shard = {}
    for i in range(36):
        name = f"payload.{i:03d}"
        listing = a.staged_lists / f"{name}.paths.txt"
        if not listing.is_file():
            listing = a.old_lists / f"monterey-yaa-payload-{i:03d}.list.txt"
        values = listing.read_text(encoding="utf-8", errors="replace").splitlines()
        per_shard[name] = len(values)
        paths.extend(values)
    payload_set = set(paths)
    unsafe = [x for x in paths if x and (x.startswith("/") or ".." in Path(x).parts or "\x00" in x)]
    links = (a.audit_dir / "ota-metadata/links.txt").read_text(encoding="utf-8", errors="replace").splitlines()
    groups = []
    current = None
    malformed = []
    for line_no, line in enumerate(links, 1):
        if not line:
            continue
        marker, value = line[0], line[1:]
        if marker == "=":
            current = {"target": value, "links": []}
            groups.append(current)
        elif marker == "+" and current is not None:
            current["links"].append(value)
        else:
            malformed.append({"line": line_no, "value": line})
    targets = {g["target"] for g in groups}
    link_paths = [link for g in groups for link in g["links"]]
    missing_targets = sorted(targets - payload_set)
    plus_in_payload = sorted(set(link_paths) & payload_set)
    bad_links = sorted(x for x in list(targets) + link_paths if not x or x.startswith("/") or ".." in Path(x).parts)
    bom_paths = []
    bom_types = Counter()
    for line in a.bom_list.read_text(encoding="utf-8", errors="replace").splitlines():
        fields = line.split(maxsplit=4)
        if len(fields) == 5 and len(fields[0]) >= 10 and fields[1][:4].isdigit() and fields[1][4:5] == "-":
            mode, _, _, _, path = fields
            bom_types[mode[0]] += 1
            bom_paths.append(path)
    bom_set = set(bom_paths)
    report = {
        "total_payload_listing_entries_including_empty_root": len(paths),
        "empty_root_entries": paths.count(""),
        "unique_nonempty_payload_paths": len(payload_set - {""}),
        "duplicate_nonempty_payload_paths": len([x for x,n in Counter(x for x in paths if x).items() if n > 1]),
        "unsafe_nonempty_payload_paths": len(unsafe),
        "payload_paths_missing_from_post_bom": len((payload_set - {""}) - bom_set),
        "post_bom_paths_missing_from_payload_archives": len(bom_set - payload_set),
        "post_bom_count": len(bom_paths),
        "post_bom_unique_paths": len(bom_set),
        "post_bom_type_counts": dict(bom_types),
        "payload_paths_not_in_bom_examples": sorted((payload_set-{""})-bom_set)[:30],
        "bom_paths_not_in_payload_examples": sorted(bom_set-payload_set)[:30],
        "links_groups": len(groups),
        "links_plus_path_count": len(link_paths),
        "links_malformed_count": len(malformed),
        "links_targets_missing_from_payload": len(missing_targets),
        "links_paths_also_in_payload": len(plus_in_payload),
        "links_bad_paths": len(bad_links),
        "missing_target_examples": missing_targets[:30],
        "plus_paths_in_payload_examples": plus_in_payload[:30],
        "malformed_examples": malformed[:10],
        "per_shard_path_count": per_shard,
    }
    out = a.audit_dir / "payload-pathset-compare.json"
    out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k:v for k,v in report.items() if not k.endswith("_examples") and k!="per_shard_path_count"}, indent=2))
    return 2 if unsafe or malformed or bad_links else 0

if __name__ == "__main__":
    raise SystemExit(main())