#!/usr/bin/env python3
"""Build Malum for the Radxa ROCK 3A (RK3568) from one JSON config.

  check   validate config, IPSW, toolchain, disk space; print the plan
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
import json
import os
import plistlib
import re
import subprocess as sp
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
XLATE = ROOT / "malum-xlate"
KEXT = ROOT / "malum-kext"
CONFIG = ROOT / "config/rock3a-image.json"
EXAMPLE = ROOT / "config/rock3a-image.example.json"
BOOT = ROOT / "images/boot"
WORK = ROOT / "build/rock3a-image"
ROOTFS = ROOT / "build/macos27-rootfs"
# Ported OS builds. A new IPSW needs its pinned offsets, patches and shim hook sites re-derived
# (malum-xlate/README.md); until then the build refuses it instead of producing a broken image.
SUPPORTED = {"27.2.1": "26B131"}
LOG_TOKEN = b"ROCK3A-MALUM-26B131-BOOT-V2-LOG\n"  # 32 bytes, config/rock3a-malum.cmd checks the size
BOOT_FILES = ("malum_rock3a.img", "boot.scr")
# Metal bundles to install and trust: the mfcpu build first, then the earlier CPU compositor one.
BUNDLES = ("build/rock3a-metal-mfcpu/MalumRock3aMetal.bundle",
           "build/rock3a-metal-bundle/MalumRock3aMetal.bundle")

sys.path.insert(0, str(XLATE))
import macos_account  # noqa: E402
import build_nvme_image  # noqa: E402


class ConfigError(Exception):
    pass


def defaults() -> dict:
    return json.loads(EXAMPLE.read_text())


def merge(base: dict, override: dict, path: str = "") -> dict:
    """Overlay override on base, rejecting unknown keys so a typo can't silently do nothing."""
    for key, value in override.items():
        if key not in base:
            raise ConfigError(f"unknown config key {path}{key}")
        if isinstance(base[key], dict):
            if not isinstance(value, dict):
                raise ConfigError(f"{path}{key} must be an object")
            merge(base[key], value, f"{path}{key}.")
        else:
            base[key] = value
    return base


def load_config(path: Path) -> dict:
    if not path.is_file():
        raise ConfigError(f"{path} is missing; copy {EXAMPLE.relative_to(ROOT)} to {path.relative_to(ROOT)}")
    try:
        cfg = merge(defaults(), json.loads(path.read_text()))
    except json.JSONDecodeError as error:
        raise ConfigError(f"{path}: {error}") from None
    cfg["_path"] = path
    validate(cfg)
    return cfg


def path_of(value: str) -> Path:
    path = Path(value)
    return path if path.is_absolute() else ROOT / path


def validate(cfg: dict) -> None:
    if cfg["os"] not in SUPPORTED:
        raise ConfigError(f"macOS {cfg['os']} is not ported; supported: {', '.join(SUPPORTED)}. "
                          "A new build needs its kernel offsets and patch sites re-derived (docs/ROCK3A.md)")
    ipsw = path_of(cfg["ipsw"])
    if not ipsw.is_file():
        raise ConfigError(f"IPSW missing: {ipsw} (put it into downloads/)")
    version, build = ipsw_identity(ipsw)
    if (version, build) != (cfg["os"], SUPPORTED[cfg["os"]]):
        raise ConfigError(f"{ipsw.name} is macOS {version} ({build}), the config says {cfg['os']}")
    if cfg["log"] and not path_of(cfg["dtb"]).is_file():
        raise ConfigError(f"logging needs the board DTB: {path_of(cfg['dtb'])} (put it into downloads/)")
    if not re.fullmatch(r"[0-9]+[gm]", str(cfg["size"])):
        raise ConfigError("size must look like 48g")
    if cfg["hostname"] and not re.fullmatch(r"[A-Za-z0-9-]{1,63}", cfg["hostname"]):
        raise ConfigError("hostname must be letters, digits and hyphens")
    account = cfg["account"]
    if account["password"] and cfg["_path"].stat().st_mode & 0o077:
        raise ConfigError(f"{cfg['_path']} holds a password; chmod 600 it or leave the password empty "
                           "(MALUM_PASSWORD or the prompt is used instead)")
    try:
        if account["password"] or os.environ.get("MALUM_PASSWORD"):
            macos_account.check_password(account["password"] or os.environ["MALUM_PASSWORD"])
        macos_account.check_name(account["name"])
    except ValueError as error:
        raise ConfigError(str(error)) from None
    if cfg["ssh"]["enabled"]:
        key = path_of(cfg["ssh"]["authorized_keys"])
        if not key.is_file():
            raise ConfigError(f"ssh is on but {key} is missing; drop the public key there or set ssh.enabled to false")
        first = key.read_text().strip().splitlines()[0] if key.read_text().strip() else ""
        if not first.startswith(("ssh-", "ecdsa-", "sk-")):
            raise ConfigError(f"{key} does not start with an OpenSSH public key")
    graphics = cfg["graphics"]
    if graphics["present_test"] and not graphics["present"]:
        raise ConfigError("graphics.present_test needs graphics.present")
    if graphics["mfb"] and not graphics["present"]:
        raise ConfigError("graphics.mfb needs graphics.present")


