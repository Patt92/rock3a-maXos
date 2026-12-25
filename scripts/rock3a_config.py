"""Local ROCK 3A profiles. Editing and inspecting a profile never invokes the build."""
from __future__ import annotations

import json
import os
import platform
import plistlib
import re
import runpy
import shutil
import stat
import subprocess
import sys
import tempfile
import zipfile
from xml.parsers.expat import ExpatError
from pathlib import Path

import hw_identity
import macos_account
import ssh_keys

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / 'config/rock3a-image.json'
EXAMPLE = ROOT / 'config/rock3a-image.example.json'
import kernel_builds as kb

SUPPORTED = {b.version: b.build for b in kb.BUILDS.values()}


class ConfigError(ValueError):
    pass


def defaults() -> dict:
    return json.loads(EXAMPLE.read_text())


def default_password() -> str:
    """The documented first-boot password of the template (change it after the first login)."""
    return defaults()['account']['password']


def stored_password(cfg: dict) -> bool:
    """A password other than the template's default is a secret and needs a private profile file."""
    return bool(cfg['account']['password']) and cfg['account']['password'] != default_password()


def merge(base: dict, override: dict, path: str = '') -> dict:
    if not isinstance(override, dict):
        raise ConfigError(f'{path or "Profil"} muss ein JSON-Objekt sein')
    for key, value in override.items():
        if key not in base:
            raise ConfigError(f'Unbekannter Schlüssel: {path}{key!r}')
        if type(value) is not type(base[key]):
            raise ConfigError(f'{path}{key}: falscher Typ (Schalter: true/false ohne Anführungszeichen)')
        if isinstance(value, dict):
            merge(base[key], value, f'{path}{key}.')
        else:
            if isinstance(value, str) and not value.isprintable() and value:
                raise ConfigError(f'{path}{key}: unzulässiges Steuerzeichen')
            base[key] = value
    return base


def unique_fields(items):
    obj = {}
    for key, value in items:
        if key in obj:
            raise ConfigError(f'Doppelter JSON-Schlüssel: {key}')
        obj[key] = value
    return obj


def read_profile(path: Path) -> dict:
    if path.is_symlink() or not path.is_file():
        raise ConfigError(f'{path}: lokale Profildatei fehlt oder ist ein Link. Zuerst ./rock3a-image configure')
    if path.stat().st_size > 65536:
        raise ConfigError('Profildatei zu groß (maximal 64 KiB)')
    try:
        cfg = merge(defaults(), json.loads(path.read_text(encoding='utf-8'), object_pairs_hook=unique_fields))
    except (UnicodeError, json.JSONDecodeError) as error:
        raise ConfigError(f'{path}: {error}') from None
    if stored_password(cfg) and (stat.S_IMODE(path.stat().st_mode) != 0o600 or path.stat().st_uid != os.getuid()):
        raise ConfigError(f'{path}: Passwort im Profil erfordert eigenen Besitz und chmod 600')
    return cfg


def path_of(value: str) -> Path:
    return ROOT / Path(value).expanduser()


def image_size(size: str) -> int:
    if not re.fullmatch(r'[1-9][0-9]{0,7}[gm]', size):
        raise ConfigError('Größe wie 48g oder 49152m angeben')
    n = int(size[:-1]) << (30 if size.endswith('g') else 20)
    if n < 24 << 30:
        raise ConfigError('Image-Größe mindestens 24g')
    return n


