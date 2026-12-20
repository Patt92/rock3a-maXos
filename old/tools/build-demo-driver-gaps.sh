#!/usr/bin/env bash
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
for driver in AppleI386PCI hfs/hfs_encodings IOHIDFamily ApplePS2Controller; do
    logfile="$root/logs/kext-${driver//\//-}-build.log"
    echo "Building $driver -> $logfile"
    bash "$root/tools/build-kext.sh" "$driver" >"$logfile" 2>&1 || {
        tail -n 20 "$logfile"
        exit 1
    }
done
