#!/usr/bin/env python3
"""Configure or undo key-only SSH on the offline ROCK 3A SSD. Run as the Mac user."""
import argparse
import ipaddress
import json
import os
from pathlib import Path
import plistlib
import runpy
import stat
import subprocess as sp
import sys
import uuid

HERE = Path(__file__).resolve().parent
DISKUTIL = '/usr/sbin/diskutil'
SUDO = '/usr/bin/sudo'
KEYGEN = '/usr/bin/ssh-keygen'
LOCAL = Path.home()/'.ssh'/'malum-rock3a'
KEY = LOCAL/'id_ed25519'
KNOWN = LOCAL/'known_hosts'
ALIAS = 'malum-rock3a'


def require(ok, message):
    if not ok:
        raise ValueError(message)


def safe_local():
    for path in (LOCAL.parent, LOCAL):
        path.mkdir(mode=0o700, exist_ok=True)
        st = path.lstat()
        require(stat.S_ISDIR(st.st_mode) and st.st_uid == os.getuid() and not st.st_mode & 0o022,
                'Unsicherer lokaler SSH-Ordner: '+str(path))


def owned_file(path):
    meta = path.lstat()
    require(stat.S_ISREG(meta.st_mode) and meta.st_nlink == 1 and meta.st_uid == os.getuid()
            and not meta.st_mode & 0o077, 'Unsichere lokale Datei: '+str(path))


def public_key():
    safe_local()
    if not os.path.lexists(KEY):
        require(not os.path.lexists(str(KEY)+'.pub'), 'Verwaister öffentlicher Schlüssel. Nichts überschrieben.')
        print('Neuer Ed25519-Schlüssel für den ROCK. Bitte eine Passphrase wählen.', flush=True)
        sp.run([KEYGEN, '-t', 'ed25519', '-C', ALIAS, '-f', KEY], check=True, timeout=240)
    owned_file(KEY)
    # Derive from the private key rather than trusting a possibly unrelated .pub file.
    raw = sp.check_output([KEYGEN, '-y', '-f', KEY], timeout=120)
    require(raw.startswith(b'ssh-ed25519 ') and len(raw) < 256, 'Ungültiger lokaler Schlüssel')
    return raw


def pin(public):
    line = (ALIAS+' '+public+'\n').encode('ascii')
    if os.path.lexists(KNOWN):
        owned_file(KNOWN)
        require(KNOWN.read_bytes() == line, 'Host-Schlüssel weicht ab; keine automatische Übernahme')
    else:
        with KNOWN.open('xb') as f:
            os.fchmod(f.fileno(), 0o600)
            f.write(line)
            f.flush()
            os.fsync(f.fileno())
    sp.run([KEYGEN, '-lf', KNOWN], check=True, timeout=15)


