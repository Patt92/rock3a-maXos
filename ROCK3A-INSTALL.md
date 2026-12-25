# ROCK 3A · Set up a profile and fetch logs

**macOS 27.3.1 (26C91) is the base and the default for new images; 27.3 (26C62) is also validated on the
board; 27.2.1 (26B131) is still supported.** Each
kernel is recognised by its `__TEXT_EXEC` layout (27.3 and 27.3.1 share it and differ by `LC_UUID`); every patch site is stored with the instruction it expects, so a
wrong kernel is refused instead of modified. 27.3.1 and 27.3 are validated on the ROCK (user report,
2026-12-22); the hardware evidence collected so far comes from 27.2.1 (see
[docs/ROCK3A.md](docs/ROCK3A.md#status-2026-12-21)). Profiles and log fetching work independently of the
image build. The complete Mac flow from `git clone` to `dd` is in
[Mac: from git clone to a flashed SSD](#mac-from-git-clone-to-a-flashed-ssd); it has not been run end to end
on a Mac yet. `check` is **not a go-ahead to flash**.

## 1. Create a profile

From the project folder, with Python 3.10 or newer. For the preflight check, put your own
`UniversalMac_27.3.1_26C91_Restore.ipsw` (or the 27.3 or 27.2.1 IPSW) into `downloads/`.
If exactly one IPSW is there, the assistant suggests it on first use. A profile can also be created in
advance.

```bash
./rock3a-image configure
```

Enter keeps the default. An existing profile is only replaced after confirmation. The assistant writes
`config/rock3a-image.json` with mode `0600`; for a second profile use e.g.
`./rock3a-image --config config/lab.local.json configure`. `--config` always goes **before** the
subcommand. Relative paths in a profile are relative to the project.

### Defaults for a fresh setup

[`config/rock3a-image.example.json`](config/rock3a-image.example.json) is the template and also supplies
every value a profile leaves out. It reproduces the configuration that runs on the board today:

| Setting | Default | Behaviour |
|---|---|---|
| `os`, `ipsw` | `27.3.1`, `downloads/UniversalMac_27.3.1_26C91_Restore.ipsw` | `27.3.1` (26C91), `27.3` (26C62) or `27.2.1` (26B131); must match the IPSW. |
| `language` | `de-DE` | System language and region as a language tag (`de-DE`, `en-US`, `fr-FR` …). The image sets `AppleLanguages` and `AppleLocale` in `/Library/Preferences/.GlobalPreferences.plist`, which the login window and every account use. Empty: macOS's default, English. The keyboard layout is not set. |
| `skip_setup` | `true` | Create the admin account in advance and skip Setup Assistant. With `false` there is no account, no password and no auto-login; the account is made in the macOS assistant on first boot (needs a working WindowServer). |
| `account.name`, `account.full_name` | `user`, `User` | Short name (lowercase letter, then lowercase letters, digits or `_`; macOS does not allow `User` as a short name) and the name the login window shows in its list of users. |
| `account.password` | `Test` | **Default first-boot password, documented here, so not a secret: change it after the first login.** `MALUM_PASSWORD` overrides it at the image step. Any other password in a profile requires the profile file to be yours and `chmod 600`; the assistant never stores one. |
| `account.auto_login` | `false` | Leave it off: the password would be recoverable from `/etc/kcpassword` and stays in the build folder. |
| `ssh.enabled`, `ssh.root`, `ssh.authorized_keys` | `true`, `true`, `downloads/authorized_keys` | sshd on, keys installed for **root**. The file is in Git and holds the project's public keys in `authorized_keys` format; options such as `from="192.168.0.0/16",restrict,pty` are kept. Private keys are refused. Off means the installer neither enables nor disables sshd. |
| `graphics.bootfb`, `present`, `mfb` | `true` | Boot framebuffer, IOSurface presentation and the IOMobileFramebuffer WindowServer uses. |
| `graphics.metal` | `true` | Metal device for WindowServer and apps. Installs and trusts the Metal bundle the build finds (see below); the image step does not build it. |
| `graphics.mali` | `true` | Loads the Mali-G52 driver (`rock3a_mali=1`). WindowServer renders on the GPU only while `/private/tmp/malum_mali_on` exists, which is wiped at every boot (`/private/var/db/malum_mali_off` overrides). |
| `graphics.autostart` | `false` | **Experimental.** Renders on the Mali-G52 from every boot: the image gets the LaunchDaemon `local.rock3a.mali-autostart`, which creates `/private/tmp/malum_mali_on` at boot. If WindowServer had already started on the CPU, the daemon restarts it once, but only at the login window. With a logged-in session (auto-login) it stays on the CPU until the next boot. `/private/var/db/malum_mali_off` still wins. Needs `graphics.mali`. |
| `graphics.hdmi_hz` | `50` | 1920x1080 at `60` Hz, or `50` Hz for capture devices that stop there (PiKVM V1–V3 on a Raspberry Pi 4). Both run the same 148.5 MHz pixel clock. |
| `usb.otg_host` | `true` | Puts the OTG USB 3 port in host mode (`rock3a_usb_otg=1`); a PiKVM's keyboard/mouse gadget works there. **This drives 5 V onto the port: never connect it to another computer while this is on.** |
| `power.sleep` | `false` | Idle system, disk and display sleep and Power Nap are off (what `pmset -a sleep 0 disksleep 0 powernap 0 displaysleep 0` writes to `/Library/Preferences/com.apple.PowerManagement.plist`). The port has no suspend/resume path: with macOS's default the board sleeps after one idle minute and does not wake (picture standing, network and USB dead). Display sleep does not switch HDMI off: after ten idle minutes the last frame stays on screen and looks frozen until a key press, which is swallowed. |
| `power.screensaver` | `false` | Screen saver off for every user: a login agent (`local.malum.no-screensaver`) writes `defaults -currentHost write com.apple.screensaver idleTime -int 0`, a per-user, per-host setting the image cannot hold. macOS starts the saver after 20 idle minutes, an Aerial video the board decodes in software behind a black screen. |
| `services.disabled` | 45 labels | launchd labels of background services to switch off: Siri and Apple Intelligence, Photos analysis, Home, Reminders, Calendar, Find My, Screen Time, iCloud sync. Daemons go to launchd's `disabled.plist`, agents to `disabled.501.plist` (the first account); the System volume is untouched. A label a release does not ship is skipped with a note. `[]` keeps them all. On a running system: `launchctl enable user/501/<label>` or `system/<label>`, then reboot. |
| `services.feature_flags_off` | `BluetoothFeatures/SmartRoutingMacOS` | macOS feature flags to turn off, as `Domain/Flag`, written as overrides to `/Library/Preferences/FeatureFlags/Domain/<Domain>.plist`. With Smart Routing on, `audiomxd` at the login window asks a per-user Bluetooth audio agent for the route about 70 times a second (`audiomxd` 70 % and `configd` 40 % of a core); with it off `audiomxd` is not started there. `[]` leaves every flag as macOS ships it. On a running system: delete the file and reboot. |
| `hardware.product_name` | `Radxa ROCK 3A` | Model name in About This Mac and System Information. |
| `hardware.serial_number`, `mlb_serial_number` | `Z6K4Q9M2RJ`, `Z6K4Q9M2RJ0000001` | System serial number (`IOPlatformSerialNumber`) and logic board serial, `A-Z`/`0-9`, at most 31 characters. The defaults are made-up sample values in Apple's format; set your own or empty (no serial number). Use only the numbers of a Mac you own. |
| `hardware.model_number`, `region_info`, `regulatory_model_number` | `VM0001`, `LL/A`, empty | Model number and region (System Information shows them together, e.g. `MGN63` + `D/A`) and the regulatory model (`A1502`). |
| `hardware.ecid` | empty | Chip ID in hex (up to 16 digits). macOS derives the **Hardware UUID** from it by SHA-1, so the UUID of another Mac cannot be copied, only replaced by a new one. Empty keeps the current UUID `D6758264-70B5-5D98-A6A0-27FCC55613F9`; `./rock3a-image check` prints the resulting UUID. A new UUID makes macOS start new per-machine settings and a new local keychain. |
| `verbose`, `graphics.present_test` | `false` | Text console and the three RGB boxes with an arrow are off. |
| `log` | `false` | **Diagnostic boot**, not log fetching: may restart the board through the watchdog and then switch it off. Same kernel and script; only the token file `R3ID.TXT` differs (32 bytes: log; otherwise normal boot). BOOT always needs `R3ID.TXT`: without it the script stops and U-Boot falls back to network boot. |
| `dtb` | `downloads/rk3568-rock-3a.dtb` | The board tree the boot script loads (committed, Armbian 26.11.3). |
| `fetch_logs` | `false` | Only allows **manual SSH fetching** from this computer. No automatic connection. |

The resulting XNU boot arguments are `malum_rock3a=1 rock3a_bootfb=1 rock3a_present=1 rock3a_mfb=1
rock3a_metal=1 rock3a_mali=1 rock3a_hdmi_hz=50 rock3a_usb_otg=1`.

### Metal bundle

The repository carries the bundle that runs on the board in
[`prebuilt/rock3a-metal/`](prebuilt/README.md), including the Mali-G52 path (build mali45). A fresh
clone uses it, and nothing needs to be built. To use your own build, build it before the BOOT and
image steps. This needs the macOS SDK in `build/MacOSX.sdk` and the CPU back end and Mali libraries, see
[docs/ROCK3A.md](docs/ROCK3A.md#cpu-shader-back-end-mfcpu):

```bash
python3 scripts/build-rock3a-metal-bundle.py --out build/rock3a-metal/MalumRock3aMetal.bundle
```

`./rock3a-image` takes the first bundle it finds in `build/rock3a-metal/`, `build/rock3a-metal-mfcpu/`,
`build/rock3a-metal-bundle/` and `prebuilt/rock3a-metal/`, prints which one, and adds its CDHashes to the
BOOT trust cache; WindowServer only loads a trusted bundle. Never re-sign it with `codesign`.

## 2. Check the prerequisites

```bash
./rock3a-image check
```

Checks the profile, IPSW version, local tools and free space. On a Mac you need Apple silicon, the Xcode
Command Line Tools, LLVM with LLD and the macOS APFS tools. Plan for 40 GB of intermediate data plus the
image size, in addition to the IPSW. `48g` is 48 GiB (51.54 GB); plan for an SSD of at least 64 GB with
512-byte logical sectors. The output is a complete raw GPT image (`.img`), not an ISO. `images/boot/` is
**not** a disk image.

BOOT holds `rock-boot.img`, `boot.scr`/`boot.cmd` from the single boot script
[`config/rock3a-boot.cmd`](config/rock3a-boot.cmd), the board DTB `rk3568-rock-3a.dtb`, the token `R3ID.TXT`
(always; 32 bytes with `log`) and, with `log`, an empty `R3LOG/`. The DTB ([provenance](THIRD_PARTY_NOTICES.md#rock-3a-device-tree))
and the public SSH keys are in Git, so a fresh clone needs only the IPSW in `downloads/` (plus the Metal
bundle in `prebuilt/`).
[Board, U-Boot and drivers](docs/ROCK3A.md) · [Template](config/rock3a-image.example.json)

## 3. Build host: a Mac is preferred

The complete flow (kernel/BOOT **and** APFS image) is meant for an Apple silicon Mac with the Xcode Command
Line Tools and Homebrew LLVM. macOS ships `/usr/bin/aea` and `libcompression`; nothing else is needed to
extract the IPSW.

**Linux builds only the kernel/BOOT half.** Open items for Linux builds:

- **liblzfse:** A fresh IPSW extraction on Linux needs `liblzfse` (e.g. package `liblzfse1`) or
  `MALUM_LZFSE_SO` pointing at the library. Without it `check` reports the finding and `extract_ipsw.py`
  stops. Not needed on the Mac.
- **Profile changes in `images/boot`:** the folder is not emptied by a build. Before a `boot` with a
  different `log` setting, empty the folder yourself; TODO: profile-aware clean-up.
- **Mac image:** `image`/`all` (APFS) are macOS only; on Linux only `check`, `configure`, `boot` and
  `logs`.

## Mac: from git clone to a flashed SSD

The whole flow on an Apple silicon Mac. It produces `images/rock3a.img` with the defaults above
(macOS 27.3.1, user `user` / password `Test`, root SSH with the project keys, Metal and the Mali-G52
path, 1080p50, OTG host). Each step uses only the project folder and the target SSD. **27.3 was first built this way on 2026-12-21; 27.3.1 and 27.3 are validated on the ROCK (user report, 2026-12-22).**

**Before you start:**
- An Apple silicon Mac with about 120 GB free: the IPSW (26 GB), 40 GB of intermediate data and the
  48 GiB image.
- An M.2 NVMe SSD of at least 64 GB in a USB enclosure.
- The ROCK 3A already boots U-Boot from SPI ([docs/ROCK3A.md](docs/ROCK3A.md)).

**1. Tools** (once): Xcode Command Line Tools and Homebrew's Python, LLVM and LLD. Homebrew ships LLD
as its own package. Apple's `/usr/bin/python3` is too old (3.9).

```bash
xcode-select --install
```

```bash
brew install python llvm lld
```

**2. Clone:**

```bash
git clone https://git.hoffmann-heimnetz.de/patrick/rock3a-maXos.git
```

```bash
cd rock3a-maXos
```

The clone already contains the boot script, the board DTB, the public SSH keys and the Metal plug-in
with the Mali path ([prebuilt/README.md](prebuilt/README.md)).

**3. IPSW:** put Apple's restore image for macOS 27.3.1 into the project's `downloads/` folder, so that this
file exists:

```text
downloads/UniversalMac_27.3.1_26C91_Restore.ipsw
```

For 27.3 (26C62) or 27.2.1 (26B131), put
`UniversalMac_27.3_26C62_Restore.ipsw` or `UniversalMac_27.2.1_26B131_Restore.ipsw` there instead, and set
`"os"` and that file name as `"ipsw"` in the profile in step 4.

**4. Profile:** take the template unchanged (or run `./rock3a-image configure`):

```bash
cp config/rock3a-image.example.json config/rock3a-image.json
```

**5. Check:**

```bash
./rock3a-image check
```

It must end without `Prüfen:` lines. It confirms the IPSW version, the tools and the free space.

**6. BOOT half** (translated kernel, trust cache with the Metal bundle's CDHashes, boot script, DTB).
Takes a while; no `sudo`:

```bash
./rock3a-image boot
```

The output names the Metal bundle (`prebuilt/rock3a-metal/...` on a fresh clone) and ends with the
file list of `images/boot/`.

**7. Image:** decrypts the macOS volumes, builds the APFS image and installs the account, SSH keys and
Metal bundle. Asks for your Mac password for `sudo`:

```bash
./rock3a-image image
```

If macOS refuses access to the disk image (`Operation not permitted`), give the Terminal app Full
Disk Access in System Settings › Privacy & Security, then run the step again. If it ends with
"First boot needs one single-user pass", note the printed `apfs_grow` lines. To run it again, delete
`images/rock3a.img` first; the build never overwrites it.

**8. Write the SSD.** Connect the SSD and find its disk number. **Pick the right disk: `dd` overwrites it
completely.**

```bash
diskutil list external physical
```

```bash
diskutil unmountDisk /dev/diskN
```

```bash
sudo dd if=images/rock3a.img of=/dev/rdiskN bs=4m
```

`Ctrl-T` shows the progress. Then:

```bash
diskutil eject /dev/diskN
```

**9. First boot:** put the SSD in the ROCK, connect HDMI (1080p50) and power. The login window lists
`User`; select it and enter the password `Test`. Change it after the first login. SSH as root works with the project keys:

```bash
ssh root@rock3a.local
```

With the default `graphics.autostart: false` the Mali path is installed but stays **off after every boot**. WindowServer checks
`/private/tmp/malum_mali_on` once when it starts, and `/private/tmp` is emptied at boot, so a GPU
problem cannot outlast a reboot. To render on the Mali-G52, create the file and restart WindowServer
**at the login window**: the restart ends a logged-in session.

```bash
ssh root@rock3a.local 'touch /private/tmp/malum_mali_on && launchctl kickstart -k system/com.apple.WindowServer'
```


## 4. Fetching logs: two independent ways

**BOOT:** Read existing RAM dumps from an already mounted BOOT volume, preferably read-only. No profile,
SSH, `sudo` or earlier Mac package needed. A local dump folder works instead of the volume as well.

```bash
./rock3a-image logs --boot /Volumes/BOOT
```

Reads `PANIC.BIN`, `MLOG.BIN` and the pair `MSGHDR.BIN` / `MSGBUF.BIN` from `R3LOG/` or directly from the
given folder. The kernel buffer needs the matching `MLOGLAYOUT.JSON` there or in the BOOT root. Fetching
removes no markers and does **not** prepare a new diagnostic run.

**SSH:** Turn on `fetch_logs` in the profile. The board must already be reachable and its host key known
locally. Replace the private example IP with your board's address.

```bash
./rock3a-image logs --ssh 192.168.1.50
```

The user is `root` when the profile installs the keys for root (the default), otherwise `account.name`;
with `skip_setup: false` and no root key, give the real user name with `--user`. Add
`--identity`, `--known-hosts` and `--host-alias` as needed. OpenSSH uses no per-user SSH configuration
and never asks for passwords interactively; unlock protected keys in the local agent first. SSH fetching
reads only the last 1 MiB at most of each available graphics log under `/private/tmp/`, no RAM dumps.

Each successful fetch creates its own private folder in `logs/`. The data stays local; check it for
personal content before sharing. If no files are found or the fetch fails, you get an error message instead
of an empty result folder.

## macOS 27.3 (26C62)

Profile, translator, EL1 shim, driver injection, packer and BOOT files support 27.3:

- **Detection:** the build is identified from `__TEXT_EXEC` (0xFB0000/0x28F8000). The tools read their
  addresses from [kernel_builds.py](malum-xlate/kernel_builds.py) and check the expected instruction
  before patching.
- **EL1 shim and EL2 stub:** the XNU addresses they call or read (`phystokv`, `rtclock_intr`,
  `gInterruptController`, kernel entry, SMP hand-off data) come from `kernel_builds.py` per build and are
  checked against the kernel. Until 2026-12-21 they were fixed to 26B131, so a 27.3 BOOT entered the
  kernel at the wrong address.
- **Kernel patches:** the same integrity and bring-up patches as 26B131: corecrypto FIPS HMAC (3 sites),
  FairPlayIOKit::start, SIP/CSR, APFS, AppleImage4, AppleKeyStore/xART, GICv2/GICv3 and the driver hook.
- **Host result:** 539,372 instructions translated, FIPS=3, FairPlay=1; BOOT image 78.87 MiB from 10 trust
  caches (19,941 entries). The drivers live in free FairPlay cipher space: RO `0x8d29000`, RX
  `0x8db5b90`, RW `0xad8e270`.
- **FIPS self-test (deliberate):** as for 26B131, the image builder replaces `/usr/libexec/cc_fips_test`
  with `/usr/bin/true` and keeps the original as `cc_fips_test.orig`. This is part of the port, not a
  limitation: the self-test checks the code bytes Malum changed, and launchd would restart after it fails.
- **On the ROCK:** boots to the login window on HDMI with the Metal bundle (2026-12-21); validated on
  the board (user report, 2026-12-22). Adding a further release: [docs/NEW-MACOS-RELEASE.md](docs/NEW-MACOS-RELEASE.md).
- **Mac image:** `build_nvme_image.py --build 26C62` uses the 27.3 image files. Plaintext pins for the
  decrypted images are still missing; the AEA files are verified through the manifest and `/usr/bin/aea`,
  and the result is logged and stamped.

Details: [docs/ROCK3A.md](docs/ROCK3A.md#macos-273-26c62).

## macOS 27.3.1 (26C91)

27.3.1 ships the 27.3 kernel: same XNU (`xnu-13432.61.2`, same build stamp) and the same code and data at
every patch site. The kernelcache differs only in `LC_UUID` and in kext signature hashes inside
`__PRELINK_INFO`, so the 26C91 entry in [kernel_builds.py](malum-xlate/kernel_builds.py) reuses every 26C62
site and the tools tell the two apart by `LC_UUID`. The boot logo is byte-identical. The userland (OS,
SystemOS and AppOS images `141-78788-090`, `141-78703-092`, `141-78526-093`) is new.

- **Host result:** BOOT for 26C91 built on Linux (2026-12-22): 539,372 instructions translated, FIPS=3,
  FairPlay=1, shim, driver suite and EL2 for 26C91; token `ROCK3A-MALUM-26C91-BOOT-V2-LOG\n\n`.
- **On the ROCK:** validated on the board and the new base (user report, 2026-12-22). No board log of
  that run is in the project yet; release checklist: [docs/NEW-MACOS-RELEASE.md](docs/NEW-MACOS-RELEASE.md).
- **Still missing:** plaintext pins for the decrypted images. Use `os: "27.3.1"` (the template default) and
  `build_nvme_image.py --build 26C91`.
