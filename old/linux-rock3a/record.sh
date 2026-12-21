#!/bin/sh
# The FAT partition is mounted only during snapshots. Do not execute anything from it.
set -eu
export LC_ALL=C
base=/run/r3diag
mkdir -p "$base"
part=$(blkid -U '@BOOT@')
case "$part" in /dev/nvme*n*p1) ;; *) echo 'R3: wrong log target'; exit 1;; esac
boot=$(cat /proc/sys/kernel/random/boot_id)
folder=$(printf '%s' "$boot" | cut -c1-8)
led=/sys/class/leds/blue:heartbeat
info() {
    echo "Boot ID: $boot"
    echo "Sample: $1"
    cat /proc/uptime /proc/cmdline
    tr '\000' '\n' </proc/device-tree/model
    cat /etc/os-release
    uname -a
    findmnt -no SOURCE,FSTYPE,OPTIONS /
    lsblk -o NAME,TYPE,SIZE,FSTYPE,PARTUUID,MOUNTPOINTS
    systemctl is-system-running || :
    echo "multi-user.target: $(systemctl is-active multi-user.target || :)"
    echo "SSH: $(systemctl is-active ssh.service || :)"
    echo "Network: $(systemctl is-active systemd-networkd.service || :)"
    systemctl --no-pager --failed || :
    ip -brief address || :
    for node in /sys/class/net/*/carrier /sys/class/net/*/speed /sys/class/thermal/thermal_zone*/temp /sys/class/drm/card*-*/status /sys/class/drm/card*-*/enabled /sys/class/drm/card*-*/modes /sys/class/graphics/fb*/name /sys/class/leds/*/trigger; do
        [ -f "$node" ] || continue
        case "$node" in /sys/class/net/lo/speed) continue;; esac
        printf '%s: ' "$node"; cat "$node" || :
    done
    for node in /sys/class/drm/card*-*/edid; do
        [ -f "$node" ] || continue
        case "$node" in /sys/class/net/lo/speed) continue;; esac
        printf '%s bytes: ' "$node"; wc -c <"$node" || :
    done
    for node in /sys/bus/pci/devices/*; do
        [ -d "$node" ] || continue
        echo "PCI $node"
        for k in vendor device current_link_speed current_link_width; do
            if [ -r "$node/$k" ]; then printf '%s: ' "$k"; cat "$node/$k" || :; fi
        done
    done
    cat /proc/interrupts
    for data in devices_deferred regulator/regulator_summary clk/clk_summary; do
        if [ -r "/sys/kernel/debug/$data" ]; then
            echo "$data"; grep -Ei 'hdmi|ldo1|ldo9|vop|gmac|pcie|phy|vcc3v3|nvme|drm|dclk|hpll' "/sys/kernel/debug/$data" || :
        fi
    done
    if [ -r /sys/kernel/debug/dri/0/state ]; then head -c 8192 /sys/kernel/debug/dri/0/state || :; fi
}
cleanup() { if mountpoint -q "$base"; then umount "$base"; fi; }
trap cleanup EXIT
if [ -w "$led/trigger" ]; then echo heartbeat >"$led/trigger" || :; fi
for stage in 00 05 20 60 120 180; do
    case "$stage" in 05) sleep 5;; 20) sleep 15;; 60) sleep 40;; 120|180) sleep 60;; esac
    echo "R3: Debian systemd $stage boot=$boot" >/dev/kmsg
    printf '\nROCK 3A / Debian 13: systemd %s  Boot-ID %s\n' "$stage" "$folder" >/dev/tty1 || :
    mount -t vfat -o rw,nosuid,nodev,noexec,iocharset=ascii,umask=077 "$part" "$base"
    [ "$(cat "$base/R3ID.TXT")" = '@TOKEN@' ] || exit 1
    dir="$base/LOGS/$folder"
    mkdir -p "$dir"
    printf '%s\n' "$folder" >"$base/LAST.TXT"
    if [ "$stage" = 00 ]; then
        for phase in K1 K2; do
            if grep -aqF "$boot" "$base/$phase.TXT" 2>/dev/null; then
                cp "$base/$phase.TXT" "$dir/"
                if [ -f "$base/$phase.LOG" ]; then cp "$base/$phase.LOG" "$dir/"; fi
            fi
        done
    fi
    info "$stage" >"$dir/S$stage.TXT" 2>&1
    dmesg >"$dir/DMESG.LOG" 2>&1 || :
    journalctl -b --no-pager -o short-monotonic -n 900 >"$dir/JOURNAL.LOG" 2>&1 || :
    if [ -r /sys/firmware/fdt ]; then cp /sys/firmware/fdt "$dir/LIVE.DTB" || :; fi
    printf 'systemd %s boot=%s\n' "$stage" "$folder" >"$base/STATUS.TXT"
    auto=yes
    if [ -e "$base/STAYON.TXT" ]; then auto=no; fi
    sync
    umount "$base"
done
if [ "$auto" = yes ]; then
    echo 'R3: three-minute diagnostic complete, requesting clean poweroff'
    systemctl --no-block poweroff
fi
