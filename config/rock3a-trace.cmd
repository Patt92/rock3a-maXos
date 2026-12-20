# Temporary one-attempt diagnostic for the existing ROCK 3A DTB profile.
# @RUN@ is a fresh, Mac-created 8.3 directory; never create one from firmware.
setenv r3dev 0
setenv r3part 1
if test "${devtype}" = "nvme"; then
    if test -n "${devnum}"; then setenv r3dev ${devnum}; fi
    if test -n "${distro_bootpart}"; then setenv r3part ${distro_bootpart}; fi
fi
setenv r3src ${r3dev}:${r3part}
setenv malum_addr 0x10080000
setenv malum_fdt 0x0a000000
setenv r3buf 0x09000000
# Do not write to a different device or mix multiple attempts into one report.
setenv r3log no
if test -e nvme ${r3src} /@RUN@/START.BIN; then
    echo ROCK3A: existing trace left intact
else
    if load nvme ${r3src} ${r3buf} /@RUN@/TOKEN.BIN 20; then
        if test "${filesize}" = "20"; then
            if fatwrite nvme ${r3src} ${r3buf} /@RUN@/START.BIN 20; then
                setenv r3log yes
            fi
        fi
    fi
fi
part uuid nvme ${r3dev}:2 malum_root || exit 1
setenv bootargs root=PARTUUID=${malum_root}
if test "${r3log}" = "yes"; then
    fatwrite nvme ${r3src} ${r3buf} /@RUN@/UUID.BIN 20 || setenv r3log no
fi
load nvme ${r3src} ${malum_addr} /malum_rock3a.img || exit 1
if test "${filesize}" != "4e69000"; then exit 1; fi
if test "${r3log}" = "yes"; then
    fatwrite nvme ${r3src} ${r3buf} /@RUN@/KERNEL.BIN 20 || setenv r3log no
fi
load nvme ${r3src} ${malum_fdt} /dtb/rockchip/rk3568-rock-3a.dtb || exit 1
if test "${filesize}" != "f930"; then exit 1; fi
# Before fdt resize or U-Boot fixups: copy only the verified length of the loaded file.
if test "${r3log}" = "yes"; then
    fatwrite nvme ${r3src} ${malum_fdt} /@RUN@/RAM.DTB f930 || setenv r3log no
fi
fdt addr ${malum_fdt} || exit 1
fdt resize 65536 || exit 1
setenv fdt_high 0xffffffffffffffff
if test "${r3log}" = "yes"; then
    fatwrite nvme ${r3src} ${r3buf} /@RUN@/READY.BIN 20 || setenv r3log no
fi
booti ${malum_addr} - ${malum_fdt}
if test "${r3log}" = "yes"; then
    fatwrite nvme ${r3src} ${r3buf} /@RUN@/RETURN.BIN 20 || setenv r3log no
fi
exit 1
