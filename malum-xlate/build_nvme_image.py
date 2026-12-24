#!/usr/bin/env python3
"""Build a raw macOS 27 disk image for the Pi 5's NVMe SSD (run on a Mac, with sudo).

Layout (GPT): EFI; an APFS container holding the stock System volume copied block-for-block from the
decrypted OS image plus Data (volume-grouped with System), Preboot and VM volumes; and a 2 GiB iSC
container (iSCPreboot, xART, Hardware). On rock3a the iSC partition goes in front of APFS instead (gpt.insert_before,
APFS_GROW), so APFS is the last partition and grows to the whole drive after the first boot. Data is seeded from the System volume's Data template and set
up for headless use; the SystemOS and AppOS cryptexes are copied into Preboot/Cryptexes/{OS,App}.
The xART volume's role is written into the detached image (apfs_xart.py), so the Pi needs no
single-user pass. With --boot-dir the EFI partition becomes BOOT with a cmdline.txt naming the
APFS partition (root=PARTUUID=), and the image boots directly. malum_install.py drives this script.
"""
from __future__ import annotations

import argparse
import hashlib
import ipaddress
import json
import os
import plistlib
import re
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path
from xml.parsers.expat import ExpatError

import apfs_xart
import gpt
import macos_account
import ssh_keys

ROOTFS = Path(os.environ.get("MALUM_ROOTFS_DIR", "build/macos27-rootfs"))
OS_DMG, SYSTEMOS_DMG, APPOS_DMG = "141-12228-174.dmg", "141-12293-176.dmg", "141-12233-179.dmg"
# Decrypted image names per vma2 release (extract_os_images.py writes these).
RELEASE_IMAGES = {
    "26B131": (OS_DMG, SYSTEMOS_DMG, APPOS_DMG),
    "26C62": ("141-78788-086.dmg", "141-78703-088.dmg", "141-78526-089.dmg"),
    "26C91": ("141-78788-090.dmg", "141-78703-092.dmg", "141-78526-093.dmg"),
}
APFS_GROW_SRC = Path(__file__).with_name("apfs_grow.c")
ISC_TYPE = "69646961-6700-11AA-AA11-00306543ECAC"
ISC_BYTES = 2 << 30
ISC_VOLUMES = (("iSCPreboot", "b"), ("xART", None), ("Hardware", "h"))  # xART's role: apfs_xart.assign_xart
XART_ENTITLEMENT = "com.apple.private.apfs.xart"
XART_ROLE = 256
APFS_TYPE = "7C3457EF-0000-11AA-AA11-00306543ECAC"
EFI_TYPE = "C12A7328-F81F-11D2-BA4B-00A0C93EC93B"
CMDLINE_TEMPLATE = Path(__file__).resolve().parents[1] / "config/cmdline.txt"
RECEIPT_NAME = "malum-install.json"
DISABLED_SERVICES = {"com.apple.WindowServer": True, "com.apple.DumpPanic": True}  # crash-loop without the GPU bundle
# Background daemons that keep the Pi's load average high and starve malum_gpud; coreduetd and dasd also
# flood the serial console with AppleVPKeyStore failures (no device keybag). mobileactivationd can never work
# here: with no SEP there is no OS identity certificate, so it aborts on every XPC request that launches it
# (a crash report each time, 20+ per boot). Disabled, its clients get an immediate error instead.
IDLE_DAEMONS = ("com.apple.rapportd", "com.apple.icloud.searchpartyd", "com.apple.backupd", "com.apple.coreduetd",
                "com.apple.dasd", "com.apple.mobileactivationd")
# The same for per-user agents, disabled for the first account (uid 501) before it's created.
# intelligenceplatformd runs into its own per-process memory limit during first-boot indexing and gets
# jetsammed.
#
# com.apple.wallpaper.agent was here until 2026-12-23: its extensions time out without a user keybag, so the
# agent only ever showed the fallback still. That was on 26B131 with no SEP; on 26C91 the agent starts, reads
# the bundles under /System/Library/Desktop Pictures and caches their thumbnails. With the label disabled the
# service is not in the gui domain at all, and System Settings' Wallpaper pane then shows nothing ("Extension
# process ... exited", com.apple.extensionKit.errorDomain 15): the pane asks WallpaperAgent for its picture
# list. Enable it for an existing image with `malum-quiet.sh --enable com.apple.wallpaper.agent --uid <uid>`.
IDLE_AGENTS = ("com.apple.rapportd", "com.apple.duetexpertd", "com.apple.parsecd",
               "com.apple.accessibility.axassetsd", "com.apple.intelligenceflowd",
               "com.apple.intelligenceplatformd", "com.apple.imagent",
               "com.apple.ap.promotedcontentd", "com.apple.ap.adprivacyd")


def run(*cmd: str) -> str:
    print("+", " ".join(cmd), flush=True)
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        sys.exit(f"{cmd[0]} failed ({r.returncode}):\n{r.stdout}{r.stderr}")
    return r.stdout


def plist(*cmd: str) -> dict:
    return plistlib.loads(subprocess.run(cmd, check=True, capture_output=True).stdout)


def attach(path: Path, *opts: str) -> list[dict]:
    return plist("hdiutil", "attach", "-plist", "-nobrowse", *opts, str(path))["system-entities"]


APFS_CONTAINER_HINT = "EF57347C-0000-11AA-AA11-00306543ECAC"  # synthesized container disks


def whole_disk(entities: list[dict]) -> str:
    """The attached image's own disk, not a partition or the APFS container macOS synthesizes."""
    disks = [e["dev-entry"] for e in entities if e.get("content-hint") != APFS_CONTAINER_HINT]
    return min(disks, key=len)


def apfs_partition(disk: str) -> str:
    info = plist("diskutil", "list", "-plist", disk)["AllDisksAndPartitions"][0]
    if not info.get("Partitions"):
        container_for_store(disk)  # whole-disk APFS physical store, no partition map
        return disk
    parts = ["/dev/" + p["DeviceIdentifier"] for p in info.get("Partitions", []) if p.get("Content") == "Apple_APFS"]
    if len(parts) != 1:
        raise SystemExit(f"expected one Apple_APFS partition on {disk}, got {parts}")
    return parts[0]


