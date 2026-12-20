#!/usr/bin/env python3
"""Install a known boot profile only on the matching external Malum SSD."""
import argparse
import hashlib
import os
from pathlib import Path
import plistlib
import re
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
KERNEL = '1f7c1b88286f265187177ad1109a132ed3d9538e668dcbb1bcea7dcc7c8ed99d'
DTB = 'rk3568-rock-3a.dtb'
DTB_HASH = '3358ce753bd08f5e2591fd2f379f38859c3e218d51a20ba6a99a186138bd04db'
SCRIPTS = {
    'dtb': 'a3831192f35ce06a4f10d9b6ed1803e326e22d349b4f57691335054cee5c438d',
    'normal': '466be112d47ecd6f7edbfa3cd18ec78a00cc025990659e5ddc3a5a54900c6148',
    'test': 'e39fa269a2b03390c454bf76854e8dd9bbf54c0249e178b35a5153ddfe5a741d',
    'led': '9216b45540651c92f5a9f9fe09aa4edb265d42dcea78ae144a56dc2e2d940483',
    'old': '95bec279c80244e46afcdc15c296a8152bfe24354824e152bb1db6bdd5c4f3dc',
}


def info(name):
    return plistlib.loads(subprocess.check_output(['/usr/sbin/diskutil', 'info', '-plist', name], timeout=20))


def select(disks):
    matches = []
    for disk in disks:
        name = disk.get('DeviceIdentifier', '')
        if not re.fullmatch(r'disk[0-9]+', name) or disk.get('Content') != 'GUID_partition_scheme':
            continue
        if not 510_000_000_000 <= disk.get('Size', 0) <= 514_000_000_000:
            continue
        parts = disk.get('Partitions', [])
        if [(p['DeviceIdentifier'], p['Content']) for p in parts] == [
                (name+'s1', 'EFI'), (name+'s2', 'Apple_APFS'), (name+'s3', 'Apple_APFS_ISC')]:
            matches.append(name)
    if len(matches) != 1:
        raise ValueError('Keine eindeutige externe 512-GB-SSD mit Malum-Layout. Nichts kopiert.')
    return matches[0]


def identify(disk):
    d = info(disk)
    if (d.get('DeviceIdentifier') != disk or d.get('Internal') is not False or
            d.get('VirtualOrPhysical') != 'Physical' or not d.get('WholeDisk') or
            not 510_000_000_000 <= d.get('TotalSize', 0) <= 514_000_000_000):
        raise ValueError('Kein passendes externes physisches Laufwerk.')
    boot = info(disk+'s1')
    if (boot.get('ParentWholeDisk') != disk or boot.get('DeviceIdentifier') != disk+'s1' or
            boot.get('Content') != 'EFI' or not boot.get('DiskUUID')):
        raise ValueError('Unerwartete EFI-Partition.')
    return boot


def check_mount(disk, uid):
    boot = identify(disk)
    if boot['DiskUUID'] != uid or not boot.get('MountPoint'):
        raise ValueError('Partition gewechselt oder nicht eingehängt.')
    root = Path(boot['MountPoint'])
    if (not root.is_absolute() or not root.is_mount() or root.is_symlink() or
            info(str(root)).get('DeviceIdentifier') != disk+'s1'):
        raise ValueError('Einhängepunkt nicht eindeutig.')
    return root


def check_files(root):
    kernel = root/'malum_rock3a.img'
    current = root/'boot.scr'
    if kernel.is_symlink() or not kernel.is_file() or kernel.stat().st_size != 82219008:
        raise ValueError('Malum-Kernel fehlt oder Größe stimmt nicht.')
    h = hashlib.sha256()
    with kernel.open('rb') as src:
        for chunk in iter(lambda: src.read(1048576), b''):
            h.update(chunk)
    if h.hexdigest() != KERNEL:
        raise ValueError('Kernel-Prüfsumme stimmt nicht.')
    if current.is_symlink() or not current.is_file() or current.stat().st_size > 65536:
        raise ValueError('Keine passende boot.scr.')
    old = current.read_bytes()
    if hashlib.sha256(old).hexdigest() not in SCRIPTS.values():
        raise ValueError('Unbekannte boot.scr, kein Überschreiben.')
    for other in ('boot.scr.uimg', 'boot/boot.scr', 'extlinux/extlinux.conf', 'boot/extlinux/extlinux.conf'):
        if (root/other).exists():
            raise ValueError(f'Konkurrierender Bootpfad: {other}. Nichts kopiert.')
    return old


