"""Read existing ROCK 3A logs. Never mount, reset, change services, or write to the source."""
from __future__ import annotations

import contextlib
import io
import os
import re
import runpy
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import rock3a_config as profiles

HERE = Path(__file__).resolve().parent
# Allow only the board's own diagnostics. No caller-supplied remote command or file name.
GRAPHICS = ('malum-rock3a-cpu.log', 'malum-rock3a-ws.log', 'malum_present.log',
            'malum_composite.log', 'malum_ws_air.log')
DUMPS = {'PANIC.BIN': 0x20000, 'MSGHDR.BIN': 0x2000, 'MSGBUF.BIN': 0x101000, 'MLOG.BIN': 0x41000}


def copy_input(src: Path, dest: Path, limit: int) -> bool:
    try:
        mode = src.lstat().st_mode
    except FileNotFoundError:
        return False
    if not stat.S_ISREG(mode):
        raise ValueError(f'Keine reguläre Logdatei: {src.name}')
    with os.fdopen(os.open(src, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError(f'Quelle gewechselt: {src.name}')
        data = stream.read(limit + 1)
    if not data or len(data) > limit:
        raise ValueError(f'Ungültige Größe: {src.name}')
    (dest / src.name).write_bytes(data)
    return True


def from_boot(source: Path, dest: Path) -> None:
    source = source.expanduser()
    if source.is_symlink() or not source.is_dir():
        raise ValueError('BOOT oder einen vorhandenen Dump-Ordner angeben, kein Gerät und keinen Link.')
    folder = source / 'R3LOG'
    if folder.is_symlink():
        raise ValueError('R3LOG ist ein Link')
    if not folder.is_dir():
        folder = source
    items = {name for name, limit in DUMPS.items() if copy_input(folder / name, dest, limit)}
    if not items:
        raise ValueError('Keine RAM-Abzüge vorhanden. Der Abruf startet keinen Diagnoselauf.')
    layout = 'MLOGLAYOUT.JSON'
    if not copy_input(folder / layout, dest, 65536):
        if folder.name.upper() == 'R3LOG':
            copy_input(folder.parent / layout, dest, 65536)
    pair = {'MSGHDR.BIN', 'MSGBUF.BIN'}
    if items & pair and (not pair <= items or not (dest / layout).exists()):
        print('Kernelpuffer unvollständig oder Layout fehlt; keine Kerneltext-Auswertung.', file=sys.stderr)
    reader = runpy.run_path(str(HERE / 'rock3a-mlog-read.py'))
    # The decoder also prints arbitrary text from RAM. Keep that in a file, not in the terminal.
    with contextlib.redirect_stdout(io.StringIO()) as report:
        try:
            rc = reader['main'](['rock3a-mlog-read.py', str(dest)])
        except (KeyError, TypeError, IndexError, OverflowError, AttributeError) as exc:
            raise ValueError('Ungültiges MLOGLAYOUT.JSON') from exc
    if rc:
        raise ValueError('Keine dekodierbaren RAM-Logs. Bei MSGBUF werden Header und Layout benötigt.')
    (dest / 'Bericht.txt').write_text(report.getvalue().rsplit('Klartexte in ', 1)[0], encoding='utf-8')


def ssh_client(args) -> list[str]:
    cfg = profiles.read_profile(args.config)
    if not cfg['fetch_logs']:
        raise ValueError('SSH-Logabruf ist aus. In configure separat erlauben (fetch_logs).')
    ip = runpy.run_path(str(HERE / 'rock3a-session.py'))['board'](args.ssh)
    # the profile's keys belong to root with ssh.root, otherwise to the account
    if not cfg['skip_setup'] and not cfg['ssh']['root'] and args.user is None:
        raise ValueError('Kein Profilkonto: für den SSH-Abruf --user mit dem tatsächlichen Benutzernamen angeben.')
    user = args.user if args.user is not None else 'root' if cfg['ssh']['root'] else cfg['account']['name']
    if not re.fullmatch(r'[a-z][a-z0-9_]{0,30}', user):
        raise ValueError('Ungültiger SSH-Benutzer')
    cmd = ['/usr/bin/ssh', '-F', '/dev/null', '-nT', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=8',
           '-o', 'ConnectionAttempts=1', '-o', 'StrictHostKeyChecking=yes', '-o', 'UpdateHostKeys=no',
           '-o', 'PreferredAuthentications=publickey', '-o', 'ForwardAgent=no', '-o', 'ClearAllForwardings=yes']
    if args.identity:
        key = args.identity.expanduser().absolute()
        if not key.is_file():
            raise ValueError('Lokale SSH-Identität fehlt')
        cmd += ['-i', str(key), '-o', 'IdentitiesOnly=yes']
    if args.known_hosts:
        known = args.known_hosts.expanduser().absolute()
        if not known.is_file() or any(c.isspace() or c in '%"\\$\'' for c in str(known)):
            raise ValueError('Hostschlüsseldatei fehlt oder Pfad enthält Sonderzeichen')
        cmd += ['-o', 'UserKnownHostsFile=' + str(known), '-o', 'GlobalKnownHostsFile=/dev/null']
    if args.host_alias is not None:
        if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9.-]{0,252}', args.host_alias):
            raise ValueError('Ungültiger Host-Alias')
        cmd += ['-o', 'HostKeyAlias=' + args.host_alias]
    return [*cmd, user + '@' + ip]


def from_ssh(cmd: list[str], dest: Path) -> None:
    count = 0
    for name in GRAPHICS:
        remote = (f'f=/private/tmp/{name}; [ -f "$f" ] && [ ! -L "$f" ] && [ -r "$f" ] || exit 44; '
                  'exec /usr/bin/tail -c 1048576 "$f"')
        result = subprocess.run([*cmd, remote], capture_output=True, timeout=25,
                                env={k: v for k, v in os.environ.items() if k != 'MALUM_PASSWORD'})
        if result.returncode == 44:
            print(f'{name}: fehlt oder nicht lesbar')
            continue
        if result.returncode:
            raise ValueError(f'SSH-Fehler {result.returncode} bei {name}. Zugang und bekannten Hostschlüssel prüfen.')
        if len(result.stdout) > 1 << 20:
            raise ValueError(f'Unerwartete Ausgabe für {name}')
        if result.stdout:
            (dest / name).write_bytes(result.stdout)
            count += 1
    if not count:
        raise ValueError('Keine lesbaren, nichtleeren Grafiklogs vorhanden.')


def collect(args, output: Path) -> int:
    if args.boot and any(x is not None for x in (args.user, args.identity, args.known_hosts, args.host_alias)):
        raise ValueError('SSH-Optionen nur zusammen mit --ssh verwenden')
    cmd = ssh_client(args) if args.ssh is not None else None
    if output.is_symlink():
        raise ValueError('Das Logziel darf kein Link sein')
    if args.boot and output.resolve().is_relative_to(args.boot.expanduser().resolve()):
        raise ValueError('Das Logziel darf nicht im Quellordner liegen')
    output.mkdir(mode=0o700, exist_ok=True)
    label = 'ssh' if cmd else 'boot'
    with tempfile.TemporaryDirectory(dir=output, prefix='.abruf-') as td:
        tmp = Path(td)
        if cmd:
            from_ssh(cmd, tmp)
        else:
            from_boot(args.boot, tmp)
        target = output / (time.strftime('%Y%m%d-%H%M%S-') + label + '-' + tmp.name[-8:])
        if os.path.lexists(target):
            raise ValueError('Logziel ist bereits belegt')
        tmp.rename(target)
    print(f'Lokale Kopie: {target}')
    return 0
