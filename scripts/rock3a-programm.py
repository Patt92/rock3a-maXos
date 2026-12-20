#!/usr/bin/env python3
"""Build and exercise an IOSurface sender for the installed run-14 diagnostic kernel."""
import argparse
import hashlib
import ipaddress
import os
from pathlib import Path
import platform
import runpy
import subprocess as sp
import sys
import tempfile

HERE = Path(__file__).resolve().parent
NAME = 'rock3a-present'


def run(cmd, **kwargs):
    return sp.run(cmd, check=True, timeout=90, **kwargs)


def build(folder, cpu=False):
    # Always compile locally with the Mac SDK. The CPU mode uses the original plug-in's C section.
    binary = folder/NAME
    flags = ['-DR3_CPU'] if cpu else []
    run(['/usr/bin/xcrun', '--sdk', 'macosx', 'clang', '-arch', 'arm64', '-mmacosx-version-min=13.0',
         '-std=gnu17', '-O2', '-Wall', '-Wextra', '-Werror', *flags, HERE/(NAME+'.c'), '-framework', 'CoreFoundation',
         '-framework', 'IOSurface', '-framework', 'IOKit', '-o', binary])
    run(['/usr/bin/codesign', '--verify', '--strict', binary])
    run([binary, '--local'])
    return binary


def board_ip(text):
    ip = ipaddress.IPv4Address(text)
    if not any(ip in ipaddress.IPv4Network(net) for net in ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16')):
        raise ValueError('Nur die private IPv4-Adresse des ROCK 3A aus dem DHCP-Lease verwenden')
    return str(ip)


def test(binary, address):
    # No password fallback or host-key bypass. Only an existing root session may open the test client.
    host = 'root@' + board_ip(address)
    setup = runpy.run_path(str(HERE / ('ssh.py' if (HERE/'ssh.py').is_file() else 'rock3a-ssh.py')))
    if os.path.lexists(setup['KNOWN']) or os.path.lexists(setup['KEY']):
        ssh = setup['client'](address)[:-1]
    else:
        ssh = ['/usr/bin/ssh', '-T', '-o', 'ConnectTimeout=8', '-o', 'ConnectionAttempts=1',
               '-o', 'PreferredAuthentications=publickey', '-o', 'StrictHostKeyChecking=ask',
               '-o', 'ForwardAgent=no', '-o', 'ClearAllForwardings=yes']
    preflight = ('set -eu; test "$(/usr/bin/id -u)" = 0; '
                 '/usr/sbin/ioreg -r -n MalumRock3aPresent -d 1 | /usr/bin/grep -q MalumRock3aPresent; ')
    run([*ssh, host, preflight + 'printf "ROCK 3A: Dienst gefunden.\\n"'], stdin=sp.DEVNULL)
    data = binary.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    # One private directory on the board, no daemon, no fixed executable path. The trap can only
    # remove this invocation's file. The watchdog may interrupt cleanup on a hard reset.
    remote = preflight + '''
umask 077
d=$(/usr/bin/mktemp -d /private/tmp/r3-present.XXXXXXXX)
trap '/bin/rm -f "$d/test"; /bin/rmdir "$d"' EXIT
trap 'exit 1' HUP INT TERM
/bin/dd of="$d/test" bs=65536
hash=$(/usr/bin/shasum -a 256 "$d/test")
test "${hash%% *}" = "DIGEST" || { printf 'Pruefsumme falsch\\n' >&2; exit 1; }
/bin/chmod 700 "$d/test"
"$d/test" --board
'''
    run([*ssh, host, remote.replace('DIGEST', digest)], input=data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--board', metavar='IP', help='Nur mit bestehendem Root-SSH-Zugang: Test am ROCK 3A')
    parser.add_argument('--cpu', action='store_true', help='CPU-Rastertest mit Pixelvergleich aus dem Quellcode bauen')
    args = parser.parse_args()
    if sys.platform != 'darwin' or platform.machine() != 'arm64' or os.geteuid() == 0:
        raise ValueError('Auf dem Apple-Silicon-Mac ohne sudo ausführen')
    if args.board is not None:
        board_ip(args.board)
    tool = runpy.run_path(str(HERE/'run.py'))
    package = tool['Package'](HERE)
    required = ['programm.py', NAME+'.c', NAME+'.h']
    if args.cpu:
        required += ['rv_cpu.inc', 'pixels.h', 'fragment_blend.h', 'fragment_inputs.h', 'rock3a-raster.h']
    for name in required:
        if name not in package.hash:
            raise ValueError('Unvollständiges Paket: '+name)
    with tempfile.TemporaryDirectory(prefix='r3-present-') as td:
        binary = build(Path(td), cpu=args.cpu)
        if args.board is not None:
            test(binary, args.board)


if __name__ == '__main__':
    try:
        main()
    except sp.CalledProcessError as exc:
        sys.exit(f'Fehler: {Path(exc.cmd[0]).name}, Status {exc.returncode}. Siehe Meldung oben.')
    except sp.TimeoutExpired:
        sys.exit('Zeitlimit erreicht. Keine automatische Wiederholung.')
    except (OSError, ValueError, KeyError) as exc:
        sys.exit(f'Abbruch: {exc}')
