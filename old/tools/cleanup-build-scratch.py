#!/usr/bin/env python3
"""Review and optionally remove two reproducible ravynOS build files."""
import argparse
import hashlib
import json
from pathlib import Path
import stat
import subprocess

ROOT = Path('/mnt/build/ravynOS')
CPIO = ROOT / 'build/catalina-CorePayload.cpio'
TRANSFER = ROOT / 'build/monterey-transfer-media/monterey-transfer.raw'
CPIO_DIGEST = '6c420e7427823393f355d9a05fb2433720edb6a40e8a36c26214a990cccce80a'
GIB = 1024 ** 3


def regular_file(path):
    if not path.is_relative_to(ROOT) or path.resolve(strict=True) != path:
        raise ValueError(f'Unexpected file location {path}')
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_dev != ROOT.stat().st_dev:
        raise ValueError(f'Expected a regular file on the build volume at {path}')
    return info


def verify_cpio(apply):
    package = ROOT / 'build/catalina-installer/InstallESD/Packages/Core.pkg'
    decoder = ROOT / 'tools/extract-core-pbzx.py'
    report_path = ROOT / 'logs/catalina-core-payload-verification.json'
    regular_file(decoder)
    regular_file(report_path)
    report = json.loads(report_path.read_text())
    if (report['output'], report['cpio_bytes'], report['cpio_sha256']) != (
            str(CPIO), 15340583936, CPIO_DIGEST):
        raise ValueError('Catalina decoded archive does not match its build report')
    if regular_file(package).st_size != 7499616608:
        raise ValueError('The retained Catalina Core.pkg has an unexpected size')
    with package.open('rb') as source:
        if source.read(4) != b'xar!':
            raise ValueError('The retained Catalina Core.pkg is unreadable')
    with CPIO.open('rb') as source:
        if source.read(6) != b'070707':
            raise ValueError('The decoded Catalina archive has an unexpected format')
        if apply:
            source.seek(0)
            if hashlib.file_digest(source, 'sha256').hexdigest() != CPIO_DIGEST:
                raise ValueError('The decoded Catalina archive has changed')


def verify_transfer():
    stage = ROOT / 'build/monterey-transfer-stage'
    manifest_path = stage / 'transfer-manifest.json'
    regular_file(ROOT / 'tools/make-monterey-transfer-disk.py')
    regular_file(manifest_path)
    manifest = json.loads(manifest_path.read_text())
    files = manifest['files']
    if manifest['shard_count'] != 36 or len(files) != 43:
        raise ValueError('Unexpected Monterey transfer staging manifest')
    expected = {'payload': set(), 'metadata': set(), 'tools': set()}
    for entry in files:
        relative = Path(entry['path'])
        if len(relative.parts) != 2 or relative.parts[0] not in expected:
            raise ValueError(f'Unexpected staging path {relative}')
        if regular_file(stage / relative).st_size != entry['size']:
            raise ValueError(f'Monterey transfer staging input has changed {relative}')
        expected[relative.parts[0]].add(relative.name.casefold())
    if len(expected['payload']) != 36:
        raise ValueError('The Monterey staging inputs are incomplete')
    expected[''] = {'payload', 'metadata', 'tools', 'transfer-manifest.json'}
    for directory, names in expected.items():
        listing = subprocess.check_output([
            'mdir', '-b', '-i', f'{TRANSFER}@@1048576', f'::/MONTEREY/{directory}'
        ], text=True)
        actual = {Path(line.rstrip('/')).name.casefold() for line in listing.splitlines()}
        if actual != names:
            raise ValueError(f'Monterey transfer disk has unexpected entries in {directory or "its root"}')


def in_use(path):
    attached = subprocess.check_output(['losetup', '-j', path], text=True)
    result = subprocess.run(['fuser', '-s', '-I', path], capture_output=True)
    if result.returncode not in (0, 1) or result.stderr:
        raise ValueError(f'Could not check for open files at {path}')
    return bool(attached.strip()) or result.returncode == 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', action='store_true', help='Remove the reviewed files')
    args = parser.parse_args()
    if ROOT.resolve(strict=True) != ROOT or not ROOT.is_dir():
        raise SystemExit(f'Unexpected build workspace {ROOT}')
    available = []
    for path, size, verify in (
        (CPIO, 15340583936, lambda: verify_cpio(args.apply)),
        (TRANSFER, 40 * GIB, verify_transfer),
    ):
        try:
            info = regular_file(path)
            if info.st_size != size or info.st_nlink != 1:
                raise ValueError('The file has an unexpected size or is shared through hard links')
            if in_use(path):
                raise ValueError('The file is currently in use')
            verify()
            available.append((path, info))
        except FileNotFoundError as error:
            print(f'SKIP {path} ({error})')
        except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
            print(f'SKIP {path} ({error})')

    for path, info in available:
        print(f'{info.st_blocks * 512 / GIB:6.2f} GiB  {path}', flush=True)
    total = sum(info.st_blocks * 512 for _, info in available)
    if not args.apply:
        print(f'Dry run. {total / GIB:.2f} GiB allocated. Add --apply to remove the listed files.')
        return

    reclaimed = 0
    for path, original in available:
        info = regular_file(path)
        fingerprint = lambda entry: (entry.st_dev, entry.st_ino, entry.st_size, entry.st_mtime_ns, entry.st_nlink)
        if fingerprint(info) != fingerprint(original) or in_use(path):
            print(f'SKIP {path} (changed since verification)')
            continue
        path.unlink()
        reclaimed += info.st_blocks * 512
        if path == TRANSFER and not any(path.parent.iterdir()):
            path.parent.rmdir()
    print(f'Removed files accounting for {reclaimed / GIB:.2f} GiB of allocated space.')


if __name__ == '__main__':
    main()
