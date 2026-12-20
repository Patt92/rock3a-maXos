#!/usr/bin/env python3
"""Privileged offline writer. No package imports, caller-selected paths or shell commands."""
import base64
import contextlib
import hashlib
import json
import os
import plistlib
import re
import secrets
import stat
import subprocess as sp
import sys
import tempfile
import uuid
from pathlib import Path

TOOL = '/usr/sbin/diskutil'
KEYGEN = '/usr/bin/ssh-keygen'
LABEL = 'com.openssh.sshd'
PLIST = 'disabled.plist'
CONFIG = '000-rock3a.conf'
AUTH = 'rock3a_authorized_keys'
HOST = 'rock3a_host_ed25519'
BACKUP = 'rock3a-launchd-before.plist'
RECEIPT = 'rock3a-ssh-receipt.json'
NETWORKS = '10.0.0.0/8,172.16.0.0/12,192.168.0.0/16'
# As in the Malum image builder, PAM account checks are unavailable on this port.
# Limit the exception to an offline, previously unconfigured, key-only test system.
POLICY = b'''# Malum ROCK 3A diagnostic SSD only
UsePAM no
AllowUsers root
PermitRootLogin prohibit-password
AuthenticationMethods publickey
PubkeyAuthentication yes
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitEmptyPasswords no
DisableForwarding yes
PermitUserEnvironment no
StrictModes yes
AuthorizedKeysFile /etc/ssh/rock3a_authorized_keys
HostKey /etc/ssh/rock3a_host_ed25519
'''
DIR = os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY
LIMIT = 1 << 20


def require(ok, message):
    if not ok:
        raise ValueError(message)


def key(raw):
    fields = raw.strip().split()
    require(len(fields) >= 2 and fields[0] == b'ssh-ed25519', 'Kein Ed25519-Schlüssel')
    data = base64.b64decode(fields[1], validate=True)
    require(len(data) == 51 and data[:19] == b'\0\0\0\x0bssh-ed25519\0\0\0\x20' and
            base64.b64encode(data) == fields[1], 'Ungültiger öffentlicher Schlüssel')
    return b'ssh-ed25519 ' + fields[1]


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def get(*args):
    return plistlib.loads(sp.check_output([TOOL, *args], timeout=25))


def target(ids):
    disk, boot, part, dev, volume = ids
    require(re.fullmatch(r'disk[0-9]+', disk) and re.fullmatch(r'disk[0-9]+s[0-9]+', dev), 'Geräte-ID')
    for value in (boot, part, volume):
        require(uuid.UUID(value).int, 'Leere UUID')
    physical = get('info', '-plist', disk)
    require(physical['DeviceIdentifier'] == disk and physical['Internal'] is False and
            physical['VirtualOrPhysical'] == 'Physical' and physical['WholeDisk'] and
            510_000_000_000 <= physical['TotalSize'] <= 514_000_000_000, 'Falsche physische SSD')
    layout = [d for d in get('list', '-plist')['AllDisksAndPartitions'] if d.get('DeviceIdentifier') == disk]
    require(len(layout) == 1 and layout[0]['DeviceIdentifier'] == disk and
            layout[0]['Content'] == 'GUID_partition_scheme' and
            [(p['DeviceIdentifier'], p['Content']) for p in layout[0]['Partitions']] ==
            [(disk+'s1', 'EFI'), (disk+'s2', 'Apple_APFS'), (disk+'s3', 'Apple_APFS_ISC')], 'Falsches Layout')
    for i, wanted in (('s1', boot), ('s2', part)):
        d = get('info', '-plist', disk+i)
        require(d['DeviceIdentifier'] == disk+i and d['ParentWholeDisk'] == disk and d['DiskUUID'] == wanted,
                'SSD gewechselt')
    parent = dev.rsplit('s', 1)[0]
    containers = [c for c in get('apfs', 'list', '-plist')['Containers'] if c['ContainerReference'] == parent]
    require(len(containers) == 1 and [s['DeviceIdentifier'] for s in containers[0]['PhysicalStores']] == [disk+'s2'],
            'Falscher physischer APFS-Speicher')
    data = [v for v in containers[0]['Volumes'] if 'Data' in v.get('Roles', [])]
    require(len(data) == 1 and data[0]['Roles'] == ['Data'] and data[0]['DeviceIdentifier'] == dev and
            (not data[0].get('APFSVolumeUUID') or uuid.UUID(data[0]['APFSVolumeUUID']) == uuid.UUID(volume)),
            'Falsches Data-Volume')
    desc = get('info', '-plist', dev)
    path = Path(desc['MountPoint'])
    require(path.parent == Path('/Volumes') and path.is_mount() and path.resolve(strict=True) == path and
            desc['ParentWholeDisk'] == parent and desc['DeviceIdentifier'] == dev and
            uuid.UUID(desc['VolumeUUID']) == uuid.UUID(volume), 'Kein sicherer externer Mount')
    mounted = get('info', '-plist', str(path))
    require(mounted['DeviceIdentifier'] == dev and uuid.UUID(mounted['VolumeUUID']) == uuid.UUID(volume) and
            path.stat().st_dev not in (os.stat('/').st_dev, os.stat('/System/Volumes/Data').st_dev), 'Fremder Mount')
    return path


