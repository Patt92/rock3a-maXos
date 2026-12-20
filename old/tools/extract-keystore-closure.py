#!/usr/bin/env python3
"""Stage genuine Catalina key-store dependencies absent from an existing profile.

Uses the authenticated Core CPIO index; preserves every original bundle byte.
Architecture-specific library dictionaries override the generic dictionary,
matching plktool's CFBundleGetValueForInfoDictionaryKeyForPlatform behavior.
"""
from pathlib import Path
import argparse
import hashlib
import json
import plistlib
import stat
import shutil

root = Path(__file__).resolve().parent.parent
p = argparse.ArgumentParser()
p.add_argument('--profile-command-file', required=True, type=Path)
a = p.parse_args()
provided = set()
for line in a.profile_command_file.read_text().splitlines():
    bundle = Path(line)
    if bundle.suffix == '.kext':
        provided.add(plistlib.loads((bundle/'Contents/Info.plist').read_bytes())['CFBundleIdentifier'])
prefix = './System/Library/Extensions/'
entries = []
bundles = {}
stage = root/'build/apple-keystore-inputs'
with (root/'build/catalina-CorePayload.cpio').open('rb') as source:
    for line in (root/'logs/catalina-core-cpio-inventory.jsonl').open():
        e = json.loads(line)
        if not e['name'].startswith(prefix):
            continue
        entries.append(e)
        if not e['name'].endswith('.kext/Contents/Info.plist'):
            continue
        source.seek(e['data_offset'])
        info = plistlib.loads(source.read(e['size']))
        identifier = info.get('CFBundleIdentifier')
        if identifier:
            if identifier in bundles:
                raise ValueError('Duplicate original identifier: '+identifier)
            bundles[identifier] = (e['name'].removesuffix('/Contents/Info.plist'), info)
    selected = {}
    pending = ['com.apple.driver.AppleKeyStore']
    while pending:
        identifier = pending.pop()
        if identifier in provided or identifier in selected:
            continue
        if identifier not in bundles:
            raise ValueError('Missing original dependency: '+identifier)
        name, info = bundles[identifier]
        dependencies = info.get('OSBundleLibraries_x86_64', info.get('OSBundleLibraries', {}))
        selected[identifier] = {'archive_path': name, 'version': info['CFBundleVersion'],
                                'dependencies': dependencies}
        pending.extend(dependencies)
    files = []
    for e in entries:
        if not any(e['name'] == b['archive_path'] or e['name'].startswith(b['archive_path']+'/')
                   for b in selected.values()):
            continue
        relative = Path(e['name'].removeprefix(prefix))
        if '..' in relative.parts or relative.is_absolute():
            raise ValueError('Unsafe indexed path')
        target = stage/relative
        mode = int(e['mode'], 8)
        if stat.S_ISDIR(mode):
            target.mkdir(parents=True, exist_ok=True)
        elif stat.S_ISREG(mode):
            source.seek(e['data_offset'])
            data = source.read(e['size'])
            if len(data) != e['size']:
                raise ValueError('Truncated indexed file')
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.exists() and target.read_bytes() != data:
                raise ValueError('Refusing to overwrite altered staged file: '+str(target))
            target.write_bytes(data)
            target.chmod(mode & 0o777)
            files.append({'path': str(target.relative_to(root)), 'bytes': len(data),
                          'sha256': hashlib.sha256(data).hexdigest()})
        else:
            raise ValueError('Unexpected indexed bundle entry type: '+e['name'])
# plktool assumes flat plugin bundles whenever its *path* contains PlugIns.
# Give selected bundles ordinary top-level paths without changing their bytes.
for identifier, bundle in selected.items():
    original = stage/Path(bundle['archive_path'].removeprefix(prefix))
    target = root/'build/apple-keystore-link-inputs'/original.name
    shutil.copytree(original, target, dirs_exist_ok=True)
    bundle['link_path'] = str(target.relative_to(root))
    for source_file in original.rglob('*'):
        if source_file.is_file():
            copied = target/source_file.relative_to(original)
            if copied.read_bytes() != source_file.read_bytes():
                raise ValueError('Changed bytes in link staging')
manifest = {'source': 'authenticated original Catalina19H15 Core CPIO',
            'profile_command_file': str(a.profile_command_file),
            'provided': sorted(provided), 'selected': selected, 'files': files}
(root/'logs/apple-keystore-closure.json').write_text(json.dumps(manifest, indent=2))
print(json.dumps(selected, indent=2))