def raw(dev: str) -> str:
    return dev.replace("/dev/disk", "/dev/rdisk")


def container_for_store(store: str) -> dict:
    for c in plist("diskutil", "apfs", "list", "-plist")["Containers"]:
        if any("/dev/" + s["DeviceIdentifier"] == store for s in c["PhysicalStores"]):
            return c
    raise SystemExit(f"no APFS container on {store}")


def volume_with_role(container: dict, role: str) -> str | None:
    for v in container["Volumes"]:
        if role in v.get("Roles", []):
            return v["DeviceIdentifier"]
    return None


def mount(dev: str) -> Path:
    run("diskutil", "mount", dev)
    run("diskutil", "enableOwnership", dev)
    return Path(plist("diskutil", "info", "-plist", dev)["MountPoint"])


def tool_paths(out: Path, tools_dir: Path | None) -> tuple[Path, Path, Path]:
    """Absolute helper paths. With a bare --out name the parent is "." and an unresolved
    subprocess call would search PATH instead of the current directory (ENOENT)."""
    tools = (tools_dir or out.parent).resolve()
    return tools, tools / "apfs_grow", tools / "apfs_grow_xart"


def build_apfs_grow(out: Path, xart_out: Path) -> None:
    """Ad-hoc signed, so malum_pack.py --extra-bins can put the CDHash in the TrustCache. The second
    copy also claims the xART entitlement, honored because the TrustCache makes it a platform binary."""
    run("clang", "-arch", "arm64", "-O2", "-o", str(out), str(APFS_GROW_SRC))
    run("codesign", "-s", "-", "-f", str(out))
    ents = out.with_suffix(".entitlements")
    ents.write_text('<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" '
                    '"http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
                    f'<plist version="1.0"><dict><key>{XART_ENTITLEMENT}</key><true/></dict></plist>\n')
    run("cp", str(out), str(xart_out))
    run("codesign", "-s", "-", "-f", "--entitlements", str(ents), str(xart_out))


def isc_partition(disk: str) -> str:
    parts = plist("diskutil", "list", "-plist", disk)["AllDisksAndPartitions"][0]["Partitions"]
    isc = ["/dev/" + p["DeviceIdentifier"] for p in parts if p.get("Content") in ("Apple_APFS_ISC", ISC_TYPE)]
    if len(isc) != 1:
        sys.exit(f"expected one iSC partition on {disk}, got {isc}")
    return isc[0]


def make_isc(disk: str) -> uuid.UUID:
    """Create iSCPreboot, xART and Hardware; returns the xART volume's UUID."""
    isc = isc_partition(disk)
    (name, role), *rest = ISC_VOLUMES
    run("newfs_apfs", "-v", name, "-R", role, isc)  # first volume formats the container
    container = "/dev/" + container_for_store(isc)["ContainerReference"]
    for name, role in rest:
        run("newfs_apfs", "-A", "-v", name, *(("-R", role) if role else ()), container)
    xart = [v for v in container_for_store(isc)["Volumes"] if v["Name"] == "xART" and not v.get("Roles")]
    if len(xart) != 1:
        sys.exit(f"expected one role-less xART volume on {isc}")
    return uuid.UUID(xart[0]["APFSVolumeUUID"])


def check_isc_roles(disk: str, xart_set: bool) -> str:
    """Require exactly iSCPreboot, xART and Hardware with their roles; returns the container."""
    c = container_for_store(isc_partition(disk))
    roles = sorted((v["Name"], tuple(v.get("Roles", []))) for v in c["Volumes"])
    want = sorted([("iSCPreboot", ("Preboot",)), ("Hardware", ("Hardware",)),
                   ("xART", ("xART",) if xart_set else ())])
    if roles != want:
        sys.exit(f"unexpected iSC volumes {roles}, expected {want}")
    return c["ContainerReference"]


def boot_command(template: str, root: str) -> str:
    """Bind cmdline.txt to the APFS partition. From Pectin (093ac1c) by Cosmo; used with permission."""
    roots = [word for word in template.split() if word.startswith("root=")]
    if (len(template.splitlines()) != 1 or "\0" in template or
            roots != ["root=PARTUUID={root_uuid}"] or template.count("{root_uuid}") != 1):
        raise ValueError("expected one line with a single root=PARTUUID={root_uuid} in config/cmdline.txt")
    return template.strip().replace("{root_uuid}", str(uuid.UUID(root)).upper()) + "\n"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# Files the board's boot firmware needs on BOOT. The ROCK 3A's boot.scr reads the APFS
# partition's GUID itself (config/rock3a-boot.cmd); cmdline.txt is written for both boards.
BOOT_FILES = {"pi5": ("kernel_2712.img", "config.txt"),
              "rock3a": ("rock-boot.img", "boot.scr", "rk3568-rock-3a.dtb")}


