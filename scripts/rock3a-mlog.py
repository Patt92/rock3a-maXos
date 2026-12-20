#!/usr/bin/env python3
"""ROCK 3A RAM boot log on a Mac: install the log build on BOOT, read the result, or go back to v2.

  install   BOOT v2 -> log build (adds malum_mlog.img, new boot.scr/boot.cmd, 32-byte token)
  live      installed log build -> unattended boot without diagnostic reset or automatic dumps
  diagnose  live -> restore watchdog and RAM dump capture
  lesen     move the run files from BOOT into a local LOGS-<time> folder and decode them
  gui       read WindowServer and Remote Login overrides; --log LOGS-<time> checks the booted SSD
  original  log build -> BOOT v2 (old boot.scr/boot.cmd, removes malum_mlog.img)

Only BOOT is written. The GUI checks read launchd overrides from the same SSD's Data volume
(mount read-only if necessary). No changes to launchd or APFS.
Every replacement is atomic, verified by SHA-256 and backed up next to this script first.
"""
import argparse
import hashlib
import os
from pathlib import Path
import plistlib
import re
import stat
import uuid
import runpy
import shutil
import subprocess as sp
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
DISKUTIL = '/usr/sbin/diskutil'
# In the Mac package the helper is logfix.py; in the project tree it is rock3a-logfix.py.
LOGFIX = runpy.run_path(str(HERE/'logfix.py' if (HERE/'logfix.py').is_file() else HERE/'rock3a-logfix.py'))
KERNEL = 'malum_mlog.img'
# The log build's boot.scr writes every run file into this directory (see config/rock3a-malum.cmd).
LOGDIR = 'R3LOG'
RUN_FILES = ('U1START.TXT', 'U2KERNEL.TXT', 'U3RAM.DTB', 'U4BOOTI.TXT', 'U0WDT24.TXT', 'U0WDTFST.TXT',
             'U0WDTOFF.TXT', 'U5RETURN.TXT', 'U6REBOOT.TXT', 'U7RAMOK.TXT', 'E0PANIC.TXT', 'E1MSGBUF.TXT', 'E2MSGHDR.TXT',
             'E3MLOG.TXT', 'E4POWOFF.TXT', 'PANIC.BIN', 'MLOG.BIN', 'MSGHDR.BIN', 'MSGBUF.BIN')
MEANING = {
    'U1START.TXT': 'Startskript lief',
    'U2KERNEL.TXT': 'Kernel in erwarteter Größe geladen',
    'U3RAM.DTB': 'DTB geladen',
    'U4BOOTI.TXT': 'unmittelbar vor booti',
    'U0WDT24.TXT': 'Watchdog läuft (24 MHz, Neustart etwa 3 Minuten nach dem letzten Zurücksetzen des Zählers)',
    'U0WDTFST.TXT': 'Watchdog läuft mit schnellerem Takt (kürzere Frist ab dem letzten Zurücksetzen des Zählers)',
    'U0WDTOFF.TXT': 'Watchdog zählt NICHT: kein automatischer Neustart',
    'U5RETURN.TXT': 'booti kam zurück (Kernel nicht gestartet)',
    'U6REBOOT.TXT': 'Board ist nach dem Malum-Start neu gestartet',
    'U7RAMOK.TXT': 'RAM-Stempel hat den Neustart nach Malum überstanden',
    'E0PANIC.TXT': 'FEHLER: U-Boot konnte PANIC.BIN nicht schreiben',
    'E1MSGBUF.TXT': 'FEHLER: U-Boot konnte MSGBUF.BIN nicht schreiben',
    'E2MSGHDR.TXT': 'FEHLER: U-Boot konnte MSGHDR.BIN nicht schreiben',
    'E3MLOG.TXT': 'FEHLER: U-Boot konnte MLOG.BIN nicht schreiben',
    'E4POWOFF.TXT': 'U-Boot konnte das Board nicht ausschalten (poweroff kam zurück)',
    'MLOG.BIN': 'RAM-Log nach Warmstart gesichert',
    'MSGHDR.BIN': 'XNU-Kernelpuffer (Kopf) gesichert',
    'MSGBUF.BIN': 'XNU-Kernelpuffer (Text) gesichert',
    'PANIC.BIN': 'XNU-Panic-Bereich gesichert',
}


