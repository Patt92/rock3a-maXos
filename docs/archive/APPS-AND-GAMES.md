# Downloaded games on Monterey userspace / ravynOS

## Verified 2026-10-27: Freedoom in Chocolate Doom

The unchanged official Chocolate Doom 3.0.0 Intel64 macOS app runs Freedoom Phase2 0.13.0 in the ordinary Monterey desktop on stock VMware Workstation. BC uses the unchanged BA kernel/cache, four CPUs, AVX enabled and software graphics. The original WindowServer137 remained runs1 throughout this app test.

Walking, turning, strafing, firing/ammo changes, opening doors, enemy damage, native menu save/load and loading the same save after the first app process exited and a new process started were observed. This is actual gameplay. The new launcher was also executed successfully and loaded the save. No app or kernel patch was needed for this game.

The initial synthetic arrow input did not visibly move/turn. A normal custom game config provides W/S forward/back, A/D turn, Q/E strafe, Space fire and F use. F2 saves, F3 loads; Escape opens the menu. The VNC helper uses the key name esc. The arrow issue is not diagnosed.

Installed guest launcher: `/Users/ravynlab/Desktop/Launch-Freedoom.command`. Source copy: `tools/Launch-Freedoom-20261027.command`. Run as the desktop user. It sets SDL_RENDER_DRIVER=software and SDL_VIDEODRIVER=cocoa and starts the genuine app with the ordinary config and save directory. Append `-loadgame 0` to load the preserved proof save. Double-click launch through Terminal has not been separately tested; native shell execution of the launcher has.

Save: `/Users/ravynlab/Games/ravynos-doom-saves/doomsav0.dsg`,49958B,user501, title RAVYNOS FIRST GAME, SHA256565760ddae3311c402aa6a49a0b3b9c7a483c81e3e254ddd18af19c03bf68f7f. Save survives both app quit/relaunch and same-VM cold shutdown/start. Native HFS clean unmount/CPUhalt preceded host stop. The cold diagnostic queue remained empty until visible password screen; actual password login, all three save/launcher/executable hashes unchanged, launcher PID485 user501 restores same position/ammo46 and walking retest passes. Cold WS138 runs1/neverexited.

The launcher uses -nosound. At the BC checkpoint, audio, guest Internet, FPS/performance and long gameplay stability were not accepted. Later native Internet validation is recorded below. Quitting shows the game data's ENDOOM text screen and may wait for another key; first PID544 exited before relaunch698, while698 later remained at the end screen. TERM698 did not establish exit; both698 and753 were present at the pre-halt check, then native shutdown terminated remaining processes and cleanly unmounted HFS before CPUhalt.

Official downloads: https://github.com/chocolate-doom/chocolate-doom/releases/tag/chocolate-doom-3.0.0 and https://github.com/freedoom/freedoom/releases/tag/v0.13.0 . Installer/data fixture and native installed file hashes are in logs/doom-game-inputs-20261027-bc.json and logs/doom-game-runtime-20261027-bc.json. Earlier investigated downloads were incompatible: Chocolate2.2.0 i386;3.1.0 arm64;3.1.1-x86 minimum macOS13. All are preserved, none were substituted for the tested3.0.0.

## VLC3.0.24

Native installation, strict signature and main GUI launch pass. Both bundled Mac display outputs request accelerated OpenGL; native direct file playback reports CGL/context/video-output creation failures on the current software-only renderer. No playback success. See logs/vlc-apps-runtime-20261027-bb.json.

## 2026-10-28: Downloading the game inside the guest

BP resolves ordinary hostnames and downloads the official Chocolate Doom3.0.0 DMG directly from GitHub over certificate-verified HTTPS. HTTP200,4384793bytes; the DMG SHAe5f3161a13f05bfe3e87a8bd1c2c09229403b27cbeae5c996421eea31366bf9b matches the preserved original. Native hdiutil verifies/mounts it. A separate copy in /Users/ravynlab/Applications/Chocolate Doom Network.app has the unchanged executable SHA76872094d5db705911143b6fdde74e74b255d146ebdceb07ca9201251ad07394. PID971/UID501 loaded the existing saved game and accepted W movement.

BQ fixes the PEconsole address flag that caused a one-byte framebuffer offset. The same Internet-downloaded app now renders with correct colors and responds to walking and sustained fire (ammo46->44 observed). Native password login and the ordinary desktop work alongside it. Audio remains disabled; hardware acceleration and broad performance/stability are not accepted. TSO requires software segmentation for bulk transmit. Evidence: NETWORKING.md, logs/network-dns-runtime-20261028-bp.json, and network-downloaded-game-correct-{colors,input}-20261028-bq.png. Same-VM BQ clean cold boot also passes: actual password login and the unchanged Internet-downloaded copy PID559/UID501 restore the same saved game with correct colors.
