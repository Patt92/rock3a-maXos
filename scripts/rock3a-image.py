#!/usr/bin/env python3
"""Build Malum for the Radxa ROCK 3A (RK3568) from one JSON config.

  configure   interactively create or edit a local profile
  check       inspect profile, IPSW identity, tools and space without starting a build
  logs        copy existing logs from a mounted BOOT volume or from a running board
  boot    build images/boot (translated kernel, boot.scr, DTB, log token) — Linux or macOS
  image   build images/<out> from images/boot — macOS with sudo (APFS needs macOS)
  all     boot, then image on macOS

The IPSW and the board DTB are user-supplied files; nothing from Apple is in the repository.
Config: config/rock3a-image.json (copy config/rock3a-image.example.json). The password is read
from MALUM_PASSWORD or asked for; a password in the file requires the file to be 0600.
See ROCK3A-INSTALL.md and docs/ROCK3A.md.
"""
from __future__ import annotations

import argparse
import getpass
import hashlib
import importlib.util
import os
import plistlib
import subprocess as sp
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
XLATE = ROOT / "malum-xlate"
KEXT = ROOT / "malum-kext"
BOOT = ROOT / "images/boot"
WORK = ROOT / "build/rock3a-image"
ROOTFS = ROOT / "build/macos27-rootfs"
# 32 bytes; config/rock3a-boot.cmd only checks the size. The second line pads the five-character builds.
LOG_TOKENS = {"26B131": b"ROCK3A-MALUM-26B131-BOOT-V2-LOG\n",
              "26C62": b"ROCK3A-MALUM-26C62-BOOT-V2-LOG\n\n",
              "26C91": b"ROCK3A-MALUM-26C91-BOOT-V2-LOG\n\n"}
# R3ID.TXT must exist on every BOOT: the script reads it first and stops without it ("BOOT partition
# not readable"), after which U-Boot falls through to network boot. Any size but 32 bytes boots without
# the RAM log; 26B131's is the one scripts/rock3a-logfix.py switches.
OFF_TOKENS = {"26B131": b"ROCK3A-MALUM-26B131\n", "26C62": b"ROCK3A-MALUM-26C62\n",
              "26C91": b"ROCK3A-MALUM-26C91\n"}


def boot_token(cfg: dict) -> bytes:
    """Contents of R3ID.TXT: 32 bytes arm the RAM log and watchdog, anything else boots normally."""
    build = SUPPORTED[cfg["os"]]
    return LOG_TOKENS[build] if cfg["log"] else OFF_TOKENS[build]
# Metal bundles to install and trust, first match wins: the current build (CPU back end and Mali-G52 path,
# `python3 scripts/build-rock3a-metal-bundle.py --out build/rock3a-metal/MalumRock3aMetal.bundle`), then
# earlier ones.
# prebuilt/ is the committed build of the state that runs on the board (see prebuilt/README.md), so a
# fresh clone needs no Darwin LLVM/Mesa build.
BUNDLES = ("build/rock3a-metal/MalumRock3aMetal.bundle",
           "build/rock3a-metal-mfcpu/MalumRock3aMetal.bundle",
           "build/rock3a-metal-bundle/MalumRock3aMetal.bundle",
           "prebuilt/rock3a-metal/MalumRock3aMetal.bundle")

sys.path.insert(0, str(XLATE))
import extract_ipsw  # noqa: E402
import kernel_builds as kb  # noqa: E402
import macos_account  # noqa: E402
sys.path.insert(0, str(ROOT / "scripts"))
import rock3a_config as profiles  # noqa: E402
from rock3a_config import CONFIG, ConfigError, SUPPORTED, defaults, load_config, path_of  # noqa: E402,F401


def boot_args(cfg: dict) -> str:
    """XNU arguments for this image. The RGB/cursor self-test stays off unless asked for."""
    args = ["malum_rock3a=1"]
    graphics = cfg["graphics"]
    if graphics["bootfb"]:
        args.append("rock3a_bootfb=1")
    if graphics["present"]:
        args.append("rock3a_present=1")
        if graphics["mfb"]:
            args.append("rock3a_mfb=1")
    if graphics["metal"]:
        args.append("rock3a_metal=1")
    if graphics["mali"]:
        args.append("rock3a_mali=1")
    if graphics["hdmi_hz"] == 50:
        args.append("rock3a_hdmi_hz=50")
    if graphics["present_test"]:
        args.append("rock3a_present_test=1")
    if cfg["usb"]["otg_host"]:
        args.append("rock3a_usb_otg=1")
    return " ".join(args)


