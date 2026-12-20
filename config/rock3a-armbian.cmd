# External firmware FDT for the single-NVMe ROCK 3A build. As in Armbian,
# use the boot device selected by U-Boot; do not import Linux root or initrd settings.
setenv r3dev 0
if test "${devtype}" = "nvme"; then
    if test -n "${devnum}"; then
        setenv r3dev ${devnum}
    fi
fi
setenv r3part 1
if test "${devtype}" = "nvme"; then
    if test -n "${distro_bootpart}"; then
        setenv r3part ${distro_bootpart}
    fi
fi
setenv r3src ${r3dev}:${r3part}
setenv malum_addr 0x10080000
# fdt_addr_r=0x12000000 on some RK3568 builds overlaps our 78 MiB image.
setenv malum_fdt 0x0a000000
if part uuid nvme ${r3dev}:2 malum_root; then
    setenv bootargs root=PARTUUID=${malum_root}
else
    echo ROCK3A: missing NVMe system partition
    exit 1
fi
if load nvme ${r3src} ${malum_addr} /malum_rock3a.img; then
    echo ROCK3A: kernel loaded
else
    echo ROCK3A: missing kernel
    exit 1
fi
if load nvme ${r3src} ${malum_fdt} /dtb/rockchip/rk3568-rock-3a.dtb; then
    echo ROCK3A: external board DTB loaded
else
    echo ROCK3A: missing board DTB
    exit 1
fi
fdt addr ${malum_fdt} || exit 1
fdt resize 65536 || exit 1
setenv fdt_high 0xffffffffffffffff
booti ${malum_addr} - ${malum_fdt}
