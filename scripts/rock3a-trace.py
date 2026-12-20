#!/usr/bin/env python3
"""One external-DTB boot attempt; collect the results and restore the DTB boot script on the Mac."""
import argparse
import hashlib
import os
from pathlib import Path
import plistlib
import runpy
import secrets
import struct
import subprocess
import sys
import tempfile
import zlib

HERE = Path(__file__).resolve().parent
BOARD = runpy.run_path(str(HERE/'rock3a-power.py'))
MARKERS = ('START.BIN', 'UUID.BIN', 'KERNEL.BIN', 'RAM.DTB', 'READY.BIN', 'RETURN.BIN')
RESULTS = (
    'Kein Nachweis. Bootpfad, Skriptstart und FAT-Schreibunterstützung sind offen.',
    'Skript gestartet. Kein Nachweis für die UUID von Partition 2.',
    'UUID gelesen. Kein Nachweis für die vollständige Größe des Kernel-Images.',
    'Kernel in erwarteter Länge geladen. Keine bestätigte DTB-Rückkopie.',
    'Original-DTB im RAM bestätigt. FDT-Vorbereitung nicht bestätigt.',
    'Original-DTB im RAM bestätigt, fdt addr und resize erfolgreich. Unmittelbar vor booti; kein Kernel-Nachweis.',
    'Original-DTB im RAM bestätigt. booti ist zum Skript zurückgekehrt.',
)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def script(run):
    if len(run) != 8 or not run.startswith('R') or any(c not in '0123456789ABCDEF' for c in run[1:]):
        raise ValueError('Ungültiger Testname')
    template = HERE/'rock3a-trace.cmd'
    if not template.exists():
        template = HERE.parent/'config/rock3a-trace.cmd'
    text = template.read_bytes().replace(b'@RUN@', run.encode('ascii'))
    data = struct.pack('>II', len(text), 0) + text
    # mkimage -A arm -O linux -T script -C none; match the known Armbian script header.
    header = struct.pack('>7I4B32s', 0x27051956, 0, 0, len(data), 0, 0, zlib.crc32(data), 5, 2, 6, 0, b'')
    return header[:4] + struct.pack('>I', zlib.crc32(header)) + header[8:] + data


def read_file(path, limit):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > limit:
        raise ValueError(f'Fehlende oder ungültige Datei: {path.name}')
    return path.read_bytes()


def save(path, data):
    with path.open('xb') as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    if read_file(path, len(data)) != data:
        raise ValueError(f'Rücklesen fehlgeschlagen: {path.name}')


def report(folder, token):
    if folder.is_symlink() or not folder.is_dir() or read_file(folder/'TOKEN.BIN', 32) != token:
        raise ValueError('Testordner fehlt oder gehört nicht zu diesem Lauf.')
    count = 0
    for i, marker in enumerate(MARKERS):
        path = folder/marker
        if not path.exists():
            continue
        if i != count:
            raise ValueError('Lücke in den Nachweisen. Keine sichere Reihenfolge.')
        if marker == 'RAM.DTB':
            if digest(read_file(path, 63792)) != BOARD['DTB_HASH']:
                raise ValueError('DTB-Rückkopie stimmt NICHT mit der Armbian-DTB überein.')
        elif read_file(path, 32) != token:
            raise ValueError(f'{marker}: falsche Testkennung')
        count += 1
    return RESULTS[count]


def switch(root, folder, mode, uid, recheck):
    if folder.stat().st_dev == root.stat().st_dev:
        raise ValueError('Helfer vom Mac ausführen, nicht von BOOT.')
    state = folder/'lauf.txt'
    if mode == 'start':
        if state.exists():
            raise ValueError('Bereits vorbereitet. Zum Auslesen: python3 -I run.py lesen')
        old = BOARD['check_files'](root)
        if digest(old) != BOARD['SCRIPTS']['dtb']:
            raise ValueError('Nur für das vorhandene externe DTB-Profil.')
        dtb = root/'dtb'/'rockchip'/BOARD['DTB']
        if (dtb.parent.is_symlink() or dtb.parent.parent.is_symlink() or
                digest(read_file(dtb, 63792)) != BOARD['DTB_HASH']):
            raise ValueError('Externe Armbian-DTB auf der SSD fehlt oder weicht ab.')
        name = 'R' + secrets.token_hex(4)[:7].upper()
        token = secrets.token_bytes(32)
        new = script(name)
        if recheck() != root:
            raise ValueError('SSD gewechselt.')
        (root/name).mkdir()
        save(root/name/'TOKEN.BIN', token)
        backup = Path(tempfile.mkdtemp(dir=folder, prefix='backup-'))
        save(backup/'boot.scr', old)
        save(state, f'{uid} {name} {token.hex()} {digest(new)} {backup.name}\n'.encode())
        BOARD['replace_script'](root, old, new, recheck)
        print('Einmaliger Nachweis vorbereitet:', name)
    else:
        saved, name, key, expected, backup = read_file(state, 512).decode().split()
        if saved != uid or Path(backup).name != backup or not backup.startswith('backup-'):
            raise ValueError('Falsche SSD oder ungültige Sicherung.')
        if digest(script(name)) != expected:
            raise ValueError('Testvorlage weicht ab.')
        old = read_file(folder/backup/'boot.scr', 65536)
        if digest(old) != BOARD['SCRIPTS']['dtb']:
            raise ValueError('Sicherung ungültig.')
        current = read_file(root/'boot.scr', 65536)
        if current == old:
            print('DTB-Profil bereits aktiv.')
        elif digest(current) == expected:
            if recheck() != root:
                raise ValueError('SSD gewechselt.')
            BOARD['replace_script'](root, current, old, recheck)
            print('Bisheriges DTB-Profil wiederhergestellt und geprüft.')
        else:
            raise ValueError('Unbekannte boot.scr; kein Überschreiben.')
        try:
            print(name, report(root/name, bytes.fromhex(key)))
        except (ValueError, OSError) as exc:
            print('Nicht auswertbar:', exc)
        print('Nachweise bleiben in BOOT/' + name + '. Keine weiteren Kopiervorgänge nötig.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=['start', 'lesen'])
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
    if not os.access(root, os.W_OK):
        raise ValueError('BOOT nicht beschreibbar.')
    switch(root, HERE, args.mode, uid, recheck)
    if recheck() != root:
        raise ValueError('SSD gewechselt.')
    subprocess.run([tool, 'eject', disk], check=True, timeout=60)
    print('SSD ausgeworfen.')


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        sys.exit(f'Abbruch: {exc}. Nicht ohne sicheres Auswerfen abziehen.')
