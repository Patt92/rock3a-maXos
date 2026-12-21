#!/usr/bin/env python3
"""Read only the mounted diagnostic FAT. Never mount, unmount, write a disk or send data."""
import argparse
import hashlib
from pathlib import Path
import re
import sys
import uuid

STEPS = [('U1START.TXT','Skript läuft'), ('U2INIT.TXT','initramfs geladen'),
         ('U3IMAGE.TXT','Kernel geladen'), ('U4RAM.DTB','DTB aus RAM stimmt mit Bootdatei überein'),
         ('U5BOOTI.TXT','vor booti'), ('U6RETURN.TXT','ACHTUNG: booti kam zurück')]
DT_HASH = '48d9ece89949fd609a6992c5264ca72b422a862643b68893cd627de5f09a2bf6'


def load(root, name, limit=65536):
    p = root
    for part in Path(name).parts:
        p = p / part
        if p.is_symlink():
            raise ValueError(f'Kein regulärer Pfad: {name}')
    if not p.exists():
        return b''
    if not p.is_file() or p.stat().st_size > limit:
        raise ValueError(f'Unerwartete Datei: {name}')
    return p.read_bytes()


def text(root, name):
    return load(root, name, 1048576).decode('utf-8', errors='replace').replace('\x00', '')


def identify(root):
    token = load(root, 'R3ID.TXT', 32)
    if not re.fullmatch(rb'[a-f0-9]{31}\n',token):
        raise ValueError('Kein ROCK-3A-Diagnoselaufwerk.')
    return token


def inspect(root):
    token = identify(root)
    dt = load(root, 'dtb/rockchip/rk3568-rock-3a.dtb', 1 << 20)
    if hashlib.sha256(dt).hexdigest() != DT_HASH:
        raise ValueError('Board-DTB fehlt oder ist nicht die des Diagnose-Images.')
    result = []
    for name, label in STEPS:
        raw = load(root, name, 1 << 20)
        if raw:
            ok = raw == (dt if name.endswith('.DTB') else token)
            result.append(name + ': ' + (label if ok else 'Datei weicht ab'))
    if not result:
        result.append('Keine U-Boot-Marker. Kein Beweis für einen Abbruch: fatwrite ist optional.')
    else:
        result.append('U-Marker haben keine Boot-ID; nach mehreren Versuchen ggf. älter.')
    seen = set()
    for phase in ('K1','K2'):
        data = text(root,phase+'.TXT').splitlines()
        if not data:
            continue
        if len(data)<2 or data[0]!='stage='+phase:
            raise ValueError('Unvollständige '+phase+'-Datei')
        key = str(uuid.UUID(data[1]))
        seen.add(key)
        result.append(f'{phase} {key[:8]}: ' + ('Linux initramfs aktiv' if phase=='K1' else 'Root-Mount passiert'))
    latest = text(root,'LAST.TXT').strip()
    if not latest:
        result.append('Keine systemd-Aufzeichnung gefunden.')
        return result
    if not re.fullmatch(r'[0-9a-f]{8}',latest):
        raise ValueError('Ungültige Boot-ID in LAST.TXT')
    base = 'LOGS/'+latest+'/'
    available = []
    for stage in ('00','05','20','60','120','180'):
        sample = text(root,base+'S'+stage+'.TXT')
        if not sample:
            continue
        lines = sample.splitlines()
        if len(lines)<3 or not lines[0].startswith('Boot ID: ') or lines[1]!='Sample: '+stage:
            raise ValueError('Unvollständiger Messpunkt '+stage)
        key = str(uuid.UUID(lines[0][9:]))
        if not key.startswith(latest) or (available and key!=available[0][0]):
            raise ValueError('Widersprüchliche Boot-IDs')
        available.append((key,stage,lines))
    if not available:
        result.append('systemd begann, aber kein vollständiger Messpunkt gefunden.')
        return result
    if seen and seen!={available[-1][0]}:
        result.append('ACHTUNG: Frühe und späte Logs stammen nicht alle vom gleichen Start.')
    result.append('systemd '+latest+': Messpunkte '+', '.join(a[1] for a in available))
    for _,stage,lines in available:
        drm = [line.split('/')[-2]+': '+line.split(': ',1)[-1] for line in lines
               if line.startswith('/sys/class/drm/') and '/status: ' in line]
        if drm:
            result.append('HDMI/DRM '+stage+': '+', '.join(drm))
    lines=available[-1][2]
    result.extend(line for line in lines if line.startswith(('Linux ', 'Radxa ', '/dev/nvme', 'multi-user.target:',
                                                            'SSH:', 'Network:', 'current_link_', 'linux,dummy-virt')))
    if not any('/sys/class/drm/' in line for line in lines):
        result.append('Letzte Messung: kein DRM-Anschluss protokolliert.')
    result.append('Details: '+base+'DMESG.LOG, JOURNAL.LOG, LIVE.DTB und S*.TXT')
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('volume',nargs='?',type=Path)
    path=parser.parse_args().volume
    if path is None:
        paths=[p for p in Path('/Volumes').iterdir() if not p.is_symlink() and (p/'R3ID.TXT').is_file()]
        if len(paths)!=1:
            raise ValueError('Genau eine Diagnose-FAT in /Volumes benötigt. Explizit: python3 -I lesen.py /Volumes/ARMBI_BOOT')
        path=paths[0]
    for line in inspect(path):
        print(''.join(c if c.isprintable() else '?' for c in line))


if __name__=='__main__':
    try:
        main()
    except (ValueError,OSError) as exc:
        sys.exit(f'Auslesen abgebrochen: {exc}')
