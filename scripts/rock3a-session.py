#!/usr/bin/env python3
"""Temporary ROCK SSH access via a separate Mac agent. No private-key export or changes on the board."""
import argparse
import base64
import ipaddress
import os
from pathlib import Path
import runpy
import shlex
import stat
import subprocess as sp
import sys
import tempfile
import time

TTL = 1800
ALIAS = 'malum-rock3a'
HERE = Path(__file__).resolve().parent


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def board(address):
    ip = ipaddress.IPv4Address(address)
    require(any(ip in ipaddress.IPv4Network(n) for n in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16')),
            'Nur eine private Board-IP aus dem DHCP-Lease verwenden')
    return str(ip)


def check_pin(data):
    fields = data.split()
    require(len(fields) == 3 and fields[:2] == [ALIAS.encode(), b'ssh-ed25519'], 'Hostbindung fehlt')
    raw = base64.b64decode(fields[2], validate=True)
    require(len(raw) == 51 and raw[:19] == b'\x00\x00\x00\x0bssh-ed25519\x00\x00\x00\x20', 'Hostbindung ungültig')
    return b' '.join(fields) + b'\n'


def runtime():
    directory = Path('/run/user') / str(os.getuid())
    s = directory.lstat()
    require(stat.S_ISDIR(s.st_mode) and s.st_uid == os.getuid() and not s.st_mode & 0o077, 'Unsicherer Laufzeitordner')
    return directory/'malum-rock3a-session'


def socket_path(value):
    path = Path(value)
    require(path.is_absolute(), 'SSH-Agent fehlt')
    s = path.lstat()
    require(stat.S_ISSOCK(s.st_mode) and s.st_uid == os.getuid(), 'Kein eigener Agent-Socket')
    return str(path)


def command(folder):
    s = folder.lstat()
    require(stat.S_ISDIR(s.st_mode) and s.st_uid == os.getuid() and not s.st_mode & 0o077, 'Unsichere Sitzung')
    expires, ip, sock = (folder/'session').read_text().splitlines()
    require(0 < float(expires) - time.monotonic() <= TTL, 'Sitzung abgelaufen')
    check_pin((folder/'host').read_bytes())
    return ['/usr/bin/ssh', '-F', '/dev/null', '-T', '-o', 'IdentityAgent='+socket_path(sock),
            '-o', 'IdentityFile=none', '-o', 'BatchMode=yes', '-o', 'PreferredAuthentications=publickey',
            '-o', 'ForwardAgent=no', '-o', 'ClearAllForwardings=yes', '-o', 'HostKeyAlias='+ALIAS,
            '-o', 'UserKnownHostsFile='+str(folder/'host'), '-o', 'GlobalKnownHostsFile=/dev/null',
            '-o', 'StrictHostKeyChecking=yes', '-o', 'HostKeyAlgorithms=ssh-ed25519', '-o', 'ConnectTimeout=6',
            'root@'+board(ip)]


def receive(ip):
    import fcntl
    import select
    require(sys.platform.startswith('linux') and os.getuid() != 0, 'Nur für den Entwicklungsrechner')
    sock = socket_path(os.environ.get('SSH_AUTH_SOCK', ''))
    pin = check_pin(sys.stdin.buffer.readline(256))
    folder = runtime()
    folder.mkdir(mode=0o700, exist_ok=True)
    s = folder.lstat()
    require(stat.S_ISDIR(s.st_mode) and s.st_uid == os.getuid() and not s.st_mode & 0o077, 'Unsicheres Sitzungsverzeichnis')
    with (folder/'lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        until = time.monotonic()+TTL
        try:
            (folder/'host').write_bytes(pin)
            (folder/'session').write_text(f'{until}\n{board(ip)}\n{sock}\n')
            sp.run(command(folder)+['hostname; /usr/bin/sw_vers; uptime'], check=True, timeout=20)
            print('ROCK verbunden. Fenster offen lassen. Ctrl+C beendet die Freigabe.', flush=True)
            select.select([sys.stdin], [], [], max(0, until-time.monotonic()))
        finally:
            for name in ('session','host'):
                (folder/name).unlink(missing_ok=True)


def share(ip, dev):
    require(sys.platform == 'darwin' and os.getuid() != 0, 'Auf dem Mac ohne sudo starten')
    require(not dev.startswith('-') and dev.count('@') == 1 and not any(ch.isspace() for ch in dev),
            'Entwicklungsrechner als Benutzer@Host angeben')
    setup = runpy.run_path(str(HERE/'ssh.py'))
    for name in ('KEY', 'KNOWN'):
        setup['owned_file'](setup[name])
    pin = check_pin(setup['KNOWN'].read_bytes())
    print('30 Minuten Root-Zugriff auf den ROCK für den Entwicklungsrechner:', dev, flush=True)
    print('Nur der separate ROCK-Schlüssel wird über einen temporären SSH-Agent verfügbar.', flush=True)
    with tempfile.TemporaryDirectory(dir='/tmp', prefix='r3-') as td:
        sock = str(Path(td)/'a')
        env = dict(os.environ, SSH_AUTH_SOCK=sock)
        agent = sp.Popen(['/usr/bin/ssh-agent', '-D', '-a', sock, '-t', str(TTL)], stdout=sp.DEVNULL)
        try:
            for _ in range(100):
                if Path(sock).exists() or agent.poll() is not None:
                    break
                time.sleep(0.02)
            socket_path(sock)
            sp.run(['/usr/bin/ssh-add', '-t', str(TTL), setup['KEY']], env=env, check=True, timeout=120)
            keys = sp.check_output(['/usr/bin/ssh-add','-L'], env=env, timeout=10).splitlines()
            require(len(keys) == 1 and keys[0].startswith(b'ssh-ed25519 '), 'Agent nicht isoliert')
            remote = 'cd Projects/Debugging/ProjectMalum-rock3a && exec python3 -I scripts/rock3a-session.py receive '+board(ip)
            # Authentication to dev uses the Mac's normal setup; forward only the new agent socket.
            args = ['/usr/bin/ssh', '-T', '-S', 'none', '-o', 'ForwardAgent='+sock, '-o', 'StrictHostKeyChecking=yes',
                    '-o', 'ClearAllForwardings=yes', '-o', 'ServerAliveInterval=15', '-o', 'ServerAliveCountMax=2', dev, remote]
            with sp.Popen(args, stdin=sp.PIPE) as session:
                try:
                    session.stdin.write(pin)
                    session.stdin.flush()
                    rc = session.wait(timeout=TTL+10)
                    require(rc == 0, 'Sitzung beendet, Status '+str(rc))
                finally:
                    session.stdin.close()
                    if session.poll() is None:
                        session.terminate()
        finally:
            agent.terminate()
            agent.wait(timeout=5)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest='mode', required=True)
    send = actions.add_parser('share')
    send.add_argument('ip')
    send.add_argument('dev')
    actions.add_parser('receive').add_argument('ip')
    actions.add_parser('exec').add_argument('args', nargs='+')
    a = parser.parse_args()
    if a.mode == 'share':
        share(board(a.ip), a.dev)
    elif a.mode == 'receive':
        receive(board(a.ip))
    else:
        cmd = command(runtime()) + [shlex.join(a.args)]
        os.execv(cmd[0], cmd)


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        print('Freigabe beendet.')
    except (ValueError, OSError, sp.SubprocessError) as exc:
        sys.exit(f'SSH-Sitzung: {exc}')
