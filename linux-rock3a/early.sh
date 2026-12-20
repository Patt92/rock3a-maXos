#!/bin/sh
# Debian initramfs-tools / klibc, no dependency on the mounted root or graphics.
# Limit the wait for the BOOT filesystem; the normal initramfs will keep trying root.
phase=$1
out=/run/r3fat
mkdir -p "$out"
if [ "$phase" = K1 ]; then
    modprobe phy-rockchip-snps-pcie3 || echo 'R3: PCIe PHY module unavailable' >/dev/kmsg
fi
n=0
while [ "$n" -lt 6 ]; do
    for dev in /dev/nvme*n*p1; do
        [ -b "$dev" ] || continue
        id=$(blkid -s UUID -o value "$dev" 2>/dev/null)
        [ "$id" = '@BOOT@' ] || continue
        mount -t vfat -o rw,nosuid,nodev,noexec,iocharset=ascii "$dev" "$out" || continue
        if [ "$(cat "$out/R3ID.TXT" 2>/dev/null)" = '@TOKEN@' ]; then
            {
                echo "stage=$phase"
                cat /proc/sys/kernel/random/boot_id /proc/uptime /proc/cmdline
                if [ -r /proc/device-tree/model ]; then read -r board </proc/device-tree/model || :; echo "$board"; fi
                echo
                cat /proc/partitions /proc/mounts
            } >"$out/$phase.TXT"
            dmesg >"$out/$phase.LOG" 2>&1
            sync
            umount "$out" || echo 'R3: FAT unmount failed' >/dev/kmsg
            exit 0
        fi
        umount "$out" || exit 1
    done
    n=$((n+1))
    sleep 1
done
echo "R3: $phase no matching NVMe FAT" >/dev/kmsg
exit 0
