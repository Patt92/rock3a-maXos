#!/usr/bin/env bash
# Build the ROCK 3A boot artifacts from a local macOS 26B131 IPSW, on Linux:
#   build/rock3a-boot/malum_rock3a.img  (stage-1 + EL2 + TrustCache + DeviceTree + boot_args + kernel + kext)
#   build/rock3a-boot/boot.scr          (U-Boot script image, see config/rock3a-boot.cmd)
#   build/rock3a-boot/SHA256SUMS
# The bootable APFS disk itself is built on macOS (docs/ROCK3A.md#build); this script stops at BOOT.
# Needs: python3, aarch64-linux-gnu-{gcc,objcopy,nm,objdump}, clang/ld.lld for the kext.
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
cd "$root"
ipsw=${1:-build/downloads/Apple-26B131/UniversalMac_27.2.1_26B131_Restore.ipsw}
work=${MALUM_ROCK3A_WORK:-build/work-rock3a-real}
out=build/rock3a-boot

for tool in python3 aarch64-linux-gnu-gcc aarch64-linux-gnu-objcopy aarch64-linux-gnu-nm \
            aarch64-linux-gnu-objdump clang clang++ ld.lld llvm-objcopy llvm-nm; do
    command -v "$tool" >/dev/null || { echo "missing tool: $tool (see CONTRIBUTING.md)" >&2; exit 1; }
done
if [[ -z "${MALUM_LZFSE_SO:-}" ]] && ! python3 -c 'import ctypes.util,sys; sys.exit(0 if ctypes.util.find_library("lzfse") else 1)'; then
    echo "liblzfse is needed to unwrap Apple's IM4P files: install liblzfse1 or set MALUM_LZFSE_SO" >&2
    exit 1
fi
[[ -f "$ipsw" ]] || { echo "IPSW not found: $ipsw" >&2; echo "usage: $0 [UniversalMac_27.2.1_26B131_Restore.ipsw]" >&2; exit 1; }

export PYTHONPATH=malum-xlate${PYTHONPATH:+:$PYTHONPATH}
mkdir -p "$work" "$out"

echo "== extract kernelcache, DeviceTree and TrustCaches"
python3 malum-xlate/extract_ipsw.py "$ipsw"
cp -f build/work/vma2_raw.img "$work/vma2_raw.img"

echo "== translate, shim (GICv3 Non-secure mode) and ROCK 3A driver suite"
MALUM_WORK_DIR=$work python3 malum-xlate/malum_xlate.py
MALUM_WORK_DIR=$work python3 malum-xlate/inject_el1_shim.py --board rock3a
MALUM_WORK_DIR=$work python3 malum-kext/build_malum_kext.py --board rock3a \
    --kc-ref "$work/vma2_arm64.img" --kc-in "$work/vma2_arm64_e.img" --kc-out "$work/vma2_arm64_e.img" \
    --build-dir "$work/kext" --ipsw "$ipsw"

echo "== pack kernel image with every TrustCache from the IPSW"
trustcaches=$(ls build/macos27-rootfs/*.trustcache | paste -sd, -)
MALUM_WORK_DIR=$work python3 malum-xlate/malum_pack.py --board rock3a \
    --trustcaches "$trustcaches" --out "$work/malum_rock3a.img"

echo "== build boot.scr and stage BOOT"
python3 malum-xlate/boot_scr.py config/rock3a-boot.cmd "$out/boot.scr"
cp -f "$work/malum_rock3a.img" "$out/malum_rock3a.img"
(cd "$out" && sha256sum malum_rock3a.img boot.scr > SHA256SUMS)
cat "$out/SHA256SUMS"
echo "BOOT staged in $out. A bootable APFS disk needs macOS: docs/ROCK3A.md#build"