def validate_settings(cfg: dict) -> None:
    if cfg['os'] not in SUPPORTED:
        raise ConfigError(f"macOS {cfg['os']} ist nicht portiert; unterstützt: {', '.join(SUPPORTED)}")
    image_size(cfg['size'])
    if cfg['hostname'] and not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9-]{0,62}', cfg['hostname']):
        raise ConfigError('Ungültiger Hostname')
    if cfg['timezone'] and not re.fullmatch(r'[A-Za-z0-9_+-]+(/[A-Za-z0-9_+-]+)*', cfg['timezone']):
        raise ConfigError('Ungültige Zeitzone, z. B. Europe/Berlin')
    if cfg['language'] and not re.fullmatch(r'[a-z]{2,3}(-[A-Z][a-z]{3})?(-([A-Z]{2}|[0-9]{3}))?', cfg['language']):
        raise ConfigError('Ungültige Sprache, z. B. de-DE oder en-US (leer: Englisch, wie macOS ab Werk)')
    for field in ('ipsw', 'out'):
        if not cfg[field].strip():
            raise ConfigError(f'{field}: leerer Pfad')
    out = path_of(cfg['out'])
    if out.suffix != '.img' or out.resolve().is_relative_to(Path('/dev')):
        raise ConfigError('Ziel muss eine .img-Datei sein, kein Gerät')
    if out.resolve().is_relative_to((ROOT / 'images/boot').resolve()):
        raise ConfigError('Das Plattenimage darf nicht in images/boot liegen')
    account = cfg['account']
    if not account['full_name'].strip() or len(account['full_name']) > 64:
        raise ConfigError('account.full_name: 1 bis 64 Zeichen')
    if cfg['skip_setup']:
        try:
            macos_account.check_name(account['name'])
            secret = os.environ.get('MALUM_PASSWORD') or account['password']
            if secret:
                macos_account.check_password(secret)
        except ValueError as exc:
            raise ConfigError(str(exc)) from None
    else:
        if account['auto_login'] or stored_password(cfg):
            raise ConfigError('Mit Ersteinrichtung: account.auto_login ausschalten und account.password leer lassen.')
        if cfg['ssh']['enabled'] and not cfg['ssh']['root']:
            raise ConfigError('Ohne vorab angelegtes Konto ist kein Benutzer-SSH möglich. SSH ausschalten.')
    if cfg['ssh']['root'] and not cfg['ssh']['enabled']:
        raise ConfigError('ssh.root benötigt ssh.enabled')
    gfx = cfg['graphics']
    if gfx['present'] and not gfx['bootfb']:
        raise ConfigError('graphics.present benötigt graphics.bootfb')
    if (gfx['mfb'] or gfx['present_test']) and not gfx['present']:
        raise ConfigError('graphics.mfb und graphics.present_test benötigen graphics.present')
    if gfx['mali'] and not gfx['metal']:
        raise ConfigError('graphics.mali benötigt graphics.metal')
    if gfx['autostart'] and not gfx['mali']:
        raise ConfigError('graphics.autostart benötigt graphics.mali')
    if gfx['hdmi_hz'] not in (50, 60):
        raise ConfigError('graphics.hdmi_hz: 60 oder 50')
    labels = cfg['services']['disabled']
    if len(labels) > 256 or len(set(labels)) != len(labels) or not all(
            isinstance(label, str) and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,127}', label) for label in labels):
        raise ConfigError('services.disabled: höchstens 256 verschiedene launchd-Labels wie com.apple.homed')
    flags = cfg['services']['feature_flags_off']
    if len(flags) > 64 or len(set(flags)) != len(flags) or not all(
            isinstance(flag, str) and re.fullmatch(r'[A-Za-z0-9_]{1,64}/[A-Za-z0-9_]{1,64}', flag) for flag in flags):
        raise ConfigError('services.feature_flags_off: höchstens 64 verschiedene Einträge wie '
                          'BluetoothFeatures/SmartRoutingMacOS')
    hw = cfg['hardware']
    try:
        for _, field, _ in hw_identity.TEXT_FIELDS:
            if hw[field]:
                hw_identity.check_text(field, hw[field], 32)
        if hw['ecid']:
            hw_identity.parse_ecid(hw['ecid'])
    except ValueError as exc:
        raise ConfigError(f'hardware.{exc}') from None
    if not hw['product_name'].strip() or len(hw['product_name'].encode()) > hw_identity.PRODUCT_NAME_MAX:
        raise ConfigError(f'hardware.product_name: 1 bis {hw_identity.PRODUCT_NAME_MAX} Bytes')