@contextlib.contextmanager
def directory(root, components):
    fd = os.dup(root)
    try:
        for name in components:
            child = os.open(name, DIR, dir_fd=fd)
            os.close(fd)
            fd = child
            st = os.fstat(fd)
            require(st.st_dev == os.fstat(root).st_dev and st.st_uid == os.geteuid() and not st.st_mode & 0o022,
                    'Unsicheres Unterverzeichnis: '+name)
        yield fd
    finally:
        os.close(fd)


def read(fd, name):
    try:
        handle = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
    except FileNotFoundError:
        return None
    try:
        st = os.fstat(handle)
        require(stat.S_ISREG(st.st_mode) and st.st_nlink == 1 and st.st_dev == os.fstat(fd).st_dev and
                st.st_uid == os.geteuid() and not st.st_mode & 0o022 and st.st_size <= LIMIT,
                'Unsichere Datei: '+name)
        with os.fdopen(handle, 'rb', closefd=False) as src:
            raw = src.read(LIMIT+1)
        require(len(raw) == st.st_size, 'Datei gewechselt: '+name)
        return raw
    finally:
        os.close(handle)


def put(fd, name, data, mode, old=None):
    # Use an exclusive link for new files; replace only the checked launchd database.
    tmp = '.r3-'+secrets.token_hex(12)
    handle = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=fd)
    try:
        with os.fdopen(handle, 'wb') as out:
            out.write(data)
            out.flush()
            if os.geteuid() == 0:
                os.fchown(out.fileno(), 0, 0)
            os.fchmod(out.fileno(), mode)
            os.fsync(out.fileno())
        require(read(fd, name) == old, 'Datei bereits vorhanden oder verändert: '+name)
        if old is None:
            os.link(tmp, name, src_dir_fd=fd, dst_dir_fd=fd, follow_symlinks=False)
        else:
            require(name == PLIST, 'Ersetzen nicht erlaubt')
            os.replace(tmp, name, src_dir_fd=fd, dst_dir_fd=fd)
    finally:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(tmp, dir_fd=fd)
    require(read(fd, name) == data, 'Rücklesen fehlgeschlagen: '+name)


def host_pair():
    with tempfile.TemporaryDirectory(dir='/private/var/tmp' if sys.platform == 'darwin' else None) as td:
        dest = Path(td)/'host'
        sp.run([KEYGEN, '-q', '-t', 'ed25519', '-N', '', '-C', 'ROCK3A', '-f', dest], check=True, timeout=30)
        return dest.read_bytes(), key((Path(td)/'host.pub').read_bytes()) + b'\n'


def directives(raw, name):
    require(raw is not None, name+' fehlt')
    for number, line in enumerate(raw.decode().splitlines(), 1):
        line = line.partition('#')[0].strip()
        if not line:
            continue
        match = re.fullmatch(r'([A-Za-z][A-Za-z0-9]*)(?:\s*=\s*|\s+)(.+)', line)
        require(match, f'{name}:{number}: unbekanntes SSH-Format')
        yield number, match[1].lower(), match[2]


