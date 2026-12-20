#!/usr/bin/env python3
"""Check Malum v2 on a Mac. Change only the 20-byte logging token and its checksum."""
import argparse
import hashlib
import os
from pathlib import Path
import plistlib
import runpy
import subprocess as sp
import sys
import tempfile
import uuid

HERE = Path(__file__).resolve().parent
DISKUTIL = '/usr/sbin/diskutil'
BASE = 'ba60f615f2ad68b47f1c1231d16c61088e301cd1c0ffc48e75103424bf44c67e'
OLD = b'ROCK3A-MALUM-26B131\n'
NEW = b'ROCK3A-MALUM-26B131-BOOT-V2-LOG\n'
MARKS = [('U1START.TXT', 'Startskript ausgeführt'), ('U2KERNEL.TXT', 'Kerneldatei in erwarteter Länge geladen'),
         ('U3RAM.DTB', 'DTB aus RAM stimmt mit Bootdatei überein'), ('U4BOOTI.TXT', 'unmittelbar vor booti'),
         ('U5RETURN.TXT', 'booti ist zurückgekehrt')]


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read(p, limit=65536):
    if p.is_symlink() or not p.is_file() or p.stat().st_size > limit:
        raise ValueError(f'{p.name} fehlt, ist zu groß oder kein reguläres File')
    return p.read_bytes()


def verify(root, base, guid):
    if digest(base) != BASE:
        raise ValueError('Referenz für das Mac-Paket ist ungültig')
    fixed = base.replace(digest(OLD).encode(), digest(NEW).encode())
    manifest = read(root/'SHA256SUMS')
    token = read(root/'R3ID.TXT',32)
    if token not in (OLD, NEW) or manifest not in (base, fixed):
        raise ValueError('Andere BOOT-Version. Nichts ändern.')
    for line in base.decode().splitlines():
        expected, name = line.split('  ')
        if name == 'R3ID.TXT':
            continue
        p = root/name
        if p.is_symlink() or not p.is_file() or p.stat().st_size > 96 << 20:
            raise ValueError('Ungültige BOOT-Datei: '+name)
        h = hashlib.sha256()
        with p.open('rb') as src:
            for block in iter(lambda: src.read(1048576), b''):
                h.update(block)
        if h.hexdigest() != expected:
            raise ValueError('SHA-256 stimmt nicht: '+name)
    cmd = read(root/'cmdline.txt',4096).strip().lower()
    if cmd != ('root=partuuid='+str(uuid.UUID(guid))).encode():
        raise ValueError('cmdline.txt und GPT-UUID von Partition 2 stimmen nicht überein')
    for name in ('boot.scr.uimg','boot/boot.scr','boot/boot.scr.uimg','extlinux/extlinux.conf','boot/extlinux/extlinux.conf'):
        if (root/name).exists():
            raise ValueError('Zusätzlicher Startpfad: '+name)
    print('BOOT v2: Kernel, Skript, DTB und PARTUUID geprüft. Kennung:',len(token),'Byte')
    return token, manifest, fixed


def markers(root):
    hits = []
    if (root/'ubootefi.var').is_file() or (root/'Ubootefi.var').is_file():
        print('U-Boot-EFI-Variablendatei gefunden (kein Beleg für den Skriptstart).')
    for name, meaning in MARKS:
        p = root/name
        if not p.exists():
            continue
        valid = read(p, 131072) == (read(root/'rk3568-rock-3a.dtb',131072) if name.endswith('.DTB') else NEW)
        hits.append(name)
        print(name+':',meaning if valid else 'Inhalt weicht ab, kein sicherer Nachweis')
    if not hits:
        print('Keine Startmarken vorhanden.')
    else:
        print('Marken ohne Boot-ID: nur nach einem einzelnen Versuch eindeutig zuzuordnen.')
    return hits


def replace(root, name, old, new, recheck):
    if new == old:
        return
    p = root/name
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(dir=root, prefix='r3-', suffix='.tmp', delete=False) as f:
            tmp = Path(f.name)
            f.write(new); f.flush(); os.fsync(f.fileno())
        if recheck() != root or read(p)!=old or read(tmp)!=new:
            raise ValueError('Laufwerk oder Datei hat sich geändert')
        os.replace(tmp,p)
        tmp = None
        if read(p)!=new:
            raise ValueError('Lesekontrolle fehlgeschlagen: '+name)
    finally:
        if tmp is not None and recheck()==root:
            tmp.unlink(missing_ok=True)


