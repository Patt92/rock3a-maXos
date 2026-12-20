# U-Boot boot script for Project Malum on the Radxa ROCK 3A (docs/ROCK3A.md).
# Build: mkimage -A arm64 -O linux -T script -C none -d config/rock3a-boot.cmd boot.scr
# and copy boot.scr with malum_rock3a.img to the BOOT (EFI) partition of the NVMe SSD.

# This profile is for the single NVMe in the M-key socket. Do not inherit stale MMC/USB
# device variables from a previous distro boot attempt. Never save these temporary settings.
echo ROCK3A: boot.scr started
# PCI and NVMe are already available if firmware just read this script from the SSD.
# Only rescan for a script loaded from a separate boot medium.
if test "${devtype}" != "nvme"; then
    pci enum
    nvme scan
fi
if part uuid nvme 0:2 malum_root; then
    echo ROCK3A: NVMe partition 2 UUID ${malum_root}
else
    echo ROCK3A: cannot read NVMe 0 partition 2
    exit 1
fi
setenv bootargs root=PARTUUID=${malum_root}

# Keep the FDT outside the image: the common RK3568 fdt_addr_r is inside this load range.
setenv malum_addr 0x10080000
setenv malum_fdt 0x0a000000
if load nvme 0:1 ${malum_addr} malum_rock3a.img; then
    echo ROCK3A: image loaded, bytes in hex ${filesize}
else
    echo ROCK3A: malum_rock3a.img missing from NVMe 0 partition 1
    exit 1
fi
if test -z "${fdtcontroladdr}"; then
    echo ROCK3A: no U-Boot control FDT
    exit 1
fi
if fdt move ${fdtcontroladdr} ${malum_fdt} 0x40000; then
    setenv fdt_high 0xffffffffffffffff
    echo ROCK3A: starting booti
    booti ${malum_addr} - ${malum_fdt}
else
    echo ROCK3A: FDT copy failed
    exit 1
fi
