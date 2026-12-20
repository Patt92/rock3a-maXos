#!/bin/bash
# usage: build-and-verify.sh NN   (new profile name arm-recovery-apfs-NN, run arm-recovery-apfs-mount-NN)
set -e
N=$1
cd /mnt/build/ravynOS
L=arm64/logs
python3 arm64/tools/build-native-apfs.py --adapt-probe > $L/build-native-apfs-$N.log 2>&1
python3 arm64/tools/build-apfs-bridge.py --adapt-probe > $L/build-apfs-bridge-$N.log 2>&1 || { tail -n 15 $L/build-apfs-bridge-$N.log; exit 2; }
python3 arm64/tools/build-recovery-apfs-kernel.py --adapt-probe --name arm-recovery-apfs-$N > $L/build-arm-recovery-apfs-$N.log 2>&1 || { tail -n 15 $L/build-arm-recovery-apfs-$N.log; exit 3; }
set +e
python3 arm64/tools/verify-apfs-mount.py --profile arm-recovery-apfs-$N --name arm-recovery-apfs-mount-$N > $L/verify-arm-recovery-apfs-mount-$N.log 2>&1
echo "verify-exit=$?"
grep -a -E 'iterator_next|panic\(' $L/arm-recovery-apfs-mount-$N-serial.raw | cut -c1-220 | head -n 12
tail -n 3 $L/verify-arm-recovery-apfs-mount-$N.log