def apple_crypto(ssh):
    # Apple's conf/100-macos.conf includes /etc/ssh/crypto.conf. Inspect the SSD
    # via directory descriptors, never resolve the include against the running Mac.
    name = 'crypto.conf'
    try:
        meta = os.stat(name, dir_fd=ssh, follow_symlinks=False)
    except FileNotFoundError:
        return  # OpenSSH ignores an Include with no matching file.
    if stat.S_ISLNK(meta.st_mode):
        target_name = os.readlink(name, dir_fd=ssh)
        require(meta.st_uid == os.geteuid() and target_name == 'crypto/apple.conf',
                'crypto.conf: kein unterstützter Apple-Standardlink; Richtlinie unverändert')
        with directory(ssh, ('crypto',)) as folder:
            raw = read(folder, 'apple.conf')
        name = target_name
    else:
        raw = read(ssh, name)
    for number, option, _ in directives(raw, name):
        require(option in ('ciphers', 'kexalgorithms', 'macs'),
                f'{name}:{number}: unerwartete SSH-Regel {option}')


def existing(ssh, conf):
    active = list(directives(read(ssh, 'sshd_config'), 'sshd_config'))
    require(active and active[0][1] == 'include' and
            re.fullmatch(r'(?:/private)?/etc/ssh/sshd_config\.d/\*(?:\.conf)?', active[0][2]),
            'Kein führendes macOS-Include für sshd_config.d; SSH bleibt unverändert')

    def check(name, lines):
        for number, option, value in lines:
            if name == '100-macos.conf' and option == 'include' and value == '/etc/ssh/crypto.conf':
                apple_crypto(ssh)
                continue
            require(option not in ('match', 'include', 'allowusers', 'authorizedkeyscommand',
                                   'trustedusercakeys', 'hostkey', 'hostcertificate'),
                    f'{name}:{number}: unerwartete SSH-Regel {option}')

    check('sshd_config', active[1:])
    for name in os.listdir(conf):
        if name == CONFIG or (active[0][2].endswith('.conf') and not name.endswith('.conf')):
            continue
        require(name == '100-macos.conf', 'Fremde SSH-Zusatzkonfiguration vorhanden')
        check(name, directives(read(conf, name), name))