def fill_boot(boot_dev: str, boot_dir: Path, root_guid: str, receipt: dict | None, board: str = "pi5") -> dict:
    """Format the EFI partition as FAT32 BOOT and copy the boot files; returns their SHA-256s."""
    names = sorted(p.name for p in boot_dir.iterdir())
    required = BOOT_FILES[board]
    if not set(required) <= set(names) or any(not (boot_dir / n).is_file() for n in names):
        sys.exit(f"{boot_dir} must hold regular files including {' and '.join(required)}")
    if "cmdline.txt" in names or RECEIPT_NAME in names:
        sys.exit(f"{boot_dir} must not contain cmdline.txt or {RECEIPT_NAME}; they are written here")
    run("newfs_msdos", "-F", "32", "-v", "BOOT", raw(boot_dev))
    mnt = Path(tempfile.mkdtemp(prefix="malum-boot."))
    try:
        # diskutil, not mount -t msdos: newer macOS ships FAT as an FSKit module and the old kext fails to load.
        run("diskutil", "mount", "-mountOptions", "nobrowse", "-mountPoint", str(mnt), boot_dev)
        try:
            for name in names:
                run("cp", "-X", str(boot_dir / name), str(mnt / name))
            (mnt / "cmdline.txt").write_text(boot_command(CMDLINE_TEMPLATE.read_text(), root_guid))
            if "R3ID.TXT" in names and (boot_dir / "R3ID.TXT").stat().st_size == 32:
                (mnt / "R3LOG").mkdir()  # the logged ROCK 3A boot writes its run files here; FAT cannot grow /
            files = {name: sha256(mnt / name) for name in names + ["cmdline.txt"]}
            if receipt is not None:
                receipt["boot_files"] = files
                (mnt / RECEIPT_NAME).write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n")
            for name in names:
                if files[name] != sha256(boot_dir / name):
                    sys.exit(f"BOOT/{name} differs from {boot_dir / name} after copying")
        finally:
            run("diskutil", "unmount", str(mnt))
    finally:
        mnt.rmdir()
    return files


# The ROCK 3A Metal plug-in returns no device inside WindowServer unless this file exists
# (malum-metal/rock3a/cpu/CpuDevice.m kRock3aWindowServerOptIn); without it WindowServer finds no Metal
# device, aborts after 30 s ("No suitable Metal devices") and the screen stays on the boot logo.
WS_METAL_OPT_IN = "private/var/db/malum-rock3a-ws-metal"


def install_bundle(bundle: Path, data: Path) -> None:
    dest = data / "Library/GPUBundles" / bundle.name
    if dest.exists():
        sys.exit(f"{dest} already exists")
    dest.parent.mkdir(parents=True, exist_ok=True)
    run("ditto", str(bundle), str(dest))
    run("chown", "-R", "0:0", str(dest))
    run("chmod", "-R", "u+rwX,go+rX,go-w", str(dest))
    if (bundle / "Contents/_CodeSignature/CodeResources").is_file():
        run("codesign", "--verify", "--strict", "--all-architectures", str(dest))
    else:
        # Built on Linux (scripts/build-rock3a-metal-bundle.py): ad-hoc CodeDirectory without sealed
        # resources, trusted through the CDHashes in the BOOT trust cache. codesign --strict rejects
        # unsealed bundles, so check that the copy is byte-identical instead.
        for src in (bundle / "Contents").rglob("*"):
            if src.is_file() and src.read_bytes() != (dest / src.relative_to(bundle)).read_bytes():
                sys.exit(f"{dest}: copy differs from {src}")
        print(f"[NVME-IMG] {dest.name}: unsealed (Linux-built) bundle copied byte-identically", flush=True)
    if bundle.name == "MalumRock3aMetal.bundle":
        root_file(data / WS_METAL_OPT_IN, b"")
        print(f"[NVME-IMG] /{WS_METAL_OPT_IN}: WindowServer uses the Metal plug-in", flush=True)


# The Metal plug-in renders on the Mali-G52 only if /private/tmp/malum_mali_on exists when a process first
# uses it (mfmali_dev.c open_device); /private/tmp is emptied at boot and /private/var/db/malum_mali_off
# still wins. This daemon creates the file at boot. If WindowServer already decided "off" (its line in
# the plug-in log), it is restarted once, but only at the login window, never over a logged-in session.
MALI_AUTOSTART = "local.rock3a.mali-autostart"
MALI_AUTOSTART_SCRIPT = (
    "touch /private/tmp/malum_mali_on; sleep 2; "
    "if grep -q 'Mali GPU path off' /private/tmp/malum-rock3a-cpu.log 2>/dev/null; then "
    "if [ \"$(stat -f %Su /dev/console)\" = root ]; then "
    "launchctl kickstart -k system/com.apple.WindowServer; "
    "else echo 'Mali autostart: a user is logged in, WindowServer stays on the CPU until the next boot'; fi; fi")


def install_mali_autostart(data: Path) -> None:
    daemon = {"Label": MALI_AUTOSTART, "RunAtLoad": True, "ProgramArguments": ["/bin/sh", "-c", MALI_AUTOSTART_SCRIPT],
              "StandardOutPath": "/private/tmp/rock3a-mali-autostart.log",
              "StandardErrorPath": "/private/tmp/rock3a-mali-autostart.log"}
    root_file(data / f"Library/LaunchDaemons/{MALI_AUTOSTART}.plist", plistlib.dumps(daemon))
    print(f"[NVME-IMG] {MALI_AUTOSTART}: WindowServer renders on the Mali-G52 from boot", flush=True)


# ROCK 3A: the image puts the iSC container in front of APFS (gpt.insert_before), so APFS is the last partition
# and can grow into the rest of a drive bigger than the image. This daemon does that once, after boot: only if the
# booted container's partition is the last one on its disk with at least 1 GiB behind it; then (and when there is
# nothing to grow) it leaves a marker and does not run again. MALUM_GROW_DRY=1 prints the decision only;
# MALUM_GROW_STORE=diskNsM checks that store instead of the startup volume's (tests on a disk image).
APFS_GROW = "local.rock3a.apfs-grow"
APFS_GROW_MARKER = "/private/var/db/malum-apfs-grown"
APFS_GROW_SCRIPT = r"""
m=/private/var/db/malum-apfs-grown; [ -e $m ] && exit 0
finish() { [ -n "$MALUM_GROW_DRY" ] || touch $m; exit 0; }
get() { diskutil info -plist "$1" | plutil -extract "$2" raw -o - - 2>/dev/null; }
s=${MALUM_GROW_STORE:-$(diskutil info -plist / | plutil -extract APFSPhysicalStores.0.APFSPhysicalStore raw -o - - 2>/dev/null)}
[ -n "$s" ] || exit 0
d=$(get "$s" ParentWholeDisk); off=$(get "$s" PartitionMapPartitionOffset); size=$(get "$s" TotalSize)
total=$(get "$d" TotalSize)
[ -n "$d" ] && [ -n "$off" ] && [ -n "$size" ] && [ -n "$total" ] || exit 0
n=$(diskutil list -plist "$d" | plutil -extract AllDisksAndPartitions.0.Partitions raw -o - -)
i=0; while [ "$i" -lt "${n:-0}" ]; do
  p=$(diskutil list -plist "$d" | plutil -extract AllDisksAndPartitions.0.Partitions.$i.DeviceIdentifier raw -o - -)
  o=$(get "$p" PartitionMapPartitionOffset)
  if [ -n "$o" ] && [ "$o" -gt "$off" ]; then echo "$s is not the last partition ($p follows): nothing to grow"; finish; fi
  i=$((i + 1))
done
free=$((total - off - size))
if [ "$free" -lt 1073741824 ]; then echo "$s: $free bytes behind it, nothing to grow"; finish; fi
echo "$s: growing into $free bytes"
[ -n "$MALUM_GROW_DRY" ] && exit 0
diskutil apfs resizeContainer "$s" 0 && touch $m
"""