def apply(root, mode, base, guid, recheck, folder):
    token,manifest,fixed=verify(root,base,guid)
    hits=markers(root)
    if mode=='lesen':
        return
    if mode=='fix' and hits:
        raise ValueError('Vorhandene Startmarken zuerst auswerten, nicht überschreiben.')
    goal=(NEW,fixed) if mode=='fix' else (OLD,base)
    if (token,manifest)==goal:
        print('Zielzustand bereits vorhanden.')
        return
    if not os.access(root,os.W_OK) or recheck()!=root:
        raise ValueError('BOOT nicht beschreibbar oder gewechselt')
    backup=Path(tempfile.mkdtemp(dir=folder,prefix='backup-'))
    for name,data in [('R3ID.TXT',token),('SHA256SUMS',manifest)]:
        (backup/name).write_bytes(data)
        if read(backup/name)!=data:
            raise ValueError('Sicherung fehlgeschlagen')
    print('Lokale Sicherung:',backup.name)
    # Each replacement is atomic. Re-running also repairs a partially switched pair.
    replace(root,'SHA256SUMS',manifest,goal[1],recheck)
    replace(root,'R3ID.TXT',token,goal[0],recheck)
    if recheck()!=root or verify(root,base,guid)[:2]!=goal:
        raise ValueError('Rücklesen fehlgeschlagen')
    print('Protokollierung korrigiert.' if mode=='fix' else 'Originalkennung wiederhergestellt.')


def apfs(board, disk):
    # Diagnostic only. Do not mount or patch APFS. Older macOS versions omit group fields.
    try:
        containers=plistlib.loads(sp.check_output([DISKUTIL,'apfs','list','-plist'],timeout=25))['Containers']
        target,=[c for c in containers if any(s['DeviceIdentifier']==disk+'s2' for s in c['PhysicalStores'])]
        vols=target['Volumes']
        roles=[r for v in vols for r in v.get('Roles',[])]
        print('APFS-Rollen:', ', '.join(x for x in ('System','Data','Preboot','VM','Recovery') if x in roles) or 'unbekannt')
        groups=[]
        for role in ('System','Data'):
            v,=[v for v in vols if role in v.get('Roles',[])]
            inf=board['info'](v['DeviceIdentifier'])
            groups.append(inf.get('APFSVolumeGroupUUID') or v.get('VolumeGroupUUID') or v.get('APFSVolumeGroupUUID'))
        if all(groups):
            print('System/Data-Gruppe:', 'gleich' if groups[0]==groups[1] else 'ACHTUNG: unterschiedlich')
        else:
            print('System/Data-Gruppe: UUID nicht gemeldet')
    except (OSError,ValueError,KeyError,sp.SubprocessError):
        print('APFS-Gruppe nicht eindeutig abfragbar.')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode',choices=('fix','lesen','original'))
    mode=parser.parse_args().mode
    if sys.platform!='darwin' or os.geteuid()==0:
        raise ValueError('Am Mac ohne sudo starten. Nur der Mount fragt ggf. nach dem Passwort.')
    board=runpy.run_path(str(HERE/'drive.py'))
    disks=plistlib.loads(sp.check_output([DISKUTIL,'list','-plist'],timeout=20))
    disk=board['select'](disks['AllDisksAndPartitions'])
    boot=board['identify'](disk)
    uid=boot['DiskUUID']
    system=board['info'](disk+'s2')
    if system.get('ParentWholeDisk')!=disk or system.get('DeviceIdentifier')!=disk+'s2':
        raise ValueError('Falsche Systempartition')
    print('Externe Malum-SSD:',disk, '– 512 GB')
    if not boot.get('MountPoint'):
        sp.run(['/usr/bin/sudo',DISKUTIL,'mount']+(['readOnly'] if mode=='lesen' else [])+[disk+'s1'],check=True,timeout=120)
    def recheck():
        return board['check_mount'](disk,uid)
    root=recheck()
    if HERE.stat().st_dev==root.stat().st_dev:
        raise ValueError('Paket vom Mac ausführen, nicht von BOOT.')
    apfs(board,disk)
    apply(root,mode,read(HERE/'base.sha256'),system['DiskUUID'],recheck,HERE)
    if mode!='lesen':
        if recheck()!=root:
            raise ValueError('Laufwerk gewechselt')
        sp.run([DISKUTIL,'eject',disk],check=True,timeout=60)
        print('SSD ausgeworfen.')


if __name__=='__main__':
    try:
        main()
    except (OSError,ValueError,KeyError,sp.SubprocessError) as exc:
        sys.exit(f'Abbruch: {exc}. Nicht ohne sicheres Auswerfen abziehen.')
