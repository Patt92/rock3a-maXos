# Alternative desktop research (deferred final phase)

**Status:** Research only; implementation remains dead last behind Catalina reliability, multicore, Monterey compatibility, graphics and reproducible delivery.

## Candidate findings

### KDE Plasma

KDE publishes some genuine macOS application bundles, including applications such as Kate/KWrite, Krita and Kdenlive. KDE's Craft system can build KDE software for macOS, and the community documentation recommends macOS 12 or newer for that development path. KDE Connect's macOS build page still labels its build workflow experimental. These facts make KDE applications useful candidates for downloaded macOS GUI testing; they do not establish that Plasma Desktop runs as a supported desktop session on macOS.

Plasma is a desktop shell/compositor stack. KDE's own developer material treats Plasma as a Linux desktop build, describes running Plasma sessions through KWin on Wayland/XWayland, and documents a large dependency build. Running an individual Qt/KDE application is therefore a much smaller and different result than running Plasma.

Sources: [KDE macOS applications](https://community.kde.org/Mac), [KDE macOS development](https://community.kde.org/Get_Involved/development/Mac), [KDE Connect macOS build notes](https://community.kde.org/KDEConnect/Build_MacOS), [KDE Plasma build setup](https://develop.kde.org/docs/getting-started/building/kde-builder-setup/), [KDE Plasma build/run instructions](https://develop.kde.org/docs/getting-started/building/kde-builder-compile/).

### AuraDE

AuraDE describes itself as a ChromeOS-style desktop for Arch Linux. Its published system combines the Ash interface with Linux facilities such as pacman, systemd, NetworkManager and PipeWire, and provides a Wayland desktop session with a software-rendering fallback. Its VM guide describes an x86_64 Linux guest with at least 4 GB RAM and a 30 GB disk. This is a Linux distribution/desktop session, not a Darwin desktop port or a macOS-app compatibility layer.

Source: [AuraDE project and VM instructions](https://github.com/Cam396/aurade).

## What this means for the project

Neither candidate can be dropped into the current ravynOS session as a standalone desktop. KDE's macOS application support is relevant to running ordinary GUI apps on the Catalina userspace, but it does not provide Plasma's shell, compositor, display-server bridge or session services. AuraDE's runtime expects a Linux system stack.

The hard part of a second desktop is the shared display and input boundary. Native macOS GUI apps use AppKit/Quartz and the running macOS WindowServer; Wayland or X11 desktops expect their own compositor/server and window protocol. A usable implementation must make both kinds of windows visible and focusable at once, with working keyboard/pointer input. A second boot profile, a theme, an app launcher, or a KDE app bundle alone does not meet that bar.

When the core compatibility work is stable, compare a small Darwin-friendly X11/Wayland windowing stack, a native secondary shell, and any practical compositor bridge against the actual VMware framebuffer/IOGraphics path. Prefer the smallest real desktop session that can share the screen with a native macOS app. Keep the current Catalina desktop recoverable throughout.

## Acceptance gate

In one stock-VMware ravynOS session, start a genuine alternative desktop session and a normal downloaded macOS GUI application such as CotEditor. Demonstrate both on screen at the same time, switch focus between them, type and save in the macOS application, and interact with the alternative desktop. Record exact artifacts and commands. This phase stays last in priority.