def install_apfs_grow(data: Path) -> None:
    daemon = {"Label": APFS_GROW, "RunAtLoad": True, "ProgramArguments": ["/bin/sh", "-c", APFS_GROW_SCRIPT],
              "StandardOutPath": "/private/var/log/rock3a-apfs-grow.log",
              "StandardErrorPath": "/private/var/log/rock3a-apfs-grow.log"}
    root_file(data / f"Library/LaunchDaemons/{APFS_GROW}.plist", plistlib.dumps(daemon))
    print(f"[NVME-IMG] {APFS_GROW}: the APFS container grows to the drive once, after the first boot", flush=True)


PLUTIL = Path("/usr/bin/plutil")


def read_plist(path: Path) -> object:
    """Parse a plist; files Python's parser refuses are converted with macOS's plutil, which reads every
    format launchd does (26C91 ships a LaunchAgents plist whose XML declaration expat rejects)."""
    data = path.read_bytes()
    try:
        return plistlib.loads(data)
    except (plistlib.InvalidFileException, ValueError, ExpatError):
        if not PLUTIL.exists():
            raise
    result = subprocess.run([str(PLUTIL), "-convert", "xml1", "-o", "-", "--", str(path)],
                            capture_output=True, timeout=30)
    if result.returncode:
        raise ValueError(result.stderr.decode(errors="replace").strip() or "plutil failed")
    return plistlib.loads(result.stdout)


def launchd_labels(directory: Path) -> set[str]:
    """Labels of the launchd jobs in one LaunchAgents or LaunchDaemons directory. Unreadable files are
    reported: a service defined only there cannot be disabled and shows up as missing."""
    labels = set()
    for path in sorted(directory.glob("*.plist")):
        try:
            plist = read_plist(path)
        except (plistlib.InvalidFileException, ValueError, ExpatError, OSError, subprocess.TimeoutExpired) as exc:
            print(f"[NVME-IMG] skipping unreadable {path.name}: {exc}", flush=True)
            continue
        label = plist.get("Label") if isinstance(plist, dict) else None
        if isinstance(label, str):
            labels.add(label)
    return labels


def disable_services(data: Path, system: Path, labels: list[str]) -> list[str]:
    """Add the profile's services.disabled to launchd's override files: daemons in disabled.plist, per-user
    agents in disabled.501.plist (the first account). A label this release does not ship is skipped and
    returned; nothing on the System volume changes."""
    known = {"disabled.plist": launchd_labels(system / "System/Library/LaunchDaemons"),
             "disabled.501.plist": launchd_labels(system / "System/Library/LaunchAgents")}
    for name, shipped in known.items():
        path = data / "private/var/db/com.apple.xpc.launchd" / name
        disabled = plistlib.loads(path.read_bytes()) if path.exists() else {}
        disabled.update(dict.fromkeys((label for label in labels if label in shipped), True))
        root_file(path, plistlib.dumps(disabled))
    missing = [label for label in labels if not any(label in shipped for shipped in known.values())]
    count = len(labels) - len(missing)
    print(f"[NVME-IMG] {count} background services disabled" +
          (f"; not in this release: {', '.join(missing)}" if missing else ""), flush=True)
    return missing


def disable_feature_flags(data: Path, flags: list[str]) -> None:
    """Turn macOS feature flags off the way `ffctl` stores an override: `Flag: {Enabled: false}` in
    /Library/Preferences/FeatureFlags/Domain/<Domain>.plist. flags are "Domain/Flag".
    BluetoothFeatures/SmartRoutingMacOS: with it on, audiomxd at the login window asks audioaccessoryd, an
    agent of user sessions only, for the Bluetooth audio route about 70 times a second (audiomxd 70 % and
    configd 40 % of a core on the ROCK 3A); with it off audiomxd is not even started there."""
    domains: dict[str, list[str]] = {}
    for flag in flags:
        domain, _, name = flag.partition("/")
        if not re.fullmatch(r"[A-Za-z0-9_]+", domain) or not re.fullmatch(r"[A-Za-z0-9_]+", name):
            sys.exit(f"--feature-flags-off: {flag!r} is not Domain/Flag")
        domains.setdefault(domain, []).append(name)
    for domain, names in domains.items():
        path = data / "Library/Preferences/FeatureFlags/Domain" / f"{domain}.plist"
        overrides = plistlib.loads(path.read_bytes()) if path.exists() else {}
        for name in names:
            overrides[name] = {**overrides.get(name, {}), "Enabled": False}
        root_file(path, plistlib.dumps(overrides))
        for directory in (path.parent, path.parent.parent):
            os.chown(directory, 0, 0)
            directory.chmod(0o755)
    print(f"[NVME-IMG] feature flags off: {', '.join(flags)}", flush=True)


