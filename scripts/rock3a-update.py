#!/usr/bin/env python3
"""Switch the verified external-DTB build between two local boot images. No raw disk writes."""
import argparse
import gzip
import hashlib
import os
from pathlib import Path
import plistlib
import runpy
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
BOARD = runpy.run_path(str(HERE/'rock3a-power.py'))
FIX = 'R3FIX1.IMG'
SIZE = 82219072
SHA = 'd5a6ee1edc5e4c42327d936a75fb68152552a6a16eb7a69586473b4e4744c7b3'
FIX_SCRIPT = '16eb2521433f6eb024b9c553c5335c614d5c910a01389de2e90757326c1bb748'
BOARD['SCRIPTS']['fix'] = FIX_SCRIPT


def verify(path, expected, size):
    if path.is_symlink() or not path.is_file() or path.stat().st_size != size:
        raise ValueError(f'Fehlende oder unerwartete Datei: {path.name}')
    sha = hashlib.sha256()
    with path.open('rb') as src:
        for chunk in iter(lambda: src.read(1048576), b''):
            sha.update(chunk)
    if sha.hexdigest() != expected:
        raise ValueError(f'Falsche Prüfsumme: {path.name}')


def stage(root, package, recheck):
    target = root/FIX
    if target.exists() or target.is_symlink():
        verify(target, SHA, SIZE)
        return
    if shutil.disk_usage(root).free < SIZE + 2 * 1024**2:
        raise ValueError('Zu wenig freier Platz auf BOOT; nichts löschen oder formatieren.')
    tmp = None
    try:
        with gzip.open(package/(FIX+'.gz'), 'rb') as src, tempfile.NamedTemporaryFile(
                dir=root, prefix='r3-', suffix='.tmp', delete=False) as dst:
            tmp = Path(dst.name)
            for block in iter(lambda: src.read(1048576), b''):
                if dst.tell() + len(block) > SIZE:
                    raise ValueError('Image zu groß.')
                dst.write(block)
            dst.flush()
            os.fsync(dst.fileno())
        verify(tmp, SHA, SIZE)
        if recheck() != root or target.exists() or target.is_symlink():
            raise ValueError('Ziel hat sich geändert.')
        tmp.rename(target)
        tmp = None
        verify(target, SHA, SIZE)
    finally:
        if tmp is not None and recheck() == root:
            tmp.unlink(missing_ok=True)


def switch(root, package, mode, recheck):
    old = BOARD['check_files'](root)
    if hashlib.sha256(old).hexdigest() not in (FIX_SCRIPT, BOARD['SCRIPTS']['dtb']):
        raise ValueError('Nur mit aktivem Armbian-DTB-Profil oder Fix 1 verwenden.')
    dtb = root/'dtb'/'rockchip'/BOARD['DTB']
    if dtb.parent.parent.is_symlink() or dtb.parent.is_symlink():
        raise ValueError('Ungültiger dtb-Ordner.')
    verify(dtb, BOARD['DTB_HASH'], 63792)
    new = package/(mode+'.scr')
    verify(new, FIX_SCRIPT if mode == 'fix' else BOARD['SCRIPTS']['dtb'], 1261 if mode == 'fix' else 1267)
    data = new.read_bytes()
    if recheck() != root:
        raise ValueError('Datenträger gewechselt.')
    if mode == 'fix':
        stage(root, package, recheck)
    if old != data:
        backup = Path(tempfile.mkdtemp(dir=package, prefix='backup-'))/'boot.scr'
        backup.write_bytes(old)
        if backup.read_bytes() != old or recheck() != root:
            raise ValueError('Sicherung oder Laufwerksprüfung fehlgeschlagen.')
        print('Sicherung:', backup)
        BOARD['replace_script'](root, old, data, recheck)
    if recheck() != root or (root/'boot.scr').read_bytes() != data:
        raise ValueError('Lesekontrolle fehlgeschlagen.')
    print('Bootprofil geprüft:', mode, '– alter Kernel und DTB unverändert.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=('fix', 'original'))
    args = parser.parse_args()
    if sys.platform != 'darwin' or os.geteuid() == 0:
        raise ValueError('Auf dem Mac ohne sudo starten. Nur der Mount fordert ggf. das Passwort an.')
    tool = '/usr/sbin/diskutil'
    disks = plistlib.loads(subprocess.check_output([tool, 'list', '-plist'], timeout=20))
    disk = BOARD['select'](disks['AllDisksAndPartitions'])
    boot = BOARD['identify'](disk)
    uid = boot['DiskUUID']
    if not boot.get('MountPoint'):
        subprocess.run(['/usr/bin/sudo', tool, 'mount', disk+'s1'], check=True, timeout=120)

    def recheck():
        return BOARD['check_mount'](disk, uid)

    root = recheck()
    if HERE.stat().st_dev == root.stat().st_dev or not os.access(root, os.W_OK):
        raise ValueError('BOOT nicht beschreibbar oder Paket liegt auf BOOT selbst.')
    switch(root, HERE, args.mode, recheck)
    subprocess.run([tool, 'eject', disk], check=True, timeout=60)
    print('SSD ausgeworfen.')


if __name__ == '__main__':
    try:
        main()
    except (OSError, EOFError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        sys.exit(f'Abbruch: {exc}. Nicht ohne sicheres Auswerfen abziehen.')
