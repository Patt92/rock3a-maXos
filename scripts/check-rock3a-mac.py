#!/usr/bin/env python3
"""Read-only inspection of a mounted ROCK 3A EFI partition on macOS. No mounting or writes."""
import argparse
import hashlib
from pathlib import Path
import plistlib
import re
import subprocess
import sys
import uuid

OLD = '95bec279c80244e46afcdc15c296a8152bfe24354824e152bb1db6bdd5c4f3dc'


def diskutil(*args):
    result = subprocess.run(['/usr/sbin/diskutil', *args], capture_output=True, check=True, timeout=20)
    return plistlib.loads(result.stdout)


def boot_volume(part, run=diskutil):
    if not re.fullmatch(r'disk[0-9]+s1', part):
        raise ValueError('Erste Partition angeben, z. B. disk39s1, nicht das ganze Laufwerk.')
    disk = part[:-2]
    info = run('info', '-plist', disk)
    if (info.get('DeviceIdentifier') != disk or info.get('Internal') is not False or
            info.get('VirtualOrPhysical') != 'Physical' or not info.get('WholeDisk')):
        raise ValueError('Kein externes physisches Laufwerk.')
    table = run('list', '-plist', disk)['AllDisksAndPartitions']
    matches = [item for item in table if item['DeviceIdentifier'] == disk]
    if len(matches) != 1 or matches[0].get('Content') != 'GUID_partition_scheme':
        raise ValueError('Keine eindeutige GPT.')
    entries = matches[0]['Partitions']
    expected = [(disk+'s1', 'EFI'), (disk+'s2', 'Apple_APFS'), (disk+'s3', 'Apple_APFS_ISC')]
    if [(p['DeviceIdentifier'], p['Content']) for p in entries] != expected:
        raise ValueError('Layout passt nicht: EFI, APFS und APFS_ISC erwartet.')
    boot = run('info', '-plist', part)
    if boot.get('DeviceIdentifier') != part or boot.get('ParentWholeDisk') != disk:
        raise ValueError('BOOT gehört nicht zur ausgewählten SSD.')
    if not boot.get('MountPoint'):
        raise ValueError(f'Nicht eingehängt. Nach Kontrolle der SSD: diskutil mount readOnly {part}')
    root = Path(boot['MountPoint'])
    if not root.is_absolute() or not root.is_mount() or run('info', '-plist', str(root)).get('DeviceIdentifier') != part:
        raise ValueError('Einhängepunkt stimmt nicht mit der Partition überein.')
    system = run('info', '-plist', disk+'s2')
    if system.get('DeviceIdentifier') != disk+'s2':
        raise ValueError('Falsche Systempartition.')
    return root, uuid.UUID(system['DiskUUID'])


def digest(path, limit):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > limit:
        return None
    h = hashlib.sha256()
    with path.open('rb') as src:
        for chunk in iter(lambda: src.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def inspect(root, system_id, reference):
    results = []
    script = digest(root/'boot.scr', 65536)
    if script == OLD:
        results.append('boot.scr: ALTE FEHLERHAFTE VERSION (1166 Bytes)')
    elif script and script == digest(reference/'normal/boot.scr', 65536):
        results.append('boot.scr: korrigierte Version')
    elif script and script == digest(reference/'led-test/boot.scr', 65536):
        results.append('boot.scr: LED-Test, startet kein macOS')
    else:
        results.append('boot.scr: fehlt oder unbekannte Version')
    expected = (reference/'normal/SHA256SUMS').read_text().splitlines()
    kernel_hash, = [line.split()[0] for line in expected if line.split()[1:] == ['malum_rock3a.img']]
    kernel_ok = digest(root/'malum_rock3a.img', 96 << 20) == kernel_hash
    results.append('Kernel: ' + ('passt' if kernel_ok else 'fehlt oder weicht ab'))
    cmd = root/'cmdline.txt'
    if cmd.is_file() and not cmd.is_symlink() and cmd.stat().st_size <= 4096:
        match = cmd.read_text().strip().upper() == f'root=PARTUUID={system_id}'.upper()
        results.append('cmdline.txt: ' + ('passt zu s2' if match else 'abweichend (U-Boot liest s2 direkt)'))
    for name in ('boot.scr.uimg', 'boot/boot.scr', 'extlinux/extlinux.conf', 'boot/extlinux/extlinux.conf',
                 'EFI/BOOT/BOOTAA64.EFI', 'armbianEnv.txt'):
        if (root/name).is_file():
            results.append('Weiterer möglicher Bootpfad: ' + name)
    return results


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('partition', help='diskNs1')
    args = parser.parse_args()
    try:
        if sys.platform != 'darwin':
            raise ValueError('Auf dem Mac ausführen.')
        mount, guid = boot_volume(args.partition)
        print(f'{args.partition}: {mount} (nur gelesen)')
        for result in inspect(mount, guid, Path(__file__).resolve().parent):
            print(result)
    except (ValueError, KeyError, OSError, subprocess.SubprocessError) as exc:
        sys.exit(f'Prüfung abgebrochen: {exc}')
