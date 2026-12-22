/* ROCK 3A boot log in RAM (no UART needed). Shared by malum_el2.c and, by value, board_rock3a.py
 * (tests/test_rock3a.py keeps both in sync).
 *
 * The boot script clears MLOG_PA..+MLOG_SIZE and writes the U-Boot stamp before booti. Stage 1,
 * EL2 and the kext (through HVC MLOG_HVC_TEXT) append text to one ring per CPU. After a watchdog
 * or PSCI reset the next boot script saves the area to the FAT partition as MLOG.BIN.
 * The area is below the EL2 scratch page and outside XNU's managed RAM (PHYS_BASE..FB_PA) and the
 * RAM U-Boot writes on restart (board_rock3a.py UBOOT_RESET_RAM).
 * EL2 runs with its MMU off, so every store reaches DRAM; dc civac only guards against a cached
 * alias. Rings are per CPU because exclusives are not usable on Device memory.
 */
#ifndef ROCK3A_MLOG_H
#define ROCK3A_MLOG_H

#define MLOG_PA 0x01800000ULL
#define MLOG_SIZE 0x41000ULL
#define MLOG_MAGIC 0x31524448474f4c4dULL /* "MLOGHDR1", written by stage 1 */
#define MLOG_UBOOT_STAMP_OFF 0x10u /* two u32 written by U-Boot when it arms log and watchdog */
#define MLOG_UBOOT_STAMP_LO 0x4d4c4f47u
#define MLOG_UBOOT_STAMP_HI 0xb2b3b0b8u
#define MLOG_CPU_OFF 0x40u
#define MLOG_CPU_STRIDE 0x40u
/* Per-CPU header: +0x00 u32 bytes written, +0x04 u32 EL2 sync traps, +0x08 u64 CNTPCT of the last
 * trap, +0x10 u64 last ESR_EL2, +0x18 u64 last ELR_EL2, +0x20 u32 "inside a line" flag,
 * +0x24 u32 kext text calls, +0x28 u64 last FAR_EL2. */
#define MLOG_RING_OFF 0x1000u
#define MLOG_RING_SIZE 0x10000u
#define MLOG_CPUS 4u
/* Start of the range EL2 cleans to DRAM before a logged PSCI reset: the kernelcache (KC_PA), which
 * holds XNU's static msgbuf, up to the boot_args page. */
#define MLOG_XNU_CLEAN_PA 0x03004000ULL
#define MLOG_HVC_TEXT 0x77770009ULL /* x1..x3: up to 24 text bytes, NUL ends early */

#endif