# What `pmset -a sleep 0 disksleep 0 powernap 0 displaysleep 0` writes (read back from a ROCK 3A on 27.3). The
# board has no suspend/resume path: with the default one-minute idle sleep it froze (picture standing, network
# and USB dead). Display sleep does not switch HDMI off here: the last frame stays on screen and looks frozen
# until a key press wakes WindowServer (that key is swallowed).
NO_SLEEP = {"System Sleep Timer": 0, "Disk Sleep Timer": 0, "DarkWakeBackgroundTasks": 0, "Display Sleep Timer": 0}


def disable_sleep(data: Path) -> None:
    path = data / "Library/Preferences/com.apple.PowerManagement.plist"
    prefs = plistlib.loads(path.read_bytes()) if path.exists() else {}
    prefs.setdefault("AC Power", {}).update(NO_SLEEP)
    root_file(path, plistlib.dumps(prefs, fmt=plistlib.FMT_BINARY))
    print("[NVME-IMG] idle system, disk and display sleep and Power Nap are off", flush=True)


def install_login_wallpaper(data: Path, system: Path, account: Path) -> None:
    """The login window's wallpaper for the account, as the PNG SecurityAgent looks for first:
    /var/db/Wallpapers/<GeneratedUID>/Wallpaper.png. Without it SecurityAgent decodes the 4K default HEIC in
    software, which finishes after CoreAnimation's only full-screen pass on the ROCK 3A: the picture then shows
    only where the login window redraws later (docs/ROCK3A.md, M10). Needs macOS's sips."""
    source = system / "System/Library/CoreServices/DefaultDesktop.heic"
    if source.is_symlink():  # an absolute link into the System volume
        target = os.readlink(source)
        source = system / target.lstrip("/") if target.startswith("/") else source.parent / target
    if not source.is_file():
        sys.exit(f"--login-wallpaper: no default wallpaper at {source}")
    guid = macos_account.load_record(account)["generateduid"][0]
    folder = data / "private/var/db/Wallpapers" / guid
    folder.mkdir(parents=True)
    for directory in (folder.parent, folder):
        os.chown(directory, 0, 0)
        directory.chmod(0o755)
    picture = folder / "Wallpaper.png"
    run("sips", "-s", "format", "png", str(source), "--out", str(picture))
    os.chown(picture, 0, 0)
    picture.chmod(0o644)
    print(f"[NVME-IMG] login wallpaper for {guid}: {picture.stat().st_size:,} bytes", flush=True)


def group_system_data(grow: Path, system: str) -> bool:
    """Volume-group System (index 0) and Data (index 1); False if macOS refuses."""
    roles = []
    for idx in ("0", "1"):
        out = subprocess.run([str(grow), "getrole", system, idx], capture_output=True, text=True).stdout
        roles.append(int(m.group(1)) if (m := re.search(r"old_role=(\d+)", out)) else None)
    if roles != [1, 64]:
        print(f"[NVME-IMG] volume roles {roles}, expected [1, 64] (System, Data): not grouping", flush=True)
        return False
    r = subprocess.run([str(grow), "vgadd", system, "0", "1"], capture_output=True, text=True)
    print(r.stdout, end="", flush=True)
    return r.returncode == 0


def root_file(path: Path, content: bytes, mode: int = 0o644) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    os.chown(path, 0, 0)
    path.chmod(mode)


DEFAULT_NTP_SERVER = "time.apple.com"


def validate_ntp_server(server: str) -> bool:
    if not server or len(server) > 253:
        return False
    if server.startswith(("-", ".")) or server.endswith(("-", ".")) or ".." in server:
        return False
    return bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]*", server))


def provision_data(data: Path, ssh_key: str | None, ip: ipaddress.IPv4Interface | None,
                   hostname: str | None = None, timezone: str | None = None,
                   ntp_server: str | None = None, enable_sshd: bool = False, graphics: bool = False) -> None:
    """graphics: a Metal bundle is installed, so WindowServer and DumpPanic stay enabled.
    enable_sshd: turn on sshd without a root key (the account's own key is installed elsewhere)."""
    launchd_db = data / "private/var/db/com.apple.xpc.launchd"
    disabled_path = launchd_db / "disabled.plist"
    disabled = plistlib.loads(disabled_path.read_bytes()) if disabled_path.exists() else {}
    if not graphics:
        disabled.update(DISABLED_SERVICES)
    disabled.update(dict.fromkeys(IDLE_DAEMONS, True))
    if ntp_server:
        disabled["com.apple.timed"] = False
    user_path = launchd_db / "disabled.501.plist"
    user_disabled = plistlib.loads(user_path.read_bytes()) if user_path.exists() else {}
    user_disabled.update(dict.fromkeys(IDLE_AGENTS, True))
    root_file(user_path, plistlib.dumps(user_disabled))
    if ssh_key or enable_sshd:
        disabled["com.openssh.sshd"] = False
        root_file(data / "private/etc/ssh/sshd_config.d/000-malum.conf", b"UsePAM no\n")
    if ssh_key:
        ssh_dir = data / "private/var/root/.ssh"
        ssh_dir.mkdir(parents=True, exist_ok=True)
        os.chown(ssh_dir, 0, 0)
        ssh_dir.chmod(0o700)
        root_file(ssh_dir / "authorized_keys", f"{ssh_key}\n".encode(), 0o600)
    root_file(disabled_path, plistlib.dumps(disabled))
    # Creates the en0 network service (DHCP) on first boot, as Setup Assistant would; a no-op once it exists
    script = "/usr/sbin/networksetup -detectnewhardware"
    if hostname:
        script += "".join(f"; /usr/sbin/scutil --set {key} {hostname}"
                          for key in ("ComputerName", "LocalHostName", "HostName"))
    if timezone:
        script += f"; /usr/sbin/systemsetup -settimezone {timezone}"
    if ntp_server:
        script += (f"; /usr/sbin/systemsetup -setnetworktimeserver {ntp_server}"
                   "; /usr/sbin/systemsetup -setusingnetworktime on")
    netsetup = {"Label": "local.malum.netsetup", "RunAtLoad": True, "ProgramArguments": ["/bin/sh", "-c", script]}
    root_file(data / "Library/LaunchDaemons/local.malum.netsetup.plist", plistlib.dumps(netsetup))
    if ip:
        daemon = {"Label": "local.malum.en0", "RunAtLoad": True,
                  "ProgramArguments": ["/sbin/ifconfig", "en0", "inet", str(ip.ip), "netmask", str(ip.netmask), "alias"]}
        root_file(data / "Library/LaunchDaemons/local.malum.en0.plist", plistlib.dumps(daemon))