def replace_script(root, old, new, recheck):
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(dir=root, prefix='r3-', suffix='.tmp', delete=False) as f:
            tmp = Path(f.name)
            f.write(new)
            f.flush()
            os.fsync(f.fileno())
        target = root/'boot.scr'
        if tmp.read_bytes() != new or recheck() != root or target.read_bytes() != old:
            raise ValueError('Datei oder Laufwerk gewechselt. Abbruch.')
        os.replace(tmp, target)
        tmp = None
        if target.read_bytes() != new:
            raise ValueError('Lesekontrolle fehlgeschlagen.')
    finally:
        if tmp is not None and recheck() == root:
            tmp.unlink(missing_ok=True)


def install_dtb(root, data, recheck):
    # Install first, before enabling the script. Existing user-supplied DTBs are never overwritten.
    if hashlib.sha256(data).hexdigest() != DTB_HASH:
        raise ValueError('Falsche DTB-Prüfsumme.')
    folder = root
    for name in ('dtb', 'rockchip'):
        folder = folder/name
        if folder.is_symlink() or recheck() != root:
            raise ValueError('Unsicherer DTB-Pfad oder Laufwerk gewechselt.')
        folder.mkdir(exist_ok=True)
    target = folder/DTB
    if target.is_symlink() or recheck() != root:
        raise ValueError('Unsicheres DTB-Ziel.')
    if not target.exists():
        try:
            with target.open('xb') as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
        except FileExistsError:
            raise ValueError('DTB-Ziel wurde zwischenzeitlich belegt.') from None
    if not target.is_file() or target.stat().st_size != len(data) or target.read_bytes() != data:
        raise ValueError('Abweichende DTB im Ziel. Bootskript bleibt unverändert.')
    print('Armbian-DTB geprüft:', target)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=[mode for mode in ('dtb', 'normal', 'test') if (HERE/(mode+'.scr')).is_file()])
    mode = parser.parse_args().mode
    if sys.platform != 'darwin':
        raise ValueError('Nur am Mac ausführen.')
    new = (HERE/(mode+'.scr')).read_bytes()
    if hashlib.sha256(new).hexdigest() != SCRIPTS[mode]:
        raise ValueError('Quelldatei nicht intakt.')
    tool = '/usr/sbin/diskutil'
    disks = plistlib.loads(subprocess.check_output([tool, 'list', '-plist'], timeout=20))
    disk = select(disks['AllDisksAndPartitions'])
    boot = identify(disk)
    uid = boot['DiskUUID']
    if not boot.get('MountPoint'):
        subprocess.run(['/usr/bin/sudo', tool, 'mount', disk+'s1'], check=True, timeout=120)
    root = check_mount(disk, uid)
    old = check_files(root)
    if HERE.stat().st_dev == root.stat().st_dev:
        raise ValueError('Bitte vom Mac ausführen, nicht von der EFI-Partition.')
    if not os.access(root, os.W_OK):
        raise ValueError('BOOT nicht beschreibbar. Keine Dateien ersetzt.')
    if old != new:
        backup = Path(tempfile.mkdtemp(dir=HERE, prefix='backup-'))/'boot.scr'
        backup.write_bytes(old)
        if backup.read_bytes() != old:
            raise ValueError('Sicherung fehlgeschlagen.')
        print('Sicherung:', backup)
        if check_mount(disk, uid) != root:
            raise ValueError('Laufwerk gewechselt.')
    if mode == 'dtb':
        install_dtb(root, (HERE/DTB).read_bytes(), lambda: check_mount(disk, uid))
    if old != new:
        if check_mount(disk, uid) != root:
            raise ValueError('Laufwerk gewechselt.')
        replace_script(root, old, new, lambda: check_mount(disk, uid))
    print(f'{disk}s1: boot.scr ({mode}) durch Rücklesen geprüft.')
    if check_mount(disk, uid) != root:
        raise ValueError('Laufwerk gewechselt, nicht ausgeworfen.')
    print('Sicher auswerfen:', disk)
    subprocess.run([tool, 'eject', disk], check=True, timeout=60)


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        sys.exit(f'Abbruch: {error}. Bei fehlgeschlagenem Auswerfen nicht abziehen oder erzwingen.')
