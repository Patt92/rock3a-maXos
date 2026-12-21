# Project Malum – Radxa ROCK 3A (RK3568)

Run the Apple silicon build of macOS 27.2.1 on a Radxa ROCK 3A. XNU and userspace run on the
four Cortex-A55 cores; our drivers handle the RK3568, and Metal runs on the CPU shader back end
(`malum-metal/rock3a/cpu/`). No Mali-G52 driver.

[Profil und Logs (Deutsch)](ROCK3A-INSTALL.md) · `./rock3a-image configure` → `./rock3a-image check`.
Build on an Apple-silicon Mac; Linux builds the kernel/BOOT half only (needs liblzfse for a fresh IPSW).
The Mac disk-image workflow is not ready for flashing. Board details, limits and evidence:
[docs/ROCK3A.md](docs/ROCK3A.md).

## Layout

| Path | Contents |
|---|---|
| `rock3a-image` | Profile wizard (`configure`), preflight (`check`), log import (`logs`), experimental build commands |
| `malum-xlate/` | Kernelcache translation, EL0/EL1 shim, packer, TrustCache, APFS image builder |
| `malum-kext/` | Shared kernel drivers; board code in [malum-kext/rock3a/](malum-kext/rock3a/) |
| `malum-metal/rock3a/` | Metal plug-in and the CPU shader back end (`mfcpu`) |
| `malum-air2v3d/` | AIR → NIR; `mfcpu` interprets the NIR |
| `downloads/`, `images/`, `logs/` | Your inputs (IPSW, DTB, keys), built images, logs — contents stay out of Git |
| `old/` | [Pi drivers](old/malum-kext/), [boot profiles](old/config/), [UART experiments](old/docs/BOOT_PROFILE.md), [VideoCore tests](old/tests/pi/) and [Debian 13 NVMe diagnostics](old/linux-rock3a/README.md); regression checks still compile the Pi drivers |

Host checks: `bash scripts/check-rock3a.sh` (no Apple files, no board, no sudo).

## Status

The [board notes](docs/ROCK3A.md) record NVMe root, Ethernet, USB keyboard/mouse, HDMI,
the boot logo and CPU-rendered WindowServer passes on a manually configured 26B131 installation.
That is not a test of a fresh installation or a successful login. macOS 27.3 (26C62) builds
through the same host tools up to the BOOT files; it has not been started on the board.