LANGUAGE_RE = re.compile(r"([a-z]{2,3}(?:-[A-Z][a-z]{3})?)(?:-([A-Z]{2}|[0-9]{3}))?")


def set_language(data: Path, language: str) -> None:
    """System language and region, as Setup Assistant sets them: AppleLanguages and AppleLocale in the global
    preferences of the Data volume. The login window and every account without its own setting use them.
    language is a BCP 47 tag such as de-DE (German, Germany) or en-US."""
    match = LANGUAGE_RE.fullmatch(language)
    if not match:
        raise ValueError(f"language {language!r}: use a tag like de-DE or en-US")
    path = data / "Library/Preferences/.GlobalPreferences.plist"
    prefs = plistlib.loads(path.read_bytes()) if path.exists() else {}
    lang, region = match.groups()
    prefs.update(AppleLanguages=[language], AppleLocale=f"{lang}_{region}" if region else lang)
    root_file(path, plistlib.dumps(prefs, fmt=plistlib.FMT_BINARY))


def copy_cryptex(dmg: Path, dest: Path) -> None:
    ents = attach(dmg, "-readonly")
    try:
        mnt = next(e["mount-point"] for e in ents if "mount-point" in e)
        dest.mkdir(parents=True, exist_ok=True)
        run("ditto", mnt, str(dest))
    finally:
        run("hdiutil", "detach", whole_disk(ents))


def read_public_key(path: Path) -> str:
    try:
        return ssh_keys.authorized_keys(path.read_text())
    except (UnicodeError, ValueError) as exc:
        sys.exit(f"{path}: {exc}")


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--rootfs-dir", type=Path, default=ROOTFS, help="decrypted images from extract_ipsw.py")
    ap.add_argument("--out", type=Path, default=Path("build/work/malum-nvme.img"))
    ap.add_argument("--size", default="48g", help="image size (mkfile syntax); the SSD can be larger")
    ap.add_argument("--root-ssh-key", type=Path, help="OpenSSH public key for root login (enables sshd)")
    ap.add_argument("--hostname", help="computer, local (Bonjour) and host name, e.g. malum")
    ap.add_argument("--timezone", help="time zone, e.g. America/Chicago (default: Pacific)")
    ap.add_argument("--language", help="system language and region, e.g. de-DE (default: macOS's, English)")
    ap.add_argument("--ntp-server", default=DEFAULT_NTP_SERVER,
                    help=f"NTP server for timed (default: {DEFAULT_NTP_SERVER})")
    ap.add_argument("--no-ntp", action="store_true", help="do not enable NTP/timed during first boot")
    ap.add_argument("--ip", type=ipaddress.IPv4Interface, help="static en0 address, e.g. 10.0.2.250/24")
    ap.add_argument("--tools-dir", type=Path, help="where apfs_grow and apfs_grow_xart go (default: next to --out)")
    ap.add_argument("--no-xart-role", action="store_true",
                    help="leave the xART role for a single-user pass on the Pi (the old flow)")
    ap.add_argument("--require-group", action="store_true", help="fail if System and Data can't be grouped")
    ap.add_argument("--build", choices=sorted(RELEASE_IMAGES), default=os.environ.get("MALUM_BUILD", "26C62"),
                    help="vma2 release whose decrypted images are in --rootfs-dir")
    ap.add_argument("--board", choices=sorted(BOOT_FILES), default="pi5",
                    help="boot files expected in --boot-dir: pi5 or rock3a (docs/ROCK3A.md)")
    ap.add_argument("--boot-dir", type=Path,
                    help="files for the BOOT partition (kernel_2712.img, config.txt, armstub, DTBs); "
                         "cmdline.txt with root=PARTUUID= is written for this image")
    ap.add_argument("--account", type=Path, help="account record from malum_install.py (0600 plist)")
    ap.add_argument("--kcpassword", type=Path, help="automatic login for --account (from malum_install.py)")
    ap.add_argument("--user-ssh-key", type=Path, help="OpenSSH public key for --account (enables sshd)")
    ap.add_argument("--metal-bundle", type=Path, help="signed Metal bundle for Data/Library/GPUBundles")
    ap.add_argument("--mali-autostart", action="store_true",
                    help="ROCK 3A: WindowServer renders on the Mali-G52 from boot (needs --metal-bundle)")
    ap.add_argument("--disable-services", default="",
                    help="comma-separated launchd labels to disable (daemons, and agents of the first account)")
    ap.add_argument("--feature-flags-off", default="",
                    help="comma-separated macOS feature flags to turn off, as Domain/Flag")
    ap.add_argument("--login-wallpaper", action="store_true",
                    help="convert the default wallpaper to the PNG the login window loads for --account")
    ap.add_argument("--no-sleep", action="store_true", help="no idle system, disk or display sleep, no Power Nap")
    ap.add_argument("--receipt", type=Path, help="JSON object to complete with the layout and copy to BOOT")
    return ap