def client(address, interactive=False):
    ip = ipaddress.IPv4Address(address)
    require(any(ip in ipaddress.IPv4Network(n) for n in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16')),
            'Nur die private IPv4-Adresse aus dem DHCP-Lease verwenden')
    require(LOCAL.is_dir() and not LOCAL.is_symlink() and not LOCAL.parent.is_symlink(),
            'Lokaler ROCK-3A-Zugang fehlt oder ist ein Link')
    owned_file(KEY)
    owned_file(KNOWN)
    return ['/usr/bin/ssh', '-F', '/dev/null', '-t' if interactive else '-T', '-i', str(KEY),
            '-o', 'IdentitiesOnly=yes', '-o', 'HostKeyAlias='+ALIAS,
            '-o', 'UserKnownHostsFile='+str(KNOWN), '-o', 'GlobalKnownHostsFile=/dev/null',
            '-o', 'StrictHostKeyChecking=yes', '-o', 'HostKeyAlgorithms=ssh-ed25519',
            '-o', 'ConnectTimeout=8', '-o', 'ConnectionAttempts=1', '-o', 'PreferredAuthentications=publickey',
            '-o', 'ForwardAgent=no', '-o', 'ClearAllForwardings=yes', 'root@'+str(ip)]


def offline(action, log):
    tool = runpy.run_path(str(HERE/'run.py'))
    package = tool['Package'](HERE)
    helper = HERE/'ssh-helper.py'
    require(package.hash.get(helper.name) == tool['sha'](helper), 'SSH-Helfer nicht im Manifest')
    board = runpy.run_path(str(HERE/'drive.py'))
    info = board['info']
    listing = plistlib.loads(sp.check_output([DISKUTIL, 'list', '-plist'], timeout=20))
    disk = board['select'](listing['AllDisksAndPartitions'])
    boot = board['identify'](disk)
    uid = boot['DiskUUID']
    system = info(disk+'s2')
    require(system['DeviceIdentifier'] == disk+'s2' and system['ParentWholeDisk'] == disk, 'Falsche Partition')
    guid = system['DiskUUID']
    group = tool['logged_group'](log, guid)
    if not boot.get('MountPoint'):
        sp.run([SUDO, DISKUTIL, 'mount', 'readOnly', disk+'s1'], check=True, timeout=120)
    root = board['check_mount'](disk, uid)
    require(HERE.stat().st_dev != root.stat().st_dev, 'Nicht von BOOT starten')
    if tool['state'](root, package) == 'v2':
        tool['LOGFIX']['verify'](root, package.base, guid)
    else:
        cmd = tool['LOGFIX']['read'](root/'cmdline.txt', 4096).strip().lower()
        require(cmd == ('root=partuuid='+str(uuid.UUID(guid))).encode(), 'PARTUUID passt nicht')

    def target():
        require(board['check_mount'](disk, uid) == root and info(disk+'s2')['DiskUUID'] == guid, 'SSD gewechselt')
        apfs = plistlib.loads(sp.check_output([DISKUTIL, 'apfs', 'list', '-plist'], timeout=25))
        return tool['data_volume'](apfs['Containers'], disk, info, group)

    identity = target()
    dev, volume, _ = identity
    ids = [disk, uid, guid, dev, str(volume)]
    print(f'Externe Malum-SSD: {disk}, 512 GB; Data: {dev}; Startpartition und Gruppe stimmen mit {log} überein.')
    if action == 'install':
        print('Vorschau: Backup von disabled.plist auf Data, eigener Hostschlüssel, eigener öffentlicher '
              'Anmeldeschlüssel und SSH-Regeln unter /private/etc/ssh; dann com.openssh.sshd aktivieren.\n'
              'Root-Shell nur per Schlüssel aus privaten IPv4-Netzen. Keine Passwörter oder Weiterleitungen.\n'
              'BOOT, WindowServer, Konten und SSH-Konfiguration des Macs bleiben unverändert.')
        print('Lokaler Zugang unter', LOCAL)
    else:
        print('Rückbau: Nur die von diesem Helfer verwalteten SSH-Dateien und den sshd-Eintrag entfernen.')
    require(input('Fortfahren? Zum Bestätigen JA eingeben: ').strip() == 'JA', 'Nicht bestätigt')
    public = public_key() if action == 'install' else b''
    require(target() == identity, 'SSD gewechselt')
    # Do not persistently enable ownership in the Mac volume database. Remount only this Data volume.
    if info(dev).get('MountPoint'):
        sp.run([DISKUTIL, 'unmount', dev], check=True, timeout=60)
    require(target() == identity, 'Data vor Mount gewechselt')
    sp.run([SUDO, DISKUTIL, 'mount', 'nobrowse', '-mountOptions', 'owners,nosuid,nodev,noexec', dev],
           check=True, timeout=120)
    require(target() == identity, 'Data nach Mount gewechselt')
    mount = Path(info(dev)['MountPoint'])
    require(mount.parent == Path('/Volumes') and mount.is_mount() and mount.resolve(strict=True) == mount and
            info(str(mount))['DeviceIdentifier'] == dev and mount.stat().st_dev != HERE.stat().st_dev and
            mount.stat().st_dev != Path('/System/Volumes/Data').stat().st_dev, 'Unsicherer Data-Mount')

    def invoke(mode):
        require(target() == identity and tool['sha'](helper) == package.hash[helper.name], 'Ziel oder Helfer geändert')
        result = sp.check_output([SUDO, '/usr/bin/python3', '-I', '-S', '-B', helper, mode, *ids],
                                 input=public, timeout=240)
        return json.loads(result)

    if action == 'install':
        status = invoke('check')
        if status['state'] == 'ready':
            require(not os.path.lexists(KNOWN), 'Bereits lokal gebundener Host. Bestehende Bindung zuerst prüfen.')
            status = invoke('install')
        require(status['state'] == 'installed', 'Keine Installationsbestätigung')
        pin(status['host'])
        print('SSH-Konfiguration auf Data zurückgelesen. Host-Schlüssel auf dem Mac gebunden.')
    else:
        status = invoke('undo')
        require(status['state'] == 'removed', 'Keine Rückbau-Bestätigung')
        if os.path.lexists(KNOWN):
            owned_file(KNOWN)
            if KNOWN.read_text() == ALIAS+' '+status['host']+'\n':
                KNOWN.unlink()
        print('SSH-Konfiguration zurückgebaut. Der Anmeldeschlüssel bleibt auf deinem Mac.')
    require(target() == identity, 'SSD gewechselt')
    sp.run([DISKUTIL, 'eject', disk], check=True, timeout=60)
    print('SSD ausgeworfen.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest='mode', required=True)
    for name in ('install', 'undo'):
        modes.add_parser(name).add_argument('--log', required=True, metavar='LOGS-YYYYMMDD-HHMMSS')
    modes.add_parser('login').add_argument('ip')
    args = parser.parse_args()
    require(sys.platform == 'darwin' and os.geteuid() != 0, 'Auf dem Mac ohne sudo starten')
    if args.mode == 'login':
        cmd = client(args.ip, interactive=True)
        os.execv(cmd[0], cmd)
    offline(args.mode, args.log)


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, EOFError, sp.SubprocessError, plistlib.InvalidFileException) as exc:
        sys.exit(f'Abbruch: {exc}. SSD vor dem Abziehen sicher auswerfen.')