def ipsw_identity(path: Path) -> tuple[str, str]:
    with zipfile.ZipFile(path) as archive:
        manifest = plistlib.loads(archive.read("BuildManifest.plist"))
    return str(manifest.get("ProductVersion", "?")), str(manifest.get("ProductBuildVersion", "?"))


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
    if graphics["present_test"]:
        args.append("rock3a_present_test=1")
    return " ".join(args)


def metal_bundle() -> Path | None:
    for value in BUNDLES:
        bundle = ROOT / value
        if (bundle / "Contents/MacOS/MalumRock3aMetal").is_file():
            return bundle
    return None


def kernel_name(cfg: dict) -> str:
    return "malum_mlog.img" if cfg["log"] else "malum_rock3a.img"


def run(cmd: list, env: dict | None = None, sudo: bool = False) -> None:
    line = " ".join(str(c) for c in cmd)
    print(f"+ {line}", flush=True)
    sp.run([*("sudo" if sudo else []), *(str(c) for c in cmd)], env=env, check=True)


def toolchain_env() -> dict:
    spec = importlib.util.spec_from_file_location("rock3a_toolchain", ROOT / "scripts/rock3a-toolchain.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return {**os.environ, **module.prepare()}


def build_boot(cfg: dict) -> None:
    BOOT.mkdir(parents=True, exist_ok=True)
    work = WORK / "work"
    work.mkdir(parents=True, exist_ok=True)
    ROOTFS.mkdir(parents=True, exist_ok=True)
    env = toolchain_env()
    env.update(MALUM_WORK_DIR=str(work), MALUM_DOWNLOADS_DIR=str(WORK / "downloads"),
               MALUM_ROOTFS_DIR=str(ROOTFS), MALUM_IPSW=str(path_of(cfg["ipsw"])))
    ipsw = path_of(cfg["ipsw"])
    extract = WORK / "downloads/DeviceTree.vma2macosap.bin"
    if (work / "vma2_raw.img").is_file() and extract.is_file() and list(ROOTFS.glob("*.trustcache")):
        print(f"reusing the extracted IPSW data in {work} and {extract.parent}", flush=True)
    else:
        run([sys.executable, XLATE / "extract_ipsw.py", ipsw], env)
    run([sys.executable, "-I", XLATE / "malum_xlate.py"], env)
    run([sys.executable, "-I", XLATE / "inject_el1_shim.py", "--board", "rock3a", "--work-dir", work], env)
    run([sys.executable, KEXT / "build_malum_kext.py", "--board", "rock3a",
         "--kc-ref", work / "vma2_arm64.img", "--kc-in", work / "vma2_arm64_e.img",
         "--kc-out", work / "vma2_arm64_e.img", "--build-dir", work / "kext", "--ipsw", ipsw], env)
    trustcaches = ",".join(str(p) for p in sorted(ROOTFS.glob("*.trustcache")))
    if not trustcaches:
        raise SystemExit(f"no TrustCache in {ROOTFS}; extract_ipsw.py did not finish")
    kernel = BOOT / kernel_name(cfg)
    pack = [sys.executable, XLATE / "malum_pack.py", "--board", "rock3a", "--trustcaches", trustcaches,
            "--out", kernel, "--extra-args", boot_args(cfg)]
    bundle = metal_bundle()
    if bundle:
        pack += ["--extra-bins", bundle / "Contents/MacOS/MalumRock3aMetal"]  # WindowServer needs a trusted CDHash
    if cfg["verbose"]:
        pack.append("--rock3a-verbose")
    run(pack, env)
    if cfg["log"]:
        (BOOT / "R3ID.TXT").write_bytes(LOG_TOKEN)
        run([sys.executable, XLATE / "rock3a_boot_files.py", "--kc", work / "vma2_arm64_e.img",
             "--kernel", kernel, "--dtb", path_of(cfg["dtb"]), "--out", BOOT], env)
    else:
        run([sys.executable, XLATE / "boot_scr.py", ROOT / "config/rock3a-boot.cmd", BOOT / "boot.scr"], env)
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
    rec = macos_account.record(cfg["account"]["name"], secret)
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
    work = WORK / "image"
    work.mkdir(parents=True, exist_ok=True)
    record, kcpassword = account_record(cfg, work)
    out = path_of(cfg["out"])
    out.parent.mkdir(parents=True, exist_ok=True)
    cmd = [sys.executable, XLATE / "build_nvme_image.py", "--board", "rock3a", "--rootfs-dir", ROOTFS,
           "--boot-dir", BOOT, "--out", out, "--size", cfg["size"], "--account", record]
    if cfg["hostname"]:
        cmd += ["--hostname", cfg["hostname"]]
    if cfg["timezone"]:
        cmd += ["--timezone", cfg["timezone"]]
    if kcpassword:
        cmd += ["--kcpassword", kcpassword]
    if cfg["ssh"]["enabled"]:
        key = path_of(cfg["ssh"]["authorized_keys"])
        cmd += ["--root-ssh-key" if cfg["ssh"]["root"] else "--user-ssh-key", key]
    if (bundle := metal_bundle()):
        cmd += ["--metal-bundle", bundle]
    run(cmd, sudo=True)
    print(f"\nImage: {out}\nWrite it: sudo dd if={out} of=/dev/rdiskN bs=4m  "
          "(pick N with `diskutil list external physical`, then `diskutil unmountDisk /dev/diskN`)")


def check(cfg: dict) -> None:
    print(f"OS        {cfg['os']} ({SUPPORTED[cfg['os']]})")
    print(f"IPSW      {path_of(cfg['ipsw'])}")
    print(f"boot args {boot_args(cfg)}{' -v' if cfg['verbose'] else ''}")
    print(f"logging   {'on (RAM log, watchdog, token)' if cfg['log'] else 'off'}")
    print(f"account   {cfg['account']['name']} (uid 501, setup assistant skipped)"
          f"{', auto login' if cfg['account']['auto_login'] else ''}")
    print(f"ssh       {'on, keys from ' + cfg['ssh']['authorized_keys'] if cfg['ssh']['enabled'] else 'off'}")
    print(f"graphics  present_test={'on' if cfg['graphics']['present_test'] else 'off'}")
    print(f"output    {path_of(cfg['out'])}")
    env = toolchain_env()
    print(f"toolchain {env['MALUM_CROSS_TOOLCHAIN']}")
    if sys.platform == "darwin":
        print(f"aea       {Path('/usr/bin/aea').exists()}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--config", type=Path, default=CONFIG)
    ap.add_argument("command", choices=("check", "boot", "image", "all"))
    args = ap.parse_args()
    try:
        cfg = load_config(args.config)
    except ConfigError as error:
        print(f"rock3a-image: {error}", file=sys.stderr)
        return 2
    if args.command == "check":
        check(cfg)
    elif args.command == "boot":
        build_boot(cfg)
    elif args.command == "image":
        build_image(cfg)
    else:
        build_boot(cfg)
        build_image(cfg)
    return 0


if __name__ == "__main__":
    sys.exit(main())
