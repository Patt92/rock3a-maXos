#!/usr/bin/env python3
"""Stage Monterey OTA shards and native tools for the Catalina VM transfer disk."""
from pathlib import Path
import json
import os
import shutil
import time

ROOT = Path('/mnt/build/ravynOS')
MANIFEST = ROOT / 'build/monterey-payload-decoded/decode-manifest.json'
STAGING = ROOT / 'build/monterey-root-staging'
OUT = ROOT / 'build/monterey-transfer-stage'
manifest = json.loads(MANIFEST.read_text())
entries = manifest['entries']
if len(entries) != 36:
    raise SystemExit(f'expected 36 OTA shards, found {len(entries)}')
OUT.mkdir(parents=True, exist_ok=True)
for subdir in ('payload', 'tools', 'metadata'):
    (OUT / subdir).mkdir(exist_ok=True)
files = []
for name, item in sorted(entries.items()):
    source = Path(item.get('decoded_path') or (Path(manifest['output']) / f'{name}.aar'))
    expected = int(item['decoded_size'])
    if not source.is_file() or source.stat().st_size != expected:
        raise SystemExit(f'missing or size mismatch: {name}: {source}')
    dest = OUT / 'payload' / f'{name}.aar'
    if dest.exists():
        if dest.stat().st_size != expected:
            raise SystemExit(f'existing staged file has wrong size: {dest}')
    else:
        os.link(source, dest)
    files.append({'path': str(dest.relative_to(OUT)), 'size': expected, 'source': str(source)})

binary = ROOT / 'build/neoaa-darwin19/neoaa'
if not binary.is_file():
    raise SystemExit(f'missing Darwin extractor: {binary}')
(dest := OUT / 'tools/neoaa')
if not dest.exists():
    shutil.copy2(binary, dest)
elif dest.stat().st_size != binary.stat().st_size:
    raise SystemExit(f'existing extractor has wrong size: {dest}')
metadata = [
    STAGING / 'ota-metadata/links.txt',
    STAGING / 'ota-metadata/firmlinks_payload',
    STAGING / 'ota-metadata/post.bom',
    STAGING / 'payload-layout-audit.json',
    STAGING / 'payload-pathset-compare.json',
    MANIFEST,
]
for source in metadata:
    if not source.is_file():
        raise SystemExit(f'missing metadata input: {source}')
    dest = OUT / 'metadata' / source.name
    if not dest.exists():
        shutil.copy2(source, dest)
    elif dest.stat().st_size != source.stat().st_size:
        raise SystemExit(f'existing metadata has wrong size: {dest}')
    files.append({'path': f'metadata/{source.name}', 'size': source.stat().st_size, 'source': str(source)})
files.append({'path': 'tools/neoaa', 'size': binary.stat().st_size, 'source': str(binary)})
report = {'created_unix': int(time.time()), 'shard_count': 36, 'payload_bytes': sum(f['size'] for f in files if f['path'].startswith('payload/')), 'files': files}
(OUT / 'transfer-manifest.json').write_text(json.dumps(report, indent=2) + '\n')
print(f'staged {len(files)} files; payload bytes={report["payload_bytes"]}; total bytes={sum(f["size"] for f in files)}')
