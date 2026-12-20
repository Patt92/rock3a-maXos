#!/usr/bin/env bash
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
name=${1:?Usage: build-kext.sh relative-extension-directory}
case "$name" in /*|*..*) echo "Expected a source-relative extension path" >&2; exit 2;; esac
component=${2:-}
if [[ -n $component && ! ( ( $name == IOGraphics && ( $component == family || $component == gop ) ) || ( $name == IOACPIFamily && $component == platform ) ) ]]; then
    echo "Expected IOGraphics family/gop or IOACPIFamily platform" >&2; exit 2
fi
src="$root/src/ravynos"
sdk="$root/build/Developer/Platforms/ravynOS.platform/Developer/SDKs/ravynOS.sdk"
toolchain="$root/build/Toolchains/Default.xctoolchain"
obj="$root/build/obj/pci-firmware-20261028-bg/$name${component:+-$component}"
mkdir -p "$obj"
# bmake keeps source-relative object paths; create their parent directories.
while IFS= read -r -d '' directory; do
    mkdir -p "$obj/$directory"
done < <(cd "$src/Kernel/Extensions/$name" && find . -type d -print0)
if [[ $name == IOGraphics ]]; then
    mkdir -p "$obj/IOKit/graphics/tl"
fi
if [[ $name == IOHIDFamily ]]; then
    mkdir -p "$obj/IOHIDSystem" "$obj/IOHIDFamily"
fi
export LD_LIBRARY_PATH="$root/build/host/lib:$toolchain/usr/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
cd "$src/Kernel/Extensions/$name"
MAKEOBJDIR="$obj" bmake -m "$src/BSD/share/mk" \
 ROOT_SOURCE_DIR="$src" ROOT_BINARY_DIR="$root/build" \
 TOOLCHAIN="$toolchain" RAVYN_SDKROOT="$sdk" SDKROOT="$sdk" \
 GRAPHICS_COMPONENT="${component:-combined}" ACPI_COMPONENT="${component:-combined}" \
 MACHINE=x86_64 MACHINE_ARCH=x86_64 MACHINE_CPUARCH=x86_64 \
 MACOS_VERSION_MIN=10.15 MK_AUTO_OBJ=no SUBDIR= \
 CC="$toolchain/usr/bin/clang -target x86_64-apple-darwin19.6" \
 CXX="$toolchain/usr/bin/clang++ -target x86_64-apple-darwin19.6" \
 LD="$toolchain/usr/bin/ld64" LINKER_TYPE=mac LINKER_VERSION=100000 \
 CXXSTD=gnu++14 -j4 all