def metal_bundle() -> Path | None:
    for value in BUNDLES:
        bundle = ROOT / value
        if (bundle / "Contents/MacOS/MalumRock3aMetal").is_file():
            return bundle
    return None


KERNEL = "rock-boot.img"  # one name for both profiles; a 32-byte R3ID.TXT on BOOT turns the RAM log on


def kernel_name(cfg: dict) -> str:
    return KERNEL


def run(cmd: list, env: dict | None = None, sudo: bool = False) -> None:
    line = " ".join(str(c) for c in cmd)
    print(f"+ {line}", flush=True)
    sp.run([*(["sudo"] if sudo else []), *(str(c) for c in cmd)], env=env, check=True)


def toolchain_env() -> dict:
    spec = importlib.util.spec_from_file_location("rock3a_toolchain", ROOT / "scripts/rock3a-toolchain.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return {**os.environ, **module.prepare()}


def extraction_is_current(work: Path, downloads: Path, rootfs: Path, build: str, trustcaches: list[str]) -> bool:
    """Whether the IPSW data extracted earlier belongs to `build`: the kernelcache in the work directory is
    that build's (kernel_builds.detect; 26C62 and 26C91 differ only in their LC_UUID), the DeviceTree is
    there and so is every TrustCache the IPSW names. A work directory left by another release is not
    reused: its kernel and TrustCaches under a newer system left that system's binaries untrusted
    (`not in trust cache` for the dyld shared cache on the board, 2026-12-22)."""
    raw = work / "vma2_raw.img"
    if not raw.is_file() or not (downloads / "DeviceTree.vma2macosap.bin").is_file():
        return False
    try:
        found = kb.detect(raw.read_bytes()).build
    except ValueError:
        return False
    return found == build and bool(trustcaches) and all((rootfs / name).is_file() for name in trustcaches)


def build_boot(cfg: dict) -> None:
    BOOT.mkdir(parents=True, exist_ok=True)
    work = WORK / "work"
    work.mkdir(parents=True, exist_ok=True)
    ROOTFS.mkdir(parents=True, exist_ok=True)
    env = toolchain_env()
    env.update(MALUM_WORK_DIR=str(work), MALUM_DOWNLOADS_DIR=str(WORK / "downloads"),
               MALUM_ROOTFS_DIR=str(ROOTFS), MALUM_IPSW=str(path_of(cfg["ipsw"])),
               MALUM_BUILD=SUPPORTED[cfg["os"]])
    ipsw = path_of(cfg["ipsw"])
    build = SUPPORTED[cfg["os"]]
    names = extract_ipsw.trustcache_names(ipsw)
    if extraction_is_current(work, WORK / "downloads", ROOTFS, build, names):
        print(f"reusing the extracted IPSW data of {build} in {work} and {WORK / 'downloads'}", flush=True)
    else:
        run([sys.executable, XLATE / "extract_ipsw.py", ipsw], env)
        if not extraction_is_current(work, WORK / "downloads", ROOTFS, build, names):
            raise SystemExit(f"{ipsw.name}: the extracted kernelcache or TrustCaches are not those of {build}")
    run([sys.executable, "-I", XLATE / "malum_xlate.py"], env)
    run([sys.executable, "-I", XLATE / "inject_el1_shim.py", "--board", "rock3a", "--work-dir", work], env)
    run([sys.executable, KEXT / "build_malum_kext.py", "--board", "rock3a",
         "--kc-ref", work / "vma2_arm64.img", "--kc-in", work / "vma2_arm64_e.img",
         "--kc-out", work / "vma2_arm64_e.img", "--build-dir", work / "kext", "--ipsw", ipsw], env)
    # only this IPSW's: the directory may hold the TrustCaches of other releases built here
    trustcaches = ",".join(str(ROOTFS / name) for name in names)
    kernel = BOOT / kernel_name(cfg)
    pack = [sys.executable, XLATE / "malum_pack.py", "--board", "rock3a", "--trustcaches", trustcaches,
            "--out", kernel, "--extra-args", boot_args(cfg)]
    bundle = metal_bundle()
    shown = (bundle.relative_to(ROOT) if bundle.is_relative_to(ROOT) else bundle) if bundle else "none (no Metal)"
    print(f"Metal bundle: {shown}", flush=True)
    if bundle:
        pack += ["--extra-bins", bundle / "Contents/MacOS/MalumRock3aMetal"]  # WindowServer needs a trusted CDHash
    if cfg["verbose"]:
        pack.append("--rock3a-verbose")
    for key, value in cfg["hardware"].items():
        if value:
            pack += [f"--{key.replace('_', '-')}", value]
    run(pack, env)
    (BOOT / "R3ID.TXT").write_bytes(boot_token(cfg))
    # One script for both profiles (config/rock3a-boot.cmd), with the board DTB next to the kernel.
    run([sys.executable, XLATE / "rock3a_boot_files.py", "--kc", work / "vma2_arm64_e.img",
         "--kernel", kernel, "--dtb", path_of(cfg["dtb"]), "--out", BOOT], env)
    (BOOT / "INFO.TXT").write_text(
        f"Project Malum, Radxa ROCK 3A (RK3568), macOS {cfg['os']} ({SUPPORTED[cfg['os']]})\n"
        f"boot-args: {boot_args(cfg)}{' -v' if cfg['verbose'] else ''}\n"
        f"logging: {'RAM log with watchdog, token in R3ID.TXT' if cfg['log'] else 'off'}\n")
    sums = []
    for name in sorted(p.name for p in BOOT.iterdir() if p.is_file() and p.name != "SHA256SUMS"):
        sums.append(f"{hashlib.sha256((BOOT / name).read_bytes()).hexdigest()}  {name}\n")
    (BOOT / "SHA256SUMS").write_text("".join(sums))
    print(f"BOOT files in {BOOT}: " + ", ".join(sorted(p.name for p in BOOT.iterdir())))


def account_record(cfg: dict, work: Path) -> tuple[Path, Path | None]:
    """Write the uid-501 account record (0600) and, for auto_login, /etc/kcpassword."""
    secret = os.environ.get("MALUM_PASSWORD") or cfg["account"]["password"]
    if not secret:
        secret = getpass.getpass(f"password for {cfg['account']['name']}: ")
        if secret != getpass.getpass("repeat: "):
            raise SystemExit("the passwords differ")
    rec = macos_account.record(cfg["account"]["name"], secret, realname=cfg["account"]["full_name"])
    path = work / "account.plist"
    if path.exists():
        path.unlink()
    path.parent.mkdir(parents=True, exist_ok=True)
    macos_account.write_private(path, plistlib.dumps(rec, fmt=plistlib.FMT_BINARY))
    kc = None
    if cfg["account"]["auto_login"]:
        kc = work / "kcpassword"
        kc.write_bytes(macos_account.kcpassword(secret))
        kc.chmod(0o600)
    return path, kc


def build_image(cfg: dict) -> None:
    if sys.platform != "darwin":
        raise SystemExit("the APFS image needs macOS with /usr/bin/aea; build boot files here, "
                         "then run `image` on the Mac (or write BOOT another way)")
    ipsw = path_of(cfg["ipsw"])
    run([sys.executable, XLATE / "extract_os_images.py", "--ipsw", ipsw, "--out", ROOTFS])
    out = path_of(cfg["out"])
    out.parent.mkdir(parents=True, exist_ok=True)
    cmd = [sys.executable, XLATE / "build_nvme_image.py", "--board", "rock3a", "--rootfs-dir", ROOTFS,
           "--boot-dir", BOOT, "--out", out, "--size", cfg["size"],
           "--build", SUPPORTED[cfg["os"]]]
    # Only the existing --account path creates a user and marks Setup Assistant complete.
    if cfg["skip_setup"]:
        record, kcpassword = account_record(cfg, WORK / "image")
        # the login wallpaper as a ready PNG: decoding the HEIC on the board comes too late (docs/ROCK3A.md)
        cmd += ["--account", record, "--login-wallpaper"]
        if kcpassword:
            cmd += ["--kcpassword", kcpassword]
    if cfg["hostname"]:
        cmd += ["--hostname", cfg["hostname"]]
    if cfg["timezone"]:
        cmd += ["--timezone", cfg["timezone"]]
    if cfg["language"]:
        cmd += ["--language", cfg["language"]]
    if not cfg["power"]["sleep"]:
        cmd.append("--no-sleep")
    if not cfg["power"]["screensaver"]:
        cmd.append("--no-screensaver")
    if cfg["services"]["disabled"]:
        cmd += ["--disable-services", ",".join(cfg["services"]["disabled"])]
    if cfg["services"]["feature_flags_off"]:
        cmd += ["--feature-flags-off", ",".join(cfg["services"]["feature_flags_off"])]
    if cfg["ssh"]["enabled"]:
        key = path_of(cfg["ssh"]["authorized_keys"])
        cmd += ["--root-ssh-key" if cfg["ssh"]["root"] else "--user-ssh-key", key]
    if (bundle := metal_bundle()):
        cmd += ["--metal-bundle", bundle]
        if cfg["graphics"]["autostart"]:
            cmd.append("--mali-autostart")
    run(cmd, sudo=True)
    print(f"\nImage: {out}\nWrite it: sudo dd if={out} of=/dev/rdiskN bs=4m  "
          "(pick N with `diskutil list external physical`, then `diskutil unmountDisk /dev/diskN`)")


def main() -> int:
    ap = argparse.ArgumentParser(prog="rock3a-image", description="ROCK 3A · Profil, Vorprüfung und Logs")
    ap.add_argument("--config", type=Path, default=CONFIG, help="lokales JSON-Profil")
    commands = ap.add_subparsers(dest="command", required=True)
    commands.add_parser("configure", help="Profil im Terminal bearbeiten")
    commands.add_parser("check", help="Profil, Werkzeuge und Platz prüfen (kein Build)")
    logs = commands.add_parser("logs", help="Vorhandene Logs lokal sichern")
    source = logs.add_mutually_exclusive_group(required=True)
    source.add_argument("--boot", type=Path, help="eingehängtes BOOT oder vorhandener Dump-Ordner")
    source.add_argument("--ssh", metavar="IP", help="private IPv4-Adresse eines erreichbaren ROCK")
    logs.add_argument("--user", help="SSH-Benutzer (bei macOS-Ersteinrichtung erforderlich)")
    logs.add_argument("--identity", type=Path, help="lokale SSH-Identität")
    logs.add_argument("--known-hosts", type=Path, help="vorhandene lokale Hostschlüsseldatei")
    logs.add_argument("--host-alias", help="bereits hinterlegter Hostname für die Hostschlüsselprüfung")
    commands.add_parser("boot", help="bestehender BOOT-Build")
    commands.add_parser("image", help="bestehender Mac-Image-Schritt (siehe bekannte Einschränkungen)")
    commands.add_parser("all", help="bestehender BOOT- und Image-Ablauf")
    args = ap.parse_args()
    try:
        if args.command == "configure":
            profiles.configure(args.config)
            return 0
        if args.command == "logs":
            import rock3a_logs
            return rock3a_logs.collect(args, ROOT / "logs")
        cfg = load_config(args.config)
        if args.command == "check":
            return profiles.check(cfg, metal_bundle(), BOOT)
    except (ValueError, OSError, sp.SubprocessError) as error:
        print(f"rock3a-image: {error}", file=sys.stderr)
        return 2
    except (EOFError, KeyboardInterrupt):
        print("Abgebrochen.", file=sys.stderr)
        return 130
    if args.command == "boot":
        build_boot(cfg)
    elif args.command == "image":
        build_image(cfg)
    else:
        build_boot(cfg)
        build_image(cfg)
    return 0


if __name__ == "__main__":
    sys.exit(main())