def sha(path):
    h = hashlib.sha256()
    with path.open('rb') as src:
        for block in iter(lambda: src.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def regular(path, limit):
    return not path.is_symlink() and path.is_file() and path.stat().st_size <= limit


def manifest_lines(text):
    out = {}
    for line in text.decode().splitlines():
        digest, name = line.split('  ', 1)
        out[name] = digest
    return out


def render_manifest(entries):
    return ''.join(f'{d}  {n}\n' for n, d in entries).encode()


class Package:
    """Files shipped next to this script; MANIFEST.sha256 pins every one of them."""

    def __init__(self, folder):
        self.folder = folder
        listed = manifest_lines((folder/'MANIFEST.sha256').read_bytes())
        for name, digest in listed.items():
            p = folder/name
            if not regular(p, 96 << 20) or sha(p) != digest:
                raise ValueError(f'Paketdatei fehlt oder ist beschädigt: {name}')
        self.hash = listed
        self.base = (folder/'base.sha256').read_bytes()
        v2 = manifest_lines(self.base)
        self.fixed = self.base.replace(LOGFIX['digest'](LOGFIX['OLD']).encode(),
                                       LOGFIX['digest'](LOGFIX['NEW']).encode())
        order = list(v2)
        new = dict(manifest_lines(self.fixed))
        new['boot.scr'] = listed['NEW/boot.scr']
        new['boot.cmd'] = listed['NEW/boot.cmd']
        new[KERNEL] = listed['NEW/'+KERNEL]
        self.mlog = render_manifest([(n, new[n]) for n in order + [KERNEL]])
        # The installed U-Boot script arms logging only for the 32-byte token.
        new['R3ID.TXT'] = LOGFIX['digest'](LOGFIX['OLD'])
        self.live = render_manifest([(n, new[n]) for n in order + [KERNEL]])
        if listed['OLD/boot.scr'] != v2['boot.scr'] or listed['OLD/boot.cmd'] != v2['boot.cmd']:
            raise ValueError('Paket passt nicht zu BOOT v2')


def state(root, pkg, switching=False):
    """Only the two known manifests and their matching tokens identify the installed kernel."""
    current = LOGFIX['read'](root/'SHA256SUMS')
    if current in (pkg.mlog, pkg.live):
        partial = False
        for name, digest in manifest_lines(current).items():
            p = root/name
            if not regular(p, 96 << 20) or sha(p) != digest:
                if switching and name == 'R3ID.TXT' and LOGFIX['read'](p, 32) in (LOGFIX['OLD'], LOGFIX['NEW']):
                    partial = True
                    continue
                raise ValueError('SHA-256 stimmt nicht: '+name)
        if partial:
            return 'partial'
        return 'mlog' if current == pkg.mlog else 'live'
    return 'v2'


def atomic_write(root, name, data, recheck, expect_old=None):
    target = root/name
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(dir=root, prefix='r3-', suffix='.tmp', delete=False) as f:
            tmp = Path(f.name)
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        if recheck() != root or tmp.read_bytes() != data:
            raise ValueError('Laufwerk gewechselt oder Schreibkontrolle fehlgeschlagen')
        if expect_old is not None and (not target.exists() or target.read_bytes() != expect_old):
            raise ValueError(f'{name} hat sich während des Vorgangs geändert')
        os.replace(tmp, target)
        tmp = None
        if target.read_bytes() != data:
            raise ValueError('Lesekontrolle fehlgeschlagen: '+name)
    finally:
        if tmp is not None and recheck() == root:
            tmp.unlink(missing_ok=True)


def copy_big(root, name, src, digest, recheck):
    target = root/name
    if target.exists() and regular(target, 96 << 20) and sha(target) == digest:
        return
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(dir=root, prefix='r3-', suffix='.tmp', delete=False) as f:
            tmp = Path(f.name)
            with src.open('rb') as s:
                shutil.copyfileobj(s, f, 1 << 20)
            f.flush()
            os.fsync(f.fileno())
        if recheck() != root or sha(tmp) != digest:
            raise ValueError('Kopie fehlerhaft: '+name)
        os.replace(tmp, target)
        tmp = None
        if sha(target) != digest:
            raise ValueError('Lesekontrolle fehlgeschlagen: '+name)
    finally:
        if tmp is not None and recheck() == root:
            tmp.unlink(missing_ok=True)


def move_run_files(root, folder, recheck):
    """Copy every run file (R3LOG and, from older scripts, the root) into a new local folder, verify,
    then remove it from BOOT. A root copy of a name also found in R3LOG is kept as ROOT-<name>."""
    found = []
    for base, prefix in ((root/LOGDIR, ''), (root, 'ROOT-')):
        for name in RUN_FILES:
            if (base/name).exists():
                taken = any(n == name for _, n in found)
                found.append((base/name, prefix + name if taken else name))
    if not found:
        return None, []
    dest = folder/time.strftime('LOGS-%Y%m%d-%H%M%S')
    dest.mkdir()
    for src, name in found:
        if not regular(src, 1 << 20):
            raise ValueError('Unerwartete Datei auf BOOT: '+name)
        data = src.read_bytes()
        (dest/name).write_bytes(data)
        if (dest/name).read_bytes() != data:
            raise ValueError('Lokale Kopie fehlerhaft: '+name)
    for src, _ in found:
        if recheck() != root:
            raise ValueError('Laufwerk gewechselt')
        src.unlink()
    return dest, [n for _, n in found]


def reset_logdir(root, recheck, recreate=True):
    """Replace R3LOG with a new empty directory (fresh directory slots), or just remove it."""
    d = root/LOGDIR
    if d.is_symlink() or (d.exists() and not d.is_dir()):
        raise ValueError('Unerwarteter Eintrag auf BOOT: '+LOGDIR)
    if d.is_dir():
        for entry in d.iterdir():
            if entry.name in RUN_FILES or entry.name.startswith('._') or entry.name == '.DS_Store':
                if not regular(entry, 1 << 20):
                    raise ValueError('Unerwartete Datei in '+LOGDIR+': '+entry.name)
            else:
                raise ValueError('Unbekannte Datei in '+LOGDIR+': '+entry.name)
        for entry in d.iterdir():
            if recheck() != root:
                raise ValueError('Laufwerk gewechselt')
            entry.unlink()
        d.rmdir()
    if recreate:
        if recheck() != root:
            raise ValueError('Laufwerk gewechselt')
        d.mkdir()


def backup(folder, root, names):
    dest = Path(tempfile.mkdtemp(dir=folder, prefix='backup-'))
    for name in names:
        p = root/name
        if p.exists():
            data = LOGFIX['read'](p)
            (dest/name).write_bytes(data)
            if (dest/name).read_bytes() != data:
                raise ValueError('Sicherung fehlgeschlagen')
    print('Lokale Sicherung:', dest.name)


def report(dest, present):
    for name in RUN_FILES:
        if name in present:
            print(f'  {name}: {MEANING[name]}')
    print('Ergebnis:', verdict(present))
    if {'MLOG.BIN', 'MSGBUF.BIN', 'PANIC.BIN'} & set(present):
        for extra in ('MLOGLAYOUT.JSON',):
            shutil.copyfile(HERE/'NEW'/extra, dest/extra)
        sp.run([sys.executable, '-I', str(HERE/'reader.py'), str(dest)], check=False, timeout=120)


def verdict(present):
    """One-line reading of the marker set (ANLEITUNG.md lists the same cases)."""
    files = set(present)
    if 'U4BOOTI.TXT' not in files:
        return 'Malum wurde nicht gestartet (kein U4BOOTI).'
    if 'U6REBOOT.TXT' not in files:
        return ('Nach dem Malum-Start kam kein Neustart: Malum hat den Watchdog oder das Board abgeschaltet, '
                'oder der Strom wurde zu früh getrennt.')
    ram = 'mit erhaltenem RAM' if 'U7RAMOK.TXT' in files else 'OHNE RAM-Stempel (Inhalt fraglich)'
    failed = [n for n in ('E0PANIC.TXT', 'E1MSGBUF.TXT', 'E2MSGHDR.TXT', 'E3MLOG.TXT') if n in files]
    lost = [n for n in ('PANIC.BIN', 'MSGBUF.BIN', 'MSGHDR.BIN', 'MLOG.BIN') if n not in files]
    line = f'Neustart nach Malum {ram}; Log gesichert.'
    if lost:
        line += f' Fehlende Dateien: {", ".join(lost)}'
        line += f' (U-Boot meldete {", ".join(failed)}).' if failed else ' ohne Fehlermarker.'
    if 'E4POWOFF.TXT' in files:
        line += ' Danach kam poweroff zurück: Das Board blieb an und musste vom Strom getrennt werden.'
    return line


def boot_info(root, dest):
    """Free space and root entries of BOOT, to explain a failed U-Boot write afterwards."""
    usage = shutil.disk_usage(root)
    names = sorted(os.listdir(root))
    text = (f'frei {usage.free} von {usage.total} Byte\n{len(names)} Einträge im Wurzelverzeichnis:\n'
            + ''.join(f'  {n}\n' for n in names))
    (dest/'BOOTINFO.TXT').write_text(text)
    print(f'BOOT: {usage.free // (1 << 20)} MiB frei, {len(names)} Einträge im Wurzelverzeichnis')


def switch_profile(root, pkg, mode, recheck, folder):
    # The same kernel, DTB and boot script stay on disk. A rerun can also finish a
    # token-only transition interrupted between FAT renames, never a foreign build.
    old = LOGFIX['read'](root/'R3ID.TXT', 32)
    previous = LOGFIX['read'](root/'SHA256SUMS')
    new, manifest = (LOGFIX['OLD'], pkg.live) if mode == 'live' else (LOGFIX['NEW'], pkg.mlog)
    if (old, previous) != (new, manifest):
        backup(folder, root, ('R3ID.TXT', 'SHA256SUMS'))
        if old != new:
            atomic_write(root, 'R3ID.TXT', new, recheck, old)
        if previous != manifest:
            atomic_write(root, 'SHA256SUMS', manifest, recheck, previous)
    if state(root, pkg) != ('live' if mode == 'live' else 'mlog'):
        raise ValueError('Profil nicht bestätigt')
    print('Dauerbetrieb: kein Diagnose-Watchdog, keine RAM-Sicherung.' if mode == 'live' else
          'Diagnoseprofil wieder aktiv: Watchdog und RAM-Sicherung.')


def apply(root, mode, pkg, guid, recheck, folder):
    changing = mode in ('live', 'diagnose')
    st = state(root, pkg, switching=changing)
    if st == 'v2':
        token, manifest, _ = LOGFIX['verify'](root, pkg.base, guid)
        if changing:
            raise ValueError('Dafür muss der Kernel von Lauf 14 bereits installiert sein.')
    if changing:
        cmd = LOGFIX['read'](root/'cmdline.txt', 4096).strip().lower()
        if cmd != ('root=partuuid='+str(uuid.UUID(guid))).encode() or recheck() != root:
            raise ValueError('Startpartition gewechselt oder PARTUUID falsch')
    if st == 'live' and mode in ('install', 'original'):
        raise ValueError('Dauerbetrieb aktiv. Zuerst mit diagnose zum Log-Profil zurück.')
    print('BOOT-Zustand:', {'mlog':'Log-Build', 'v2':'v2', 'live':'Dauerbetrieb', 'partial':'Profilwechsel unterbrochen'}[st])
    dest, present = move_run_files(root, folder, recheck)
    if dest:
        boot_info(root, dest)
        print('Startdateien nach', dest.name, 'verschoben:')
        report(dest, present)
    elif mode == 'lesen':
        print('Keine Startdateien auf BOOT.')
    if changing:
        reset_logdir(root, recheck)
        switch_profile(root, pkg, mode, recheck, folder)
        return
    if mode == 'lesen':
        if st == 'mlog':
            reset_logdir(root, recheck)
            print('Leerer Ordner', LOGDIR, 'für den nächsten Lauf angelegt.')
        return
    if mode == 'install':
        if st == 'mlog':
            reset_logdir(root, recheck)
            print('Log-Build bereits installiert, Ordner', LOGDIR, 'erneuert.')
            return
        need = (pkg.folder/'NEW'/KERNEL).stat().st_size + (4 << 20)
        if shutil.disk_usage(root).free < need:
            raise ValueError('Zu wenig Platz auf BOOT')
        backup(folder, root, ('boot.scr', 'boot.cmd', 'SHA256SUMS', 'R3ID.TXT'))
        copy_big(root, KERNEL, pkg.folder/'NEW'/KERNEL, pkg.hash['NEW/'+KERNEL], recheck)
        if token != LOGFIX['NEW']:
            atomic_write(root, 'R3ID.TXT', LOGFIX['NEW'], recheck, token)
        atomic_write(root, 'boot.cmd', (pkg.folder/'NEW/boot.cmd').read_bytes(), recheck)
        # The new script refers only to files that are already in place; switch it last but one.
        atomic_write(root, 'boot.scr', (pkg.folder/'NEW/boot.scr').read_bytes(), recheck)
        atomic_write(root, 'SHA256SUMS', pkg.mlog, recheck, manifest)
        if state(root, pkg) != 'mlog':
            raise ValueError('Rücklesen fehlgeschlagen')
        reset_logdir(root, recheck)
        print('Log-Build installiert.')
    elif mode == 'original':
        if st != 'mlog':
            print('BOOT ist bereits v2.')
            return
        backup(folder, root, ('boot.scr', 'boot.cmd', 'SHA256SUMS'))
        atomic_write(root, 'boot.scr', (pkg.folder/'OLD/boot.scr').read_bytes(), recheck)
        atomic_write(root, 'boot.cmd', (pkg.folder/'OLD/boot.cmd').read_bytes(), recheck)
        atomic_write(root, 'SHA256SUMS', pkg.fixed, recheck, pkg.mlog)
        if recheck() != root:
            raise ValueError('Laufwerk gewechselt')
        (root/KERNEL).unlink()
        reset_logdir(root, recheck, recreate=False)
        LOGFIX['verify'](root, pkg.base, guid)
        print('BOOT v2 wiederhergestellt (Protokollkennung bleibt aktiv).')


def logged_group(folder, guid):
    # The log is corroborating evidence, never a source of disk identifiers or paths.
    if not re.fullmatch(r'LOGS-\d{8}-\d{6}', folder):
        raise ValueError('Nur den Ordnernamen LOGS-JJJJMMTT-HHMMSS angeben')
    root = HERE/folder
    if root.is_symlink() or not root.is_dir():
        raise ValueError('Logordner fehlt oder ist ein Link')
    raw = LOGFIX['read'](root/'MLOG.BIN', 0x41000)
    reader = runpy.run_path(str(HERE/'reader.py'))
    rep = reader['decode_mlog'](raw, reader['DEFAULT_LAYOUT'])
    if not rep['stamp'] or not rep['stage1']:
        raise ValueError('RAM-Log nicht bestätigt')
    text = '\n'.join(c['text'] for c in rep['cpus'])
    parts = re.findall(r'\[RAVYN-BOOT\] BSD root disk\d+s\d+ is the recorded startup partition PARTUUID=([\da-fA-F-]{36})\n', text)
    groups = re.findall(r'\[RAVYN-BOOT\] /chosen boot-uuid=([\da-fA-F-]{36}) \(startup volume group\) set\n', text)
    if len(parts) != 1 or uuid.UUID(parts[0]) != uuid.UUID(guid) or len(groups) != 1:
        raise ValueError('Startpartition oder Gruppe im RAM-Log nicht eindeutig passend')
    return uuid.UUID(groups[0])


def registry_groups():
    # Same AppleAPFSVolume property as boot_device.cpp::mounted_group. Match BSD IDs, not names.
    raw = sp.check_output(['/usr/sbin/ioreg', '-a', '-l', '-r', '-c', 'AppleAPFSVolume', '-d', '1'], timeout=20)
    entries = plistlib.loads(raw)
    if not isinstance(entries, list):
        raise ValueError('Unerwartetes IORegistry-Format')
    return entries


def data_volume(containers, disk, info, expected_group=None):
    # Only the one-store OS container, never the iSC, the Mac's own Data or a similarly named disk.
    candidates = [c for c in containers if any(s.get('DeviceIdentifier') == disk+'s2'
                                               for s in c.get('PhysicalStores', []))]
    if len(candidates) != 1 or len(candidates[0]['PhysicalStores']) != 1:
        raise ValueError('Kein eindeutiger Malum-APFS-Container')
    container = candidates[0]
    parent = container['ContainerReference']
    if not re.fullmatch(r'disk[0-9]+', parent) or parent == disk:
        raise ValueError('Unerwarteter APFS-Container')
    groups = []
    registry = None
    for role in ('System', 'Data'):
        matches = [v for v in container['Volumes'] if role in v.get('Roles', [])]
        if len(matches) != 1 or matches[0]['Roles'] != [role]:
            raise ValueError('APFS-Rolle nicht eindeutig: '+role)
        vol = matches[0]
        dev = vol['DeviceIdentifier']
        if not re.fullmatch(parent+r's[0-9]+', dev):
            raise ValueError('Fremdes APFS-Volume')
        desc = info(dev)
        if desc['DeviceIdentifier'] != dev or desc['ParentWholeDisk'] != parent:
            raise ValueError('APFS-Volume gewechselt')
        group_ids = {uuid.UUID(str(item[key])) for item in (desc, vol)
                     for key in ('APFSVolumeGroupUUID', 'VolumeGroupUUID') if item.get(key)}
        if not group_ids and expected_group is not None:
            if registry is None:
                registry = registry_groups()
            rows = [r for r in registry if isinstance(r, dict) and r.get('BSD Name') == dev]
            if len(rows) != 1 or not rows[0].get('VolGroupUUID'):
                raise ValueError('Keine eindeutige Volumegruppe in der IORegistry: '+role)
            group_ids.add(uuid.UUID(str(rows[0]['VolGroupUUID'])))
        if len(group_ids) > 1 or any(not group.int for group in group_ids):
            raise ValueError('Ungültige oder widersprüchliche APFS-Volumegruppe: '+role)
        groups.append(next(iter(group_ids), None))
    if None in groups:
        # Missing metadata is not evidence that these volumes belong together.
        # Skip the optional read, never fall back to identifying Data by name.
        return None
    if groups[0] != groups[1]:
        raise ValueError('System und Data gehören nicht zusammen')
    if expected_group is not None and groups[1] != expected_group:
        raise ValueError('Volumegruppe stimmt nicht mit dem Bootprotokoll überein')
    volume = uuid.UUID(str(desc.get('VolumeUUID') or vol.get('APFSVolumeUUID')))
    if not volume.int or (vol.get('APFSVolumeUUID') and uuid.UUID(str(vol['APFSVolumeUUID'])) != volume):
        raise ValueError('Data-UUID nicht eindeutig')
    return dev, volume, groups[1]


def display_overrides(root):
    # Walk relative to an open mount, without following symlinks or crossing onto another volume.
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY
    fd = os.open(root, flags)
    try:
        device = os.fstat(fd).st_dev
        for name in ('private', 'var', 'db', 'com.apple.xpc.launchd'):
            child = os.open(name, flags, dir_fd=fd)
            os.close(fd)
            fd = child
            if os.fstat(fd).st_dev != device:
                raise ValueError('Fremder Mount im Data-Pfad')
        with os.fdopen(os.open('disabled.plist', os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd), 'rb') as f:
            meta = os.fstat(f.fileno())
            if not stat.S_ISREG(meta.st_mode) or meta.st_dev != device or not 0 < meta.st_size <= 1 << 20:
                raise ValueError('Unerwartete disabled.plist')
            raw = f.read((1 << 20) + 1)
            if len(raw) != meta.st_size:
                raise ValueError('disabled.plist hat sich geändert')
    finally:
        os.close(fd)
    values = plistlib.loads(raw)
    keys = ('com.apple.WindowServer', 'com.openssh.sshd')
    if not isinstance(values, dict) or any(k in values and type(values[k]) is not bool for k in keys):
        raise ValueError('Unbekanntes Format der launchd-Einstellung')
    labels = {True: 'deaktiviert', False: 'aktiviert', None: 'kein Eintrag'}
    return tuple(labels[values.get(k)] for k in keys)


def check_gui(board, disk, guid, recheck, expected_group=None):
    info = board['info']

    def target():
        recheck()
        if info(disk+'s2')['DiskUUID'] != guid:
            raise ValueError('Systempartition gewechselt')
        listing = plistlib.loads(sp.check_output([DISKUTIL, 'apfs', 'list', '-plist'], timeout=25))
        return data_volume(listing['Containers'], disk, info, expected_group)

    identity = target()
    if identity is None:
        print('GUI-Check: übersprungen (diskutil meldet keine vollständige APFS-Gruppenkennung). '
              'WindowServer-Status unbekannt. Nur BOOT wird installiert.')
        return
    dev, volume, _ = identity
    if not info(dev).get('MountPoint'):
        sp.run(['/usr/bin/sudo', DISKUTIL, 'mount', 'readOnly', dev], check=True, timeout=120)
    desc = info(dev)
    path = Path(desc.get('MountPoint') or '')
    if (target() != identity or not path.is_absolute() or path == Path('/') or not path.is_mount()
            or path.resolve(strict=True) != path or path.stat().st_dev == Path('/System/Volumes/Data').stat().st_dev):
        raise ValueError('Data-Mount nicht eindeutig')
    mounted = info(str(path))
    if mounted['DeviceIdentifier'] != dev or uuid.UUID(mounted['VolumeUUID']) != volume:
        raise ValueError('Data-Mount gewechselt')
    windowserver, ssh = display_overrides(path)
    if target() != identity:
        raise ValueError('SSD gewechselt')
    print('GUI-Check: com.apple.WindowServer in disabled.plist:', windowserver)
    if expected_group is not None:
        print('SSH-Check: com.openssh.sshd in disabled.plist:', ssh, '(kein Anmeldetest)')


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('mode', choices=('install', 'lesen', 'original', 'gui', 'live', 'diagnose'))
    parser.add_argument('--log', help='Für gui: Name des lokalen LOGS-Ordners aus dem letzten Start')
    parser.add_argument('--gui-check', action='store_true', help='Beim Installieren WindowServer auf Data nur lesen')
    args = parser.parse_args()
    mode = args.mode
    if (mode == 'gui') != (args.log is not None):
        parser.error('gui erfordert --log LOGS-JJJJMMTT-HHMMSS; sonst kein --log verwenden')
    if args.gui_check and mode != 'install':
        parser.error('--gui-check nur mit install')
    if sys.platform != 'darwin' or os.geteuid() == 0:
        raise ValueError('Am Mac ohne sudo starten. Nur der Mount fragt ggf. nach dem Passwort.')
    pkg = Package(HERE)
    board = runpy.run_path(str(HERE/'drive.py'))
    disks = plistlib.loads(sp.check_output([DISKUTIL, 'list', '-plist'], timeout=20))
    disk = board['select'](disks['AllDisksAndPartitions'])
    boot = board['identify'](disk)
    uid = boot['DiskUUID']
    system = board['info'](disk+'s2')
    if system.get('ParentWholeDisk') != disk or system.get('DeviceIdentifier') != disk+'s2':
        raise ValueError('Falsche Systempartition')
    print('Externe Malum-SSD:', disk, '– 512 GB')
    group = logged_group(args.log, system['DiskUUID']) if mode == 'gui' else None
    if not boot.get('MountPoint'):
        options = ['readOnly'] if mode == 'gui' else []
        sp.run(['/usr/bin/sudo', DISKUTIL, 'mount', *options, disk+'s1'], check=True, timeout=120)

    def recheck():
        return board['check_mount'](disk, uid)
    root = recheck()
    if HERE.stat().st_dev == root.stat().st_dev:
        raise ValueError('Paket vom Mac ausführen, nicht von BOOT.')
    if mode != 'gui' and not os.access(root, os.W_OK):
        raise ValueError('BOOT ist schreibgeschützt eingehängt. Auswerfen und erneut starten.')
    if args.gui_check or mode == 'gui':
        if state(root, pkg) == 'v2':
            LOGFIX['verify'](root, pkg.base, system['DiskUUID'])
        check_gui(board, disk, system['DiskUUID'], recheck, group)
        if recheck() != root:
            raise ValueError('BOOT gewechselt')
    if mode != 'gui':
        apply(root, mode, pkg, system['DiskUUID'], recheck, HERE)
    if recheck() != root:
        raise ValueError('Laufwerk gewechselt')
    sp.run([DISKUTIL, 'eject', disk], check=True, timeout=60)
    print('SSD ausgeworfen.')


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, KeyError, sp.SubprocessError) as exc:
        sys.exit(f'Abbruch: {exc}. Nicht ohne sicheres Auswerfen abziehen.')
