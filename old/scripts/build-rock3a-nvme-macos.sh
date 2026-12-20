#!/usr/bin/env bash
# Build the bootable ROCK 3A NVMe image on an Apple silicon Mac (Xcode command line tools).
# Boot files come from the Linux half: build/rock3a-boot/{malum_rock3a.img,boot.scr}
# (scripts/build-rock3a-boot.sh). The APFS side needs macOS; see docs/ROCK3A.md#build.
#
# Usage: scripts/build-rock3a-nvme-macos.sh [/path/to/UniversalMac_27.2.1_26B131_Restore.ipsw]
# Optional environment: SIZE (default 48g), OUT (default build/work/malum-rock3a-nvme.img),
# HOSTNAME_, ACCOUNT, SSH_KEY, ROOT_SSH_KEY (paths/flags, passed through when set).
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
cd "$root"
ipsw=${1:-}
size=${SIZE:-48g}
out=${OUT:-build/work/malum-rock3a-nvme.img}
boot=build/rock3a-boot

[[ $(uname -s) == Darwin ]] || { echo "this script runs on macOS (use build-rock3a-boot.sh on Linux)" >&2; exit 1; }
[[ -e /usr/bin/aea ]] || { echo "missing /usr/bin/aea; update macOS or use malum-install" >&2; exit 1; }
for f in "$boot/malum_rock3a.img" "$boot/boot.scr"; do
    [[ -f "$f" ]] || { echo "missing $f; copy build/rock3a-boot from the Linux build" >&2; exit 1; }
done

# Check the actual compiled payload, not just the presence of a legacy image header.
(cd "$boot" && shasum -a 256 -c SHA256SUMS)
python3 -I - <<'PYBOOT'
from pathlib import Path
import sys
sys.path.insert(0, str(Path("malum-xlate").resolve()))
import boot_scr
blob = Path("build/rock3a-boot/boot.scr").read_bytes()
info = boot_scr.verify(blob)
if blob[-info["size"]:] != Path("config/rock3a-boot.cmd").read_bytes():
    raise SystemExit("boot.scr does not match config/rock3a-boot.cmd")
PYBOOT

if [[ -n "$ipsw" ]]; then
    python3 malum-xlate/extract_os_images.py --ipsw "$ipsw"
else
    echo "== no IPSW given; downloading it (25.6 GB, resumable)"
    python3 malum-xlate/extract_os_images.py
fi

args=(--board rock3a --rootfs-dir build/macos27-rootfs --boot-dir "$boot" --out "$out" --size "$size")
[[ -n "${HOSTNAME_:-}" ]] && args+=(--hostname "$HOSTNAME_")
[[ -n "${ACCOUNT:-}" ]] && args+=(--account "$ACCOUNT")
[[ -n "${SSH_KEY:-}" ]] && args+=(--ssh-key "$SSH_KEY")
[[ -n "${ROOT_SSH_KEY:-}" ]] && args+=(--root-ssh-key "$ROOT_SSH_KEY")

echo "== building $out ($size)"
sudo python3 malum-xlate/build_nvme_image.py "${args[@]}"
ls -lh "$out"
echo "Full disk image: $out. The smaller malum_rock3a.img is only a BOOT partition file."
