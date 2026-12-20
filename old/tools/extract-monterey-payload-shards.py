#!/usr/bin/env python3
"""Decode missing PBZX-wrapped Monterey payload shards and validate each Apple Archive listing."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from zipfile import ZipFile

PAYLOAD_RE = re.compile(r"^AssetData/payloadv2/payload\.(\d+)$")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(8 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def atomic_json(path: Path, value: object) -> None:
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
    temp.replace(path)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--existing", required=True, type=Path,
                        help="Directory containing already PBZX-decoded payload.N files")
    parser.add_argument("--expected-lists", required=True, type=Path,
                        help="Directory containing prior payload-NNN.list.txt files")
    parser.add_argument("--ipsw", required=True, type=Path)
    parser.add_argument("--neoaa", required=True, type=Path)
    args = parser.parse_args()

    output = args.output.resolve()
    work = output / ".work"
    lists = output / "lists"
    output.mkdir(parents=True, exist_ok=True)
    work.mkdir(exist_ok=True)
    lists.mkdir(exist_ok=True)

    existing_by_name = {
        p.name: p for p in args.existing.rglob("payload.*")
        if p.is_file() and re.fullmatch(r"payload\.\d+", p.name)
    }
    manifest_path = output / "decode-manifest.json"
    manifest: dict = {
        "archive": str(args.archive.resolve()),
        "output": str(output),
        "ipsw": str(args.ipsw.resolve()),
        "neoaa": str(args.neoaa.resolve()),
        "entries": {},
        "errors": [],
    }
    if manifest_path.exists():
        try:
            old = json.loads(manifest_path.read_text(encoding="utf-8"))
            if old.get("archive") == manifest["archive"]:
                manifest.update(old)
        except (OSError, json.JSONDecodeError):
            pass

    errors = []
    with ZipFile(args.archive) as archive:
        entries = []
        for info in archive.infolist():
            match = PAYLOAD_RE.match(info.filename)
            if match:
                entries.append((int(match.group(1)), info))
        entries.sort(key=lambda pair: pair[0])
        if len(entries) != 36 or [n for n, _ in entries] != list(range(36)):
            raise RuntimeError(f"expected payload.000 through payload.035, found {len(entries)} entries")

        for number, info in entries:
            name = f"payload.{number:03d}"
            destination = output / f"{name}.aar"
            list_path = lists / f"{name}.paths.txt"
            expected_list = args.expected_lists / f"monterey-yaa-payload-{number:03d}.list.txt"
            staged_source = existing_by_name.get(name)

            if destination.is_file() and list_path.is_file():
                manifest["entries"][name] = {
                    "status": "already_staged",
                    "archive_size": info.file_size,
                    "decoded_size": destination.stat().st_size,
                    "decoded_sha256": sha256_file(destination),
                    "path_count": sum(1 for _ in list_path.open(encoding="utf-8", errors="replace")),
                }
                atomic_json(manifest_path, manifest)
                continue

            if staged_source is not None and staged_source.is_file():
                manifest["entries"][name] = {
                    "status": "already_decoded_in_existing_tree",
                    "archive_size": info.file_size,
                    "decoded_path": str(staged_source),
                    "decoded_size": staged_source.stat().st_size,
                }
                atomic_json(manifest_path, manifest)
                continue

            raw = work / f"{name}.pbzx"
            decoded = Path(str(raw) + ".extracted")
            for stale in (raw, decoded):
                if stale.exists():
                    stale.unlink()

            print(f"[{number + 1}/36] decoding {name} ({info.file_size} archive bytes)", flush=True)
            try:
                with archive.open(info, "r") as source, raw.open("wb") as target:
                    shutil.copyfileobj(source, target, length=8 * 1024 * 1024)
                if raw.stat().st_size != info.file_size:
                    raise RuntimeError(f"ZIP member size mismatch for {name}")

                result = subprocess.run(
                    [str(args.ipsw), "pbzx", str(raw)],
                    capture_output=True, text=True, check=False,
                )
                if result.returncode != 0 or not decoded.is_file() or decoded.stat().st_size == 0:
                    raise RuntimeError(
                        f"ipsw pbzx failed ({result.returncode}); stdout={result.stdout[-1000:]!r}; "
                        f"stderr={result.stderr[-2000:]!r}"
                    )

                with list_path.open("w", encoding="utf-8", newline="") as listing:
                    listed = subprocess.run(
                        [str(args.neoaa), "list", "-i", str(decoded)],
                        stdout=listing, stderr=subprocess.PIPE, text=True, check=False,
                    )
                if listed.returncode != 0 or list_path.stat().st_size == 0:
                    raise RuntimeError(
                        f"neoaa list failed ({listed.returncode}): {listed.stderr[-2000:]!r}"
                    )

                path_count = sum(1 for _ in list_path.open(encoding="utf-8", errors="replace"))
                expected_matches = None
                if expected_list.is_file():
                    expected_matches = sha256_file(expected_list) == sha256_file(list_path)
                decoded_sha = sha256_file(decoded)
                decoded_size = decoded.stat().st_size
                decoded.replace(destination)
                raw.unlink(missing_ok=True)

                entry = {
                    "status": "decoded_and_listed",
                    "archive_member": info.filename,
                    "archive_size": info.file_size,
                    "decoded_size": decoded_size,
                    "decoded_sha256": decoded_sha,
                    "path_count": path_count,
                    "matches_existing_path_list": expected_matches,
                    "ipsw_message": (result.stdout + result.stderr).strip()[-2000:],
                }
                manifest["entries"][name] = entry
                atomic_json(manifest_path, manifest)
                print(
                    f"    decoded={decoded_size} bytes paths={path_count} "
                    f"matches_prior_list={expected_matches} sha256={decoded_sha}",
                    flush=True,
                )
            except Exception as exc:
                errors.append({"payload": name, "error": str(exc)})
                manifest["errors"] = errors
                atomic_json(manifest_path, manifest)
                print(f"    ERROR: {exc}", file=sys.stderr, flush=True)
                # Preserve raw/decoded files for diagnosis; continue independent shards.

    manifest["errors"] = errors
    manifest["completed_at_unix"] = int(time.time())
    atomic_json(manifest_path, manifest)
    decoded_count = sum(
        1 for item in manifest["entries"].values()
        if item.get("status") in ("decoded_and_listed", "already_staged")
    )
    print(f"staged-or-validated={decoded_count}/36 errors={len(errors)} manifest={manifest_path}")
    return 2 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())