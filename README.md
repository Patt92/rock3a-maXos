# Project Malum – Radxa ROCK 3A (RK3568)

Run the Apple silicon build of macOS 27.2.1 on a Radxa ROCK 3A. XNU and userspace run on the
four Cortex-A55 cores; our drivers handle the RK3568, and Metal runs on the CPU shader back end
(`malum-metal/rock3a/cpu/`). No Mali-G52 driver.

Quick start: [ROCK3A-INSTALL.md](ROCK3A-INSTALL.md). Board details, limits and evidence:
[docs/ROCK3A.md](docs/ROCK3A.md).

Build on an Apple-silicon Mac; Linux builds the kernel/BOOT half only (needs liblzfse for a fresh IPSW).

## Layout

| Path | Contents |
|---|---|
| `rock3a-image` | One entry point: `check`, `boot`, `image`, `all` (config in `config/rock3a-image.example.json`) |
| `malum-xlate/` | Kernelcache translation, EL0/EL1 shim, packer, TrustCache, APFS image builder |
| `malum-kext/` | Shared kernel drivers; board code in [malum-kext/rock3a/](malum-kext/rock3a/) |
| `malum-metal/rock3a/` | Metal plug-in and the CPU shader back end (`mfcpu`) |
| `malum-air2v3d/` | AIR → NIR; `mfcpu` interprets the NIR |
| `downloads/`, `images/`, `logs/` | Your inputs (IPSW, DTB, keys), built images, logs — contents stay out of Git |
| `old/` | The original Raspberry Pi 5 port and research, kept for reference, not built |

Host checks: `bash scripts/check-rock3a.sh` (no Apple files, no board, no sudo).

## Status

Verified on the board (26B131): NVMe root, Ethernet, USB keyboard/mouse, HDMI boot framebuffer,
loginwindow with a working password field, Metal device discovery, CPU renderer probe with
pixel-exact results. Not yet: a permanent WindowServer with the CPU renderer, the boot logo on
HDMI, macOS 27.3. See [docs/ROCK3A.md](docs/ROCK3A.md).