def main() -> None:
    ap = build_parser()
    args = ap.parse_args()
    if sys.platform != "darwin" or os.geteuid() != 0:
        sys.exit("run on macOS with sudo")
    ssh_key = read_public_key(args.root_ssh_key) if args.root_ssh_key else None
    user_key = read_public_key(args.user_ssh_key) if args.user_ssh_key else None
    if (args.kcpassword or user_key) and not args.account:
        sys.exit("--kcpassword and --user-ssh-key need --account")
    if args.account:
        macos_account.load_record(args.account)
    if args.metal_bundle and not (args.metal_bundle / "Contents/MacOS").is_dir():
        sys.exit(f"{args.metal_bundle} is not a bundle")
    if args.mali_autostart and not args.metal_bundle:
        sys.exit("--mali-autostart needs --metal-bundle")
    if args.login_wallpaper and not args.account:
        sys.exit("--login-wallpaper needs --account (the picture is stored under the account's UUID)")
    if args.hostname and not re.fullmatch(r"[A-Za-z0-9-]{1,63}", args.hostname):
        sys.exit("--hostname must be letters, digits and hyphens")
    if args.timezone and not re.fullmatch(r"[A-Za-z0-9_+-]+(/[A-Za-z0-9_+-]+)*", args.timezone):
        sys.exit("--timezone must be a zone name like America/Chicago")
    if args.language and not LANGUAGE_RE.fullmatch(args.language):
        sys.exit("--language must be a tag like de-DE or en-US")
    ntp_server = None if args.no_ntp else args.ntp_server
    if ntp_server is not None and not validate_ntp_server(ntp_server):
        sys.exit("--ntp-server must be a valid hostname or IPv4 address")
    if args.ip and args.ip.network.prefixlen == 32:
        sys.exit("--ip needs a prefix length, e.g. 10.0.2.250/24")
    os_dmg, systemos_dmg, appos_dmg = RELEASE_IMAGES[args.build]
    for name in (os_dmg, systemos_dmg, appos_dmg):
        if not (args.rootfs_dir / name).is_file():
            sys.exit(f"missing {args.rootfs_dir / name}: run extract_os_images.py --ipsw <IPSW> first")
    if args.out.exists():
        sys.exit(f"{args.out} exists; remove it first")
    receipt = json.loads(args.receipt.read_text()) if args.receipt else None
    if receipt is not None and not isinstance(receipt, dict):
        sys.exit(f"{args.receipt} must hold a JSON object")

    args.out.parent.mkdir(parents=True, exist_ok=True)
    tools, grow, grow_xart = tool_paths(args.out, args.tools_dir)
    tools.mkdir(parents=True, exist_ok=True)
    build_apfs_grow(grow, grow_xart)
    # Block-copy the OS image's container (sealed System volume intact) into an APFS partition of the
    # same size followed by free space, which resizeContainer then grows into.
    os_ents = attach(args.rootfs_dir / os_dmg, "-readonly", "-nomount")
    try:
        src = apfs_partition(whole_disk(os_ents))
        src_bytes = plist("diskutil", "info", "-plist", src)["TotalSize"]
        part_bytes = ((src_bytes + (1 << 20) - 1) & ~((1 << 20) - 1)) + (1 << 20)  # diskutil may round down
        run("mkfile", "-n", args.size, str(args.out))
        ents = attach(args.out, "-imagekey", "diskimage-class=CRawDiskImage", "-nomount")
        disk = whole_disk(ents)
        run("diskutil", "partitionDisk", disk, "GPT", "APFS", "MalumTmp", f"{part_bytes}B", "Free Space", "Free", "R")
        if args.board == "rock3a":
            # the iSC container in front of APFS (APFS_GROW). APFS keeps table entry 2 (U-Boot's part uuid
            # nvme 0:2) and its PARTUUID; it is still empty, its data comes with the dd below.
            run("hdiutil", "detach", disk)
            with args.out.open("r+b") as f:
                old_first = gpt.partitions(f)[1]["first_lba"]
                isc_first, isc_last = gpt.insert_before(f, 2, ISC_BYTES, ISC_TYPE, "iSC")
                # the empty MalumTmp container started at old_first: no container superblock left there
                f.seek(old_first * gpt.SECTOR)
                f.write(bytes((isc_first - old_first) * gpt.SECTOR + (1 << 20)))
            ents = attach(args.out, "-imagekey", "diskimage-class=CRawDiskImage", "-nomount")
            disk = whole_disk(ents)
        target = apfs_partition(disk)
        if plist("diskutil", "info", "-plist", target)["TotalSize"] < src_bytes:
            sys.exit(f"partition {target} is smaller than the OS container ({src_bytes} B)")
        run("diskutil", "unmountDisk", "force", disk)
        subprocess.run(["dd", f"if={raw(src)}", f"of={raw(target)}", "bs=4m", "status=progress"], check=True)
    finally:
        run("hdiutil", "detach", whole_disk(os_ents))
    run("hdiutil", "detach", disk)
    if args.board != "rock3a":
        with args.out.open("r+b") as f:  # apfs_boot_util aborts mount-phase-1 without an iSC container
            isc_first, isc_last = gpt.add_partition(f, ISC_BYTES, ISC_TYPE, "iSC")

    ents = attach(args.out, "-imagekey", "diskimage-class=CRawDiskImage", "-nomount")
    disk = whole_disk(ents)
    store = apfs_partition(disk)
    try:
        run("diskutil", "apfs", "resizeContainer", store, "0")
        xart_volume = make_isc(disk)
        c = container_for_store(store)
        cref = c["ContainerReference"]
        system = volume_with_role(c, "System")
        if not system:
            sys.exit("no System-role volume in the OS image's container")
        # The restore image's System volume isn't in a volume group, so diskutil refuses -groupWith.
        for role, name in (("D", "Data"), ("B", "Preboot"), ("V", "VM")):
            if not volume_with_role(container_for_store(store), name):
                run("diskutil", "apfs", "addVolume", cref, "APFS", name, "-role", role, "-nomount")
        c = container_for_store(store)

        sys_mnt = mount(system)
        data_mnt = mount(volume_with_role(c, "Data"))
        run("ditto", str(sys_mnt / "System/Library/Templates/Data"), str(data_mnt))
        provision_data(data_mnt, ssh_key, args.ip, args.hostname, args.timezone, ntp_server,
                       enable_sshd=bool(user_key), graphics=bool(args.metal_bundle))
        if args.language:
            set_language(data_mnt, args.language)
        if args.disable_services:
            disable_services(data_mnt, sys_mnt, [x for x in args.disable_services.split(",") if x])
        if args.feature_flags_off:
            disable_feature_flags(data_mnt, [x for x in args.feature_flags_off.split(",") if x])
        if args.no_sleep:
            disable_sleep(data_mnt)
        if args.account:
            name = macos_account.install(data_mnt, sys_mnt, args.account, args.kcpassword, user_key)
            print(f"[NVME-IMG] created administrator {name} (uid {macos_account.UID})", flush=True)
        if args.login_wallpaper:
            install_login_wallpaper(data_mnt, sys_mnt, args.account)
        if args.metal_bundle:
            install_bundle(args.metal_bundle, data_mnt)
        if args.mali_autostart:
            install_mali_autostart(data_mnt)
        if args.board == "rock3a":
            install_apfs_grow(data_mnt)
        # Malum's PAC rewriting fails cc_fips_test's integrity check, and launchd panics on that.
        run("mount", "-uw", str(sys_mnt))
        fips = sys_mnt / "usr/libexec/cc_fips_test"
        run("mv", str(fips), f"{fips}.orig")
        run("cp", str(sys_mnt / "usr/bin/true"), str(fips))
        # macOS 27.3 force-enables mobileactivationd, so disabled.plist (IDLE_DAEMONS) no longer stops it.
        # Without a SEP it cannot read the OS identity certificate ("Failed to retrieve OIC: 2") and calls
        # os_crash on every launch. /usr/bin/true exits cleanly instead: its clients get an error, as when
        # the service was disabled.
        activation = sys_mnt / "usr/libexec/mobileactivationd"
        if activation.is_file():
            run("mv", str(activation), f"{activation}.orig")
            run("cp", str(sys_mnt / "usr/bin/true"), str(activation))
        run("cp", str(grow), str(sys_mnt / "usr/libexec/apfs_grow"))
        run("cp", str(grow_xart), str(sys_mnt / "usr/libexec/apfs_grow_xart"))
        preboot = mount(volume_with_role(c, "Preboot"))
        copy_cryptex(args.rootfs_dir / systemos_dmg, preboot / "Cryptexes/OS")
        copy_cryptex(args.rootfs_dir / appos_dmg, preboot / "Cryptexes/App")
        grouped = group_system_data(grow, system)
        print(run("diskutil", "apfs", "list", cref), flush=True)
    finally:
        run("diskutil", "unmountDisk", "force", disk)
        run("hdiutil", "detach", disk)
    if not grouped and args.require_group:
        sys.exit("System and Data are not volume-grouped; this image needs a single-user pass (see README)")

    xart_set = not args.no_xart_role
    if xart_set:
        copies = apfs_xart.assign_xart(args.out, xart_volume, isc_first * gpt.SECTOR,
                                       (isc_last - isc_first + 1) * gpt.SECTOR)
        print(f"[NVME-IMG] xART role set in {copies} superblock copies of volume {xart_volume}", flush=True)

    ents = attach(args.out, "-imagekey", "diskimage-class=CRawDiskImage", "-nomount")
    disk = whole_disk(ents)
    try:
        isc_ref = check_isc_roles(disk, xart_set)
        run("diskutil", "verifyVolume", isc_ref)
        run("diskutil", "verifyVolume", container_for_store(apfs_partition(disk))["ContainerReference"])
        parts = plist("diskutil", "list", "-plist", disk)["AllDisksAndPartitions"][0]["Partitions"]
        efi = [p["DeviceIdentifier"] for p in parts if p.get("Content") == "EFI"]
        root_guid = plist("diskutil", "info", "-plist", apfs_partition(disk))["DiskUUID"]
        if args.boot_dir:
            if len(efi) != 1:
                sys.exit(f"expected one EFI partition on {disk} for BOOT, got {efi}")
            if receipt is not None:
                with args.out.open("rb") as f:
                    receipt["layout"] = {"disk_guid": gpt.disk_guid(f), "partitions": gpt.partitions(f),
                                         "root_partuuid": str(uuid.UUID(root_guid)).upper()}
                receipt["xart_role_set"] = xart_set
                receipt["system_data_grouped"] = grouped
            fill_boot("/dev/" + efi[0], args.boot_dir, root_guid, receipt, args.board)
    finally:
        run("hdiutil", "detach", disk)

    with args.out.open("rb") as f:
        table = gpt.partitions(f)
    if [p["type"] for p in table] != [EFI_TYPE, APFS_TYPE, ISC_TYPE]:
        sys.exit(f"unexpected partition table {table}")
    if table[1]["guid"] != str(uuid.UUID(root_guid)).upper():
        sys.exit("the APFS partition GUID changed after BOOT was written")
    if receipt is not None:
        args.receipt.write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n")
    if os.environ.get("SUDO_UID"):
        for path in (args.out, grow, grow_xart, grow.with_suffix(".entitlements"),
                     *([tools] if args.tools_dir else []), *([args.receipt] if args.receipt else [])):
            os.chown(path, int(os.environ["SUDO_UID"]), int(os.environ["SUDO_GID"]))
    print(f"[NVME-IMG] {args.out}, {grow} and {grow_xart} ready")
    if args.boot_dir:
        print(f"[NVME-IMG] BOOT holds the boot files and cmdline.txt root=PARTUUID={str(uuid.UUID(root_guid)).upper()}")
    if xart_set and grouped:
        print("[NVME-IMG] xART role set and System+Data grouped: no single-user pass needed")
        return
    print("[NVME-IMG] First boot needs one single-user pass; see README:")
    if not xart_set:
        print(f"[NVME-IMG]   apfs_grow_xart setrole <iSC-volume> 1 {XART_ROLE}")
    if not grouped:
        print("[NVME-IMG]   apfs_grow vgadd <System-volume> 0 1")


if __name__ == "__main__":
    main()
