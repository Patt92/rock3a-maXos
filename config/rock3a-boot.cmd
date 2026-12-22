# The ROCK 3A boot script (RK3568, 4 GB, U-Boot 2026.04 from SPI); the only one. Rendered with the real
# file sizes by malum-xlate/rock3a_boot_files.py into boot.scr/boot.cmd.
# BOOT is one flat FAT32 partition: kernel image, this script, the board DTB and the token R3ID.TXT,
# which must always exist (it is also the readability check). A 32-byte token (hex 20) plus an empty
# R3LOG directory makes a logged run: the script then keeps a RAM boot log and arms the watchdog.
# Temporary variables stay in RAM. No env save, no raw block writes, no SPI access.
setenv r3dev 0
setenv r3part 1
if test "${devtype}" = "nvme"; then
    if test -n "${devnum}"; then setenv r3dev ${devnum}; fi
    if test -n "${distro_bootpart}"; then setenv r3part ${distro_bootpart}; fi
fi
setenv r3src ${r3dev}:${r3part}
setenv r3buf 0x09000000
# booti is told this address explicitly, so U-Boot's own fdt_addr_r cannot move it.
setenv malum_addr 0x10080000
# Below XNU's RAM, which starts at 0x02f04000: the kext reads this FDT after XNU is up. Stage 1
# records it only when it ends below 0x02000000 (its scratch area). board_rock3a.py FDT_PA.
setenv malum_fdt 0x1000000
echo R3: Project Malum boot.scr started
# Optional FAT checkpoints in /R3LOG, a directory the Mac tool creates empty before each run. U-Boot
# does not extend the root directory, so a nearly full root made later writes fail; a fresh
# subdirectory has room for every run file. fatwrite is only a diagnostic; the boot continues without it.
setenv r3log no
if load nvme ${r3src} ${r3buf} /R3ID.TXT; then
    if test "${filesize}" = "20"; then
        if fatwrite nvme ${r3src} ${r3buf} /R3LOG/U1START.TXT 20; then setenv r3log yes; fi
    fi
else
    echo R3: BOOT partition not readable
    exit 1
fi
# A logged run is two starts, told apart by marker files on BOOT that the Mac tool clears first.
# Without U4BOOTI this start boots Malum. With it, Malum ran and the watchdog (or a PSCI reset)
# restarted the board: save the RAM areas whatever they hold, then stop. The U-Boot stamp
# (malum-xlate/rock3a_mlog.h) is flushed to DRAM by booti, so U7RAMOK shows DRAM survived.
# XNU's panic region and message buffer go first; a failed write leaves a 32-byte E* marker naming it.
# U-Boot's NVMe driver never sends a Flush, so the SSD may still hold the last writes in its
# volatile cache: wait before cutting power (runs 2-4 lost exactly the last file).
setenv r3chk 0x09100000
if test "${r3log}" = "yes"; then
    if load nvme ${r3src} ${r3chk} /R3LOG/U4BOOTI.TXT; then
        echo R3: restart after Malum, saving the RAM boot log
        fatwrite nvme ${r3src} ${r3buf} /R3LOG/U6REBOOT.TXT 20
        if itest.l *0x1800010 -eq 0x4d4c4f47; then
            if itest.l *0x1800014 -eq 0xb2b3b0b8; then fatwrite nvme ${r3src} ${r3buf} /R3LOG/U7RAMOK.TXT 20; fi
        fi
        fatwrite nvme ${r3src} 0x8300000 /R3LOG/PANIC.BIN 20000 || fatwrite nvme ${r3src} ${r3buf} /R3LOG/E0PANIC.TXT 20
        fatwrite nvme ${r3src} @MSGBUF_PA@ /R3LOG/MSGBUF.BIN @MSGBUF_HEX@ || fatwrite nvme ${r3src} ${r3buf} /R3LOG/E1MSGBUF.TXT 20
        fatwrite nvme ${r3src} @MSGHDR_PA@ /R3LOG/MSGHDR.BIN 2000 || fatwrite nvme ${r3src} ${r3buf} /R3LOG/E2MSGHDR.TXT 20
        fatwrite nvme ${r3src} 0x1800000 /R3LOG/MLOG.BIN 41000 || fatwrite nvme ${r3src} ${r3buf} /R3LOG/E3MLOG.TXT 20
        mw.l 0x1800010 0 2
        echo R3: log saved, the board switches off in 20 seconds
        sleep 20
        poweroff
        # Run 8 drew 5 W after the blue LED went out: record whether poweroff came back.
        echo R3: poweroff unavailable, idling
        fatwrite nvme ${r3src} ${r3buf} /R3LOG/E4POWOFF.TXT 20
        sleep 20
        sleep 86400
        exit 1
    fi
fi
if part uuid nvme ${r3dev}:2 malum_root; then
    echo R3: APFS partition UUID ${malum_root}
else
    echo R3: cannot read partition 2
    exit 1
fi
setenv bootargs root=PARTUUID=${malum_root}
if load nvme ${r3src} ${malum_addr} /@KERNEL_NAME@; then
    if test "${filesize}" != "@KERNEL_HEX@"; then
        echo R3: unexpected kernel size ${filesize}
        exit 1
    fi
    if test "${r3log}" = "yes"; then fatwrite nvme ${r3src} ${r3buf} /R3LOG/U2KERNEL.TXT 20 || setenv r3log no; fi
else
    echo R3: kernel load failed
    exit 1
fi
if load nvme ${r3src} ${malum_fdt} /rk3568-rock-3a.dtb; then
    if test "${filesize}" != "@DTB_HEX@"; then
        echo R3: unexpected DTB size ${filesize}
        exit 1
    fi
    if test "${r3log}" = "yes"; then fatwrite nvme ${r3src} ${malum_fdt} /R3LOG/U3RAM.DTB @DTB_HEX@ || setenv r3log no; fi
else
    echo R3: DTB load failed
    exit 1
fi
setenv fdt_high 0xffffffffffffffff
fdt addr ${malum_fdt} || exit 1
fdt resize 65536 || exit 1
if test "${r3log}" = "yes"; then fatwrite nvme ${r3src} ${r3buf} /R3LOG/U4BOOTI.TXT 20 || setenv r3log no; fi
if test "${r3log}" = "yes"; then
    # Fresh RAM log plus stamp; booti cleans the data cache before stage 1 starts.
    mw.l 0x1800000 0 10400
    mw.l 0x1800010 0x4d4c4f47
    mw.l 0x1800014 0xb2b3b0b8
    # snps,dw-wdt at 0xfe600000: longest timeout, interrupt on the first and reset on the second
    # expiry. Nothing in Malum feeds it, so the board resets about 3 minutes from here (24 MHz).
    mw.l 0xfe600004 0xff
    mw.l 0xfe600000 0x3
    mw.l 0xfe60000c 0x76
    sleep 1
    if itest.l *0xfe600008 -ge 0x7ffff000; then
        fatwrite nvme ${r3src} ${r3buf} /R3LOG/U0WDTOFF.TXT 20
    else
        if itest.l *0xfe600008 -ge 0x7e000000; then
            fatwrite nvme ${r3src} ${r3buf} /R3LOG/U0WDT24.TXT 20
        else
            fatwrite nvme ${r3src} ${r3buf} /R3LOG/U0WDTFST.TXT 20
        fi
    fi
fi
echo R3: entering Project Malum
booti ${malum_addr} - ${malum_fdt}
if test "${r3log}" = "yes"; then fatwrite nvme ${r3src} ${r3buf} /R3LOG/U5RETURN.TXT 20; fi
echo R3: booti returned to the script
exit 1
