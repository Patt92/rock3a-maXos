/* ROCK 3A physical layout for the EL2 stub, by value from board_rock3a.py (tests/test_rock3a.py keeps
 * both in sync). The Pi 5 kernel-side layout moved down by 1 GiB with the same VIRT_BASE, so kernel VAs
 * are unchanged and XNU manages ROCK3A_PHYS_BASE..ROCK3A_FB_PA. Plain literals: malum_el2.S includes it. */
#ifndef ROCK3A_LAYOUT_H
#define ROCK3A_LAYOUT_H

#define ROCK3A_EL2_STACK_TOP 0x0207f000 /* CPU n: top - n * 16 KiB; the stub itself is at 0x02080000 */
#define ROCK3A_PHYS_BASE 0x02f04000
#define ROCK3A_KC_PA 0x03004000
#define ROCK3A_BOOT_ARGS_PA 0x08280000
#define ROCK3A_RAMDISK_PA 0x08400000
#define ROCK3A_FB_PA 0xef800000

#endif