def public_key(path: Path) -> None:
    if not path.is_file() or path.is_symlink():
        raise ConfigError(f'SSH ist an, aber {path} fehlt oder ist ein Link')
    try:
        keys = ssh_keys.authorized_keys(path.read_bytes().decode('utf-8'))
    except (UnicodeError, ValueError) as exc:
        raise ConfigError(f'{path}: {exc}') from None
    # ssh-keygen reads the authorized_keys format, options included; only public key lines reach it.
    result = subprocess.run(['/usr/bin/ssh-keygen', '-l', '-f', '-'], input=keys.encode() + b'\n',
                            capture_output=True, timeout=10)
    if result.returncode or len(result.stdout.splitlines()) != len(keys.splitlines()):
        raise ConfigError(f'{path}: ungültiger öffentlicher SSH-Schlüssel')


def ipsw_identity(path: Path) -> tuple[str, str]:
    try:
        with zipfile.ZipFile(path) as archive:
            info = archive.getinfo('BuildManifest.plist')
            if info.file_size > 64 << 20:
                raise ConfigError('BuildManifest zu groß')
            manifest = plistlib.loads(archive.read(info))
            if not isinstance(manifest, dict):
                raise ConfigError('Ungültiges BuildManifest')
            return str(manifest['ProductVersion']), str(manifest['ProductBuildVersion'])
    except (zipfile.BadZipFile, KeyError, plistlib.InvalidFileException, ValueError, RuntimeError, ExpatError) as exc:
        raise ConfigError(f'IPSW/BuildManifest nicht lesbar: {path.name} ({exc})') from None


def load_config(path: Path) -> dict:
    cfg = read_profile(path)
    validate_settings(cfg)
    ipsw = path_of(cfg['ipsw'])
    if not ipsw.is_file():
        raise ConfigError(f'IPSW fehlt: {ipsw}')
    version, build = ipsw_identity(ipsw)
    if (version, build) != (cfg['os'], SUPPORTED[cfg['os']]):
        raise ConfigError(f"{ipsw.name}: macOS {version} ({build}), Profil: {cfg['os']}")
    if not path_of(cfg['dtb']).is_file():
        raise ConfigError(f"Board-DTB fehlt: {cfg['dtb']}")
    if cfg['ssh']['enabled']:
        public_key(path_of(cfg['ssh']['authorized_keys']))
    return cfg


def yn(label: str, current: bool) -> bool:
    while True:
        choice = input(f"{label} [{'J/n' if current else 'j/N'}]: ").lower().strip()
        if not choice:
            return current
        if choice in ('j', 'ja', 'y', 'yes', 'n', 'nein', 'no'):
            return choice in ('j', 'ja', 'y', 'yes')
        print('Bitte j oder n eingeben.')


def ask(label, current):
    return input(f'{label} [{current}]: ').strip() or current


