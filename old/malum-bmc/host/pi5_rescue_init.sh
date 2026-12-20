#!/bin/sh
export PATH=/bin:/sbin:/usr/bin:/usr/sbin
mount -t proc proc /proc
mount -t sysfs sysfs /sys
mount -t devtmpfs devtmpfs /dev
mkdir -p /dev/pts /mnt/sd /tmp
mount -t devpts devpts /dev/pts 2>/dev/null || true

echo ""
echo "=== RAVYN PI5 RESCUE LINUX BOOTED ==="
uname -a

# Bring up loopback and Gigabit eth0
ip link set lo up 2>/dev/null || ifconfig lo up
for i in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15; do
    if [ -d /sys/class/net/eth0 ]; then break; fi
    sleep 0.5
done
ip link set eth0 up 2>/dev/null || ifconfig eth0 up
ip addr flush dev eth0 2>/dev/null || true
ip addr add 192.168.77.2/24 dev eth0 2>/dev/null || ifconfig eth0 192.168.77.2 netmask 255.255.255.0 up
ip route add default via 192.168.77.1 2>/dev/null || route add default gw 192.168.77.1 2>/dev/null || true
ip addr show eth0 2>&1 || ifconfig eth0

# Wait for SD card block device
for i in 1 2 3 4 5 6 7 8 9 10; do
    if [ -b /dev/mmcblk0p1 ] || [ -b /dev/mmcblk0 ]; then break; fi
    sleep 0.5
done
ls -la /dev/mmcblk* 2>&1 || true

# Mount SD card READ-ONLY (never write until 100% backed up and SHA-256 verified!)
if [ -b /dev/mmcblk0p1 ]; then
    mount -t vfat -o ro /dev/mmcblk0p1 /mnt/sd 2>&1 || mount -o ro /dev/mmcblk0p1 /mnt/sd 2>&1 || true
fi
echo "=== /mnt/sd CONTENTS ==="
ls -la /mnt/sd 2>&1 || true
df -h /mnt/sd 2>&1 || true

# Start lightweight remote command server on port 2324 (direct private Ethernet cable)
(while true; do
    nc -l -p 2324 -e /bin/sh 2>/dev/null || sleep 0.5
done) &
# Second concurrent port 2325 for parallel data/control
(while true; do
    nc -l -p 2325 -e /bin/sh 2>/dev/null || sleep 0.5
done) &

echo "=== PI5 RESCUE LINUX READY (192.168.77.2:2324) ==="
exec /bin/sh
