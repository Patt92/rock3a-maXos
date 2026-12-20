# Run the installed Catalina desktop in the existing workspace

Verified on 2026-10-19. This is an existing-workspace runbook, not a clean-machine installation recipe. Source-built ravynOS Darwin19.6 runs genuine Catalina10.15.7(19H15) userspace in stock VMware Workstation Pro26.0 build25388281. No unlocker or VMware executable patch. See DESKTOP.md and SYSTEM-REPORT.md for functional evidence and limitations. Earlier Recovery/diagnostic instructions are retained in RUN-GUI-HISTORY.md and do not describe the active profile.

## Current VM and disks

VMX: `C:\Users\Whoever\Documents\ravynOS\vmware\apple-services\apple-services.vmx`.

- Generic `other-64`, EFI, SATA,4GiB,2configuredvCPU(only1currentlyexposed), SVGA/GOP1024x768. Network, sound, USB and3D disabled. `smc.present="FALSE"`; actual Lilu/VirtualSMC are in the guest cache. `rtc.diffFromUTC="0"`.
- SATA0:0: `services-catalina-rtc.vmdk`, source-kernel/RTC EFI image. SHA256 `cd08add865c1238999d96fc387b533b07e7875b00bc2f8138f016d90f5f4e4dc`.
- SATA0:1: `catalina-services.vmdk`, preserved Apple Recovery19H2.
- SATA0:2: `vlc-test-payload.vmdk`,384MiB read-only-in-guest transfer disk for current VLC test. Previous diagnostics transfer disk is preserved; VMX backup `.pre-vlc-payload`.
- SATA0:3: `catalina-full-root.vmdk`, populated64GiB Catalina19H15 HFS root. **The Linux namesake is the original blank disk and must never overwrite this populated Windows disk.**
- SATA0:4: `catalina-core-payload.vmdk`, original Apple Core archive transport.

Inspect actual VMX before acting: later experiments may switch profiles. Never attach a writable root to two running VMs. Preserve the unrelated AuraDE VM and other projects.

## Start and log in

From PowerShell, inspect current VM state first:

```powershell
& 'C:\Program Files\VMware\VMware Workstation\vmrun.exe' list
```

Reuse the project VM if running. Only if off:

```powershell
& 'C:\Program Files\VMware\VMware Workstation\vmrun.exe' start 'C:\Users\Whoever\Documents\ravynOS\vmware\apple-services\apple-services.vmx' nogui
```

Use the VMware console or project VNC localhost5926. Normal loginwindow authenticates the local ravynlab account(UID501). Credentials are local in `build/lab-account.json`; do not paste them into logs or shared reports. `tools/login-lab-account.py` submits them through normal VNC keyboard input when the password screen is visible.

A serial shell may become ready before the desktop. A capture timeout is not proof the VM stopped or hung. Inspect process/window state before restarting.

## Serial and GUI evidence

COM1 named pipe: `\\.\pipe\ravynos-services`. Use **one reader only**. `tools/serial_console.py` takes a JSON array via `--commands-file`, `--attach --prompt '# '`. Read-only queries after startup support `--rx-drain --char-delay .002`; during boot chatter use conservative `--rx-quiet .03 --char-delay .02`.

Launch normal user apps from the guest serial shell through the actual user bootstrap:

```sh
/bin/launchctl asuser 501 /usr/bin/sudo -u ravynlab /usr/bin/open -a Terminal
```

Use background commands with log/status files for uncertain operations. For VNC automation, `tools/vnc_action.py` retains explicit actions and screenshots. `super` means Command; punctuation sometimes requires explicit Shift. Move the pointer before clicking, allow focus/render settling, and inspect the resulting screen before typing.

## Shutdown, reboot, and profile changes

Native `/sbin/reboot` is verified to flush/unmount HFS, return through firmware/loader/kernel, and reach normal password login. Automatic UTC initialization passes cold and warm boots within2seconds of bracketed host measurements. Never manually set time when validating the RTC.

For a profile/disk change, issue `/bin/sync` then `/sbin/halt` through serial and collect asynchronous output with `--linger 25`. Require actual `hfs: unmount initiated`, `done`, and `CPU halted` evidence before using vmrun to stop the exact project VM. Back up the VMX, change only the intended disk, and start that VM. Preserve all populated data disks. A timeout alone does not authorize treating the guest as halted.

## Build and remaining delivery work

DESKTOP.md documents rebuilding with already staged prerequisites; use the split ACPI platform build and genuine Apple IOACPIFamily1.4. Current runtime/cache identity is in `logs/services-catalina-rtc-runtime.json`. Do not assume the newest build/obj kernel matches the preserved current cache; optional diagnostic builds also exist.

Finder/Dock, CotEditor save/quit/reopen/edit, Chess moves, software OpenGL and2DGrapher have evidence. Grapher3D is black; hardware acceleration, SMP beyond1CPU, identity presentation, HID activity semantics and broader app coverage still need work. VLC3.0.24 installs and opens, but video playback fails accelerated OpenGL context creation; software decoding did not fix output. See VLC-TEST.md. Clean-machine packaging, Monterey ABI investigation and the final concurrent alternative desktop phase remain unfinished.