def save_profile(path: Path, cfg: dict) -> None:
    if path.is_symlink() or path.resolve() == EXAMPLE.resolve():
        raise ConfigError('Kein Schreiben auf Links oder in die Vorlage')
    if path.resolve().is_relative_to(ROOT.resolve()) and not (
            path.resolve() == CONFIG.resolve() or
            (path.resolve().parent == ROOT / 'config' and path.match('*.local.json'))):
        raise ConfigError('Im Projekt nur config/rock3a-image.json oder config/*.local.json verwenden')
    if stored_password(cfg):
        raise ConfigError('Der Assistent speichert keine Passwörter (außer dem Standardpasswort der Vorlage)')
    validate_settings(cfg)
    with tempfile.NamedTemporaryFile('w', encoding='utf-8', dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        try:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
            f.write('\n')
            f.flush()
            os.fsync(f.fileno())
            os.replace(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)


def summary(cfg):
    def mode(flag):
        return 'an' if flag else 'aus'
    ssh, account, gfx = cfg['ssh'], cfg['account'], cfg['graphics']
    print(f"macOS {cfg['os']} · {cfg['ipsw']} → {cfg['out']} ({cfg['size']})")
    setup = (f"Ersteinrichtung übersprungen · Konto {account['name']}" if cfg['skip_setup']
             else 'macOS-Ersteinrichtung beim ersten Start · kein vorab angelegtes Konto')
    print(f"{cfg['hostname']} · {cfg['timezone']} · {cfg['language'] or 'Sprache: macOS-Vorgabe'} · {setup}")
    print(f"Automatische Anmeldung: {mode(account['auto_login'])} · SSH: {mode(ssh['enabled'])}" +
          (f" ({'root' if ssh['root'] else account['name']}, {ssh['authorized_keys']})" if ssh['enabled'] else ''))
    print(f"Verbose: {mode(cfg['verbose'])} · Diagnose mit Watchdog: {mode(cfg['log'])} · SSH-Logabruf: {mode(cfg['fetch_logs'])}")
    print('Grafik: ' + ', '.join(f'{key}={value if key == "hdmi_hz" else mode(value)}' for key, value in gfx.items()))
    print(f"USB-OTG-Port als Host (5 V am Port): {mode(cfg['usb']['otg_host'])}")
    print(f"Ruhezustand: {mode(cfg['power']['sleep'])} · Bildschirmschoner: {mode(cfg['power']['screensaver'])}"
          f" · abgeschaltete Dienste: {len(cfg['services']['disabled'])}"
          f" (services.disabled im Profil) · abgeschaltete Feature-Flags: "
          f"{', '.join(cfg['services']['feature_flags_off']) or 'keine'}")
    hw = cfg['hardware']
    print(f"Modellname: {hw['product_name']} · Seriennummer: {hw['serial_number'] or 'leer'}" +
          ''.join(f" · {label}: {hw[key]}" for key, label in (
              ('mlb_serial_number', 'MLB'), ('model_number', 'Modellnummer'), ('region_info', 'Region'),
              ('regulatory_model_number', 'Zulassungsmodell')) if hw[key]) +
          f" · Hardware-UUID: {hw_identity.platform_uuid(hw_identity.parse_ecid(hw['ecid']) if hw['ecid'] else 0)}")
    if cfg['skip_setup'] and account['password'] == default_password():
        print(f"Standardpasswort der Vorlage für {account['name']}: nach dem ersten Login ändern.")
    if account['auto_login']:
        print('Achtung: Auto-Login speichert das Passwort reversibel. Der Builder behält eine lokale Kopie.')


def configure(path: Path) -> None:
    exists = path.exists()
    cfg = read_profile(path) if exists else defaults()
    print('ROCK 3A · Lokales Profil · Enter übernimmt die Vorgabe, Strg+C bricht ab.')
    if not exists:
        choices = sorted((ROOT / 'downloads').glob('*.ipsw'))
        if len(choices) == 1:
            cfg['ipsw'] = str(choices[0].relative_to(ROOT))
    cfg['ipsw'] = ask('IPSW', cfg['ipsw'])
    if path_of(cfg['ipsw']).is_file():
        version, build = ipsw_identity(path_of(cfg['ipsw']))
        if SUPPORTED.get(version) != build:
            raise ConfigError(f'macOS {version} ({build}) nicht unterstützt; erwartet: ' +
                              ', '.join(f'{v} ({b})' for v, b in SUPPORTED.items()))
        cfg['os'] = version
    for key, label in [('out', 'Zieldatei'), ('size', 'Image-Größe'), ('hostname', 'Hostname'), ('timezone', 'Zeitzone'),
                       ('language', 'Sprache (z. B. de-DE, en-US)')]:
        cfg[key] = ask(label, cfg[key])
    account, ssh, gfx = cfg['account'], cfg['ssh'], cfg['graphics']
    cfg['skip_setup'] = yn('macOS-Ersteinrichtung überspringen und Admin vorab anlegen?', cfg['skip_setup'])
    if stored_password(cfg):
        if not yn('Gespeichertes Passwort beim Speichern aus diesem Profil entfernen?', False):
            print('Nicht gespeichert.')
            return
        account['password'] = ''
    if cfg['skip_setup']:
        if account['password']:
            print(f'Standardpasswort der Vorlage ({account["password"]}); MALUM_PASSWORD ersetzt es beim Image-Schritt.')
        else:
            print('Das Passwort wird beim Image-Schritt abgefragt, sofern MALUM_PASSWORD nicht gesetzt ist.')
        account['name'] = ask('Lokales Administratorkonto (Kurzname, klein)', account['name'])
        account['full_name'] = ask('Anzeigename', account['full_name'])
        account['auto_login'] = yn('Automatisch anmelden (Passwort wiederherstellbar!)?', account['auto_login'])
        ssh['enabled'] = yn('SSH im Image anfordern?', ssh['enabled'])
        ssh['root'] = ssh['enabled'] and yn('Schlüssel für root statt für das Konto?', ssh['root'])
    else:
        account['auto_login'] = False
        account['password'] = ''
        print('Konto erst im macOS-Assistenten einrichten. Benutzer-SSH und Auto-Login sind aus.')
        ssh['enabled'] = yn('Root-SSH ausdrücklich anfordern?', ssh['enabled'] and ssh['root'])
        ssh['root'] = ssh['enabled']
    if ssh['enabled']:
        ssh['authorized_keys'] = ask('Datei mit einem öffentlichen OpenSSH-Schlüssel', ssh['authorized_keys'])
    cfg['verbose'] = yn('Textkonsole statt Logo?', cfg['verbose'])
    cfg['log'] = yn('Diagnoseboot mit automatischem Neustart (Watchdog)?', cfg['log'])
    if cfg['log']:
        cfg['dtb'] = ask('Board-DTB', cfg['dtb'])
    cfg['fetch_logs'] = yn('Manuellen SSH-Logabruf für ein bereits erreichbares Board erlauben?', cfg['fetch_logs'])
    gfx['bootfb'] = yn('Boot-Framebuffer veröffentlichen?', gfx['bootfb'])
    gfx['present'] = gfx['bootfb'] and yn('Bildausgabe über IOSurface?', gfx['present'])
    gfx['mfb'] = gfx['present'] and yn('IOMobileFramebuffer?', gfx['mfb'])
    gfx['metal'] = yn('Metal-Gerät anfordern?', gfx['metal'])
    gfx['mali'] = gfx['metal'] and yn('Mali-G52-Treiber laden?', gfx['mali'])
    gfx['autostart'] = gfx['mali'] and yn('WindowServer ab Boot auf der Mali rendern lassen (experimentell)?',
                                          gfx['autostart'])
    gfx['hdmi_hz'] = 50 if yn('HDMI mit 50 statt 60 Hz (z. B. PiKVM V1–V3)?', gfx['hdmi_hz'] == 50) else 60
    cfg['usb']['otg_host'] = yn('OTG-Port als USB-Host (legt 5 V an; nie mit einem zweiten Rechner verbinden)?',
                                cfg['usb']['otg_host'])
    cfg['power']['sleep'] = yn('Ruhezustand und Bildschirm-Ruhezustand erlauben (der ROCK wacht nicht wieder auf)?',
                               cfg['power']['sleep'])
    cfg['power']['screensaver'] = yn('Bildschirmschoner nach 20 Minuten (Aerial-Video, auf dem ROCK sehr langsam)?',
                                     cfg['power']['screensaver'])
    gfx['present_test'] = gfx['present'] and yn('RGB-Test mit Pfeil beim Start?', gfx['present_test'])
    cfg = merge(defaults(), cfg)
    validate_settings(cfg)
    summary(cfg)
    if yn(f'{path} ' + ('ersetzen?' if exists else 'speichern?'), not exists):
        save_profile(path, cfg)
        print('Profil gespeichert. Vorprüfung: ./rock3a-image check (ggf. --config angeben)')
    else:
        print('Nicht gespeichert.')


def check(cfg: dict, bundle: Path | None, boot: Path) -> int:
    """Report prerequisites without generating wrappers, running sudo or starting the builder."""
    summary(cfg)
    issues = []
    out = path_of(cfg['out'])
    if out.exists() or out.is_symlink():
        issues.append('Zieldatei existiert bereits; anderen Dateinamen wählen.')
    n = image_size(cfg['size'])
    print(f'Zieldatenträger: mindestens {n:,} Bytes, logische Sektoren mit 512 Bytes.')
    # Conservative fresh-run estimate: extraction budget as in malum_install, full image allocation.
    space = {}
    for directory, need in ((ROOT / 'build', 40_000_000_000), (out.parent, n)):
        parent = directory.resolve()
        while not parent.exists():
            parent = parent.parent
        if not parent.is_dir():
            raise ConfigError(f'Kein Verzeichnis: {parent}')
        dev = parent.stat().st_dev
        space[dev] = (parent, need + space.get(dev, (None, 0))[1])
    for parent, need in space.values():
        free = shutil.disk_usage(parent).free
        print(f'{parent}: {free / 1e9:.1f} GB frei, Planwert für Neubau {need / 1e9:.1f} GB.')
        if free < need:
            issues.append(f'Freier Platz unter Planwert: {parent}')
    tc = runpy.run_path(str(ROOT / 'scripts/rock3a-toolchain.py'))
    needed = ['clang++', 'ld.lld', 'llvm-objcopy', 'llvm-nm']
    if not all(shutil.which(tool) for tool in tc['GNU']):
        llvm = tc['llvm_bin']()
        if llvm is None:
            issues.append('LLVM mit LLD für die Cross-Compiler fehlt (macOS: brew install llvm lld).')
        else:
            for name in ('clang', 'llvm-objdump', 'llvm-objcopy', 'llvm-nm'):
                if not os.access(llvm / name, os.X_OK):
                    issues.append(f'Werkzeug fehlt: {llvm / name}')
            lld = tc['lld_bin'](llvm)
            if lld is None or not os.access(lld / 'ld.lld', os.X_OK):
                issues.append('ld.lld fehlt (macOS: brew install lld).')
            if os.access(llvm / 'clang++', os.X_OK):
                needed = []
    missing = [name for name in needed if not shutil.which(name)]
    if missing:
        issues.append('Fehlende Werkzeuge: ' + ', '.join(missing))
    if sys.platform == 'darwin':
        if platform.machine() != 'arm64':
            issues.append('Apple-Silicon-Mac mit nativem arm64-Python benötigt.')
        for tool in ('/usr/bin/aea', '/usr/sbin/diskutil', '/usr/bin/hdiutil', '/usr/bin/codesign', '/usr/bin/clang'):
            if not os.access(tool, os.X_OK):
                issues.append(f'Mac-Werkzeug fehlt: {tool}')
    else:
        print('Kein Mac: APFS und SSD werden nicht geprüft.')
    if sys.platform.startswith('linux'):
        import ctypes.util
        lib = os.environ.get('MALUM_LZFSE_SO')
        if not (Path(lib).is_file() if lib else ctypes.util.find_library('lzfse')):
            issues.append('liblzfse für eine frische IPSW-Extraktion fehlt (MALUM_LZFSE_SO).')
    if not cfg['skip_setup'] and (not bundle or not all(cfg['graphics'][k] for k in ('bootfb', 'present', 'mfb', 'metal'))):
        issues.append('Der grafische Setup-Assistent benötigt Bildausgabe, Metal-Bundle und WindowServer.')
    if cfg['graphics']['metal'] and not bundle:
        print('Hinweis: Kein lokales Metal-Bundle. Der Image-Schritt baut es nicht selbst.')
    if not cfg['graphics']['metal'] and bundle:
        print('Hinweis: Der Image-Schritt wählt vorhandene Bundles unabhängig vom Metal-Schalter aus.')
    token = boot / 'R3ID.TXT'
    if boot.is_dir() and ((boot / 'boot.scr').is_file() or any(boot.glob('*.img'))):
        if any(f.name != 'rock-boot.img' for f in boot.glob('*.img')) or not token.is_file() \
                or (token.stat().st_size == 32) != cfg['log']:
            issues.append('images/boot enthält ein anderes Profil. Keine Dateien wurden entfernt.')
    for item in issues:
        print('Prüfen:', item, file=sys.stderr)
    print('Nur Profil- und Werkzeugprüfung, keine Flash-Freigabe.')
    return 2 if issues else 0
