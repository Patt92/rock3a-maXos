# Standalone ROCK 3A NVMe diagnostic. Use the same distro boot variables and filenames
# as Armbian. Keep temporary variables in RAM. No env import, raw writes or SPI changes.
setenv r3dev 0
if test "${devtype}" = "nvme"; then
    if test -n "${devnum}"; then setenv r3dev ${devnum}; fi
fi
setenv r3src ${r3dev}:1
setenv r3fdt 0x12000000
setenv r3buf 0x09000000
setenv r3console ttyS2,1500000
if test "${board}" = "qemu-arm"; then
    setenv r3buf 0x47000000
    setenv r3fdt 0x48000000
    setenv r3console ttyAMA0,115200
fi
if test "${board}" != "qemu-arm"; then
    setenv kernel_addr_r 0x02000000
    setenv ramdisk_addr_r 0x12180000
fi
echo R3: Debian 13 NVMe diagnostic on ${r3src}
# The release token doubles as the text for the FAT checkpoints. fatwrite is optional.
setenv r3log no
if load nvme ${r3src} ${r3buf} /R3ID.TXT; then
    if test "${filesize}" != "20"; then exit 1; fi
    if fatwrite nvme ${r3src} ${r3buf} /U1START.TXT 20; then setenv r3log yes; fi
else
    echo R3: wrong medium
    exit 1
fi
setenv r3video
if test -e nvme ${r3src} /HDMI720.TXT; then setenv r3video video=HDMI-A-1:1280x720@60D; fi
if test -e nvme ${r3src} /HDMIOFF.TXT; then setenv r3video video=HDMI-A-1:d; fi
setenv bootargs root=UUID=@ROOT@ rootfstype=ext4 rootwait rw console=${r3console} console=tty1 consoleblank=0 loglevel=7 log_buf_len=2M printk.time=1 cma=256M deferred_probe_timeout=20 ${r3video}
if load nvme ${r3src} ${ramdisk_addr_r} /uInitrd; then
    if test "${filesize}" != "@INITLEN@"; then exit 1; fi
    if test "${r3log}" = "yes"; then fatwrite nvme ${r3src} ${r3buf} /U2INIT.TXT 20 || setenv r3log no; fi
else
    echo R3: initrd load failed
    exit 1
fi
if load nvme ${r3src} ${kernel_addr_r} /Image; then
    if test "${filesize}" != "@IMGLEN@"; then exit 1; fi
    if test "${r3log}" = "yes"; then fatwrite nvme ${r3src} ${r3buf} /U3IMAGE.TXT 20 || setenv r3log no; fi
else
    echo R3: kernel load failed
    exit 1
fi
if load nvme ${r3src} ${r3fdt} /dtb/rockchip/rk3568-rock-3a.dtb; then
    if test "${filesize}" != "@SIZE@"; then echo R3: wrong DTB size; exit 1; fi
    if test "${r3log}" = "yes"; then fatwrite nvme ${r3src} ${r3fdt} /U4RAM.DTB @SIZE@ || setenv r3log no; fi
else
    echo R3: DTB load failed
    exit 1
fi
fdt addr ${r3fdt} || exit 1
fdt resize 65536 || exit 1
# The virt VM needs its own CPU, memory, interrupt and PCI topology, never the SoC DTB.
if test "${board}" = "qemu-arm"; then
    echo R3: virtual test only, using QEMU firmware DTB
    fdt move ${fdt_addr} ${r3fdt} 0x100000 || exit 1
fi
if test "${r3log}" = "yes"; then fatwrite nvme ${r3src} ${r3buf} /U5BOOTI.TXT 20 || setenv r3log no; fi
echo R3: entering Linux
booti ${kernel_addr_r} ${ramdisk_addr_r} ${r3fdt}
if test "${r3log}" = "yes"; then fatwrite nvme ${r3src} ${r3buf} /U6RETURN.TXT 20; fi
exit 1