def change(ssh, conf, db, action, public, recheck):
    original = read(db, PLIST)
    require(original, 'disabled.plist fehlt')
    values = plistlib.loads(original)
    require(isinstance(values, dict) and (LABEL not in values or type(values[LABEL]) is bool), 'launchd-Format')
    st = os.stat(PLIST, dir_fd=db, follow_symlinks=False)
    mode = stat.S_IMODE(st.st_mode)
    require(mode in (0o600, 0o644) and st.st_gid == os.getegid(), 'Unbekannte Rechte der disabled.plist')
    files = [(ssh, HOST), (ssh, HOST+'.pub'), (ssh, AUTH), (conf, CONFIG)]
    receipt = read(ssh, RECEIPT)
    if action == 'undo':
        require(receipt, 'Keine ROCK-3A-SSH-Sicherung vorhanden')
        record = json.loads(receipt)
        saved = read(ssh, BACKUP)
        require(saved and digest(saved) == record['before'], 'Sicherung passt nicht')
        before = plistlib.loads(saved)
        require(isinstance(before, dict) and LABEL not in before, 'Unerwartete Sicherung')
        host = key(record['host'].encode()).decode()
        require(digest((host+'\n').encode()) == record['hashes'][HOST+'.pub'], 'Hostbindung widersprüchlich')
        pending = []
        for fd, name in files:
            data = read(fd, name)
            if data is not None:
                require(digest(data) == record['hashes'][name], 'Geänderte SSH-Datei: '+name)
                pending.append((fd, name, data))
        require(LABEL not in values or values[LABEL] is False, 'SSH seit Installation verändert')
        if LABEL in values:
            del values[LABEL]
            restored = saved if values == before else plistlib.dumps(values, fmt=plistlib.FMT_BINARY)
            recheck()
            put(db, PLIST, restored, mode, original)
        for fd, name, data in pending + [(ssh, RECEIPT, receipt), (ssh, BACKUP, saved)]:
            recheck()
            require(read(fd, name) == data, 'Rückbau abgebrochen: '+name)
            os.unlink(name, dir_fd=fd)
        return {'state': 'removed', 'host': host}

    require(action in ('check', 'install'), 'Ungültiger Modus')
    public = key(public)
    existing(ssh, conf)
    if receipt:
        record = json.loads(receipt)
        require(values.get(LABEL) is False and digest(read(ssh, BACKUP) or b'') == record['before'] and
                all(digest(read(fd, name) or b'') == record['hashes'][name] for fd, name in files) and
                read(conf, CONFIG) == POLICY and read(ssh, AUTH) == authorized(public),
                'Unvollständige oder abweichende Einrichtung; zuerst Rückbau prüfen')
        return {'state': 'installed', 'host': key(read(ssh, HOST+'.pub')).decode()}
    require(LABEL not in values, 'SSH ist schon konfiguriert; kein Überschreiben')
    for fd, name in files + [(ssh, BACKUP)]:
        require(read(fd, name) is None, 'Zieldatei bereits vorhanden: '+name)
    if action == 'check':
        return {'state': 'ready'}
    private, host = host_pair()
    changes = [(ssh, HOST, private, 0o600), (ssh, HOST+'.pub', host, 0o644),
               (ssh, AUTH, authorized(public), 0o600), (conf, CONFIG, POLICY, 0o644)]
    record = json.dumps({'before': digest(original), 'host': key(host).decode(),
                         'hashes': {n: digest(d) for _, n, d, _ in changes}}).encode()
    values[LABEL] = False
    enabled = plistlib.dumps(values, fmt=plistlib.FMT_BINARY if original.startswith(b'bplist') else plistlib.FMT_XML)
    created = []
    try:
        for fd, name, data, bits in [(ssh, BACKUP, original, 0o600), (ssh, RECEIPT, record, 0o600)] + changes:
            recheck()
            put(fd, name, data, bits)
            created.append((fd, name, data))
        recheck()
        put(db, PLIST, enabled, mode, original)
    except (OSError, ValueError, sp.SubprocessError, KeyError):
        # Never remove the key-only policy if launchd might already have been switched.
        if read(db, PLIST) == original:
            for fd, name, data in reversed(created):
                if read(fd, name) == data:
                    os.unlink(name, dir_fd=fd)
        raise
    return {'state': 'installed', 'host': key(host).decode()}


def authorized(public):
    return ('from="'+NETWORKS+'",restrict,pty ').encode() + public + b'\n'


def main():
    require(sys.platform == 'darwin' and os.geteuid() == 0 and os.environ.get('SUDO_UID'), 'Nur via SSH-Setup')
    os.umask(0o077)
    action, *ids = sys.argv[1:]
    public = sys.stdin.buffer.read(256)
    path = target(ids)
    with contextlib.ExitStack() as stack:
        root = os.open(path, DIR)
        stack.callback(os.close, root)
        opened = os.fstat(root)
        require(opened.st_dev == path.stat().st_dev and opened.st_uid == 0 and not opened.st_mode & 0o002,
                'Data: Eigentümer oder Modus nicht sicher')
        def recheck():
            require(os.path.samestat(opened, path.stat()), 'Data gewechselt')
        require(target(ids) == path, 'Data gewechselt')
        recheck()
        ssh = stack.enter_context(directory(root, ('private','etc','ssh')))
        conf = stack.enter_context(directory(ssh, ('sshd_config.d',)))
        db = stack.enter_context(directory(root, ('private','var','db','com.apple.xpc.launchd')))
        result = change(ssh, conf, db, action, public, recheck)
        recheck()
        print(json.dumps(result))


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, sp.SubprocessError, plistlib.InvalidFileException) as e:
        sys.exit('SSH-Helfer: '+str(e))
