# Radxa ROCK 3A (RK3568)

Run the Apple silicon build of macOS on a Radxa ROCK 3A (4 GB). XNU and userspace run on the four
Cortex-A55 cores; our drivers handle the RK3568. Metal has two back ends: a CPU shader back end for every
process (`malum-metal/rock3a/cpu/`) and an optional Mali-G52 render path for WindowServer
(`malum-metal/rock3a/mali/`, kernel driver in `malum-kext/rock3a/gpu_mali_*`).

![System Settings, General, About on the board: Radxa ROCK 3A, Rockchip RK3568, 3.70 GB, macOS 27.3.1](docs/assets/rock3a-macos27-about.png)

| macOS | Build | Role |
|---|---|---|
| 27.3.1 | 26C91 | Base, default for new images; validated on the board (2026-12-22); still runs 27.3's XNU (same build, only LC_UUID and kext hashes differ) |
| 27.3 | 26C62 | Supported |
| 27.2.1 | 26B131 | Supported |

Supported releases have been validated on the board; the base is the release the current work is checked on.

[Setup, image build and logs](ROCK3A-INSTALL.md) · `./rock3a-image configure` → `./rock3a-image check`.
Build on an Apple-silicon Mac; Linux builds the kernel/BOOT half only (needs liblzfse for a fresh IPSW).
The Mac flow from `git clone` to `dd` is documented but has not been run end to end yet. Board details,
limits and evidence: [docs/ROCK3A.md](docs/ROCK3A.md).

## Layout

| Path | Contents |
|---|---|
| `rock3a-image` | Profile wizard (`configure`), preflight (`check`), log import (`logs`), BOOT and image build (`boot`, `image`, `all`) |
| `malum-xlate/` | Kernelcache translation, EL0/EL1 shim, packer, TrustCache, APFS image builder |
| `malum-kext/` | Shared kernel drivers; board code, including the Mali-G52 driver, in [malum-kext/rock3a/](malum-kext/rock3a/) |
| `malum-metal/rock3a/` | Metal plug-in: CPU shader back end (`mfcpu`) and Mali-G52 render path (`mfmali`) |
| `malum-air2v3d/` | AIR → NIR for both back ends: `mfcpu` interprets the NIR, Mesa's Bifrost compiler builds it for the Mali |
| `prebuilt/` | The [Metal plug-in that runs on the board](prebuilt/README.md), so a clone needs no Darwin LLVM/Mesa build |
| `downloads/`, `images/`, `logs/` | Your inputs (IPSW, DTB, keys), built images, logs — contents stay out of Git |
| `old/` | [Pi drivers](old/malum-kext/), [boot profiles](old/config/), [UART experiments](old/docs/BOOT_PROFILE.md), [VideoCore tests](old/tests/pi/) and [Debian 13 NVMe diagnostics](old/linux-rock3a/README.md); regression checks still compile the Pi drivers |

Host checks: `bash scripts/check-rock3a.sh` (no Apple files, no board, no sudo).

## Status

On the board (first verified on macOS 27.2.1, see the [status table](docs/ROCK3A.md#status-2026-12-21)): boot from NVMe,
Ethernet with SSH, HDMI 1080p at 60 Hz or 50 Hz (`rock3a_hdmi_hz=50`, for a PiKVM V3), USB keyboard and
mouse on both USB 3 ports (the OTG port with `rock3a_usb_otg=1`), the boot logo, the login window with its
wallpaper, login, and the CPU/GPU temperature sensors (read-only, no over-temperature shutdown). Not working or
not checked: HDMI hotplug/EDID, USB SuperSpeed,
the black USB 2.0 ports, Wi-Fi, Bluetooth, audio, a fresh installation from a built image.

### Mali-G52 GPU (experimental, optional)

Design, status and tools: [docs/GPU.md](docs/GPU.md).

- Kernel driver behind `rock3a_mali=1` (profile `graphics.mali`): power-up, GPU MMU with an address space
  per process, job submission and import of process memory.
- The plug-in compiles Apple's own Metal shaders (AIR → NIR → Mesa's Bifrost compiler) and runs render
  passes as vertex, tiler and fragment jobs. QuartzCore's largest shader comes precompiled from a shader
  cache in the bundle.
- On the board (bundle mali45, macOS 27.3/27.3.1): login window and session drawn on the GPU; an idle
  session uses 12 % of one core instead of 114 % with the CPU renderer.
- Passes the GPU cannot take (MSAA, depth, several colour targets) are drawn on the CPU, each logged with
  its reason in `/private/tmp/malum-rock3a-cpu.log`.
- Off after every boot unless `/private/tmp/malum_mali_on` exists or the profile sets `graphics.autostart`
  (experimental). `/private/var/db/malum_mali_off` overrides both.

## Security

Experimental: the storage driver can write, and root SSH is enabled by default. See
[SECURITY.md](SECURITY.md) and the warning in [docs/ROCK3A.md](docs/ROCK3A.md).

## Thanks

Thanks to cam396 for the original Project Malum, the Raspberry Pi 5 port this ROCK 3A port is based on
([MIT license](LICENSE)). Other third-party code and its licences: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
