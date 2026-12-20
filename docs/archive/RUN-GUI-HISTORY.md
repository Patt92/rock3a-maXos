# Interactive Apple recovery GUI on ravynOS in stock VMware

Verified on this workspace, 2026-10-19. Installed Catalina Finder/Dock and downloaded CotEditor save/reopen/edit now pass functional checks; see [DESKTOP.md](DESKTOP.md). The instructions below retain the earlier Recovery GUI baseline. Native shutdown/unmount and a host-controlled cold restart now have evidence; native guest reboot/reset and automatic UTC initialization now also pass.

## Experiment and rescue profiles

The active VMX is currently testing the installed Catalina root with `services-catalina-rtc.vmdk` (verified desktop/RTC profile without diagnostic bootargs; VMX rtc.diffFromUTC="0"); this is NOT the verified recovery GUI profile below. Saved `apple-services.vmx.pre-fullroot-boot` preserves the recovery configuration. Restore or edit a VMX only while the exact experiment VM is off and after guest jobs finish/sync. Never attach these writable disks to two running VMs.

## Preserved verified recovery profile

- Windows VM: `C:\Users\Whoever\Documents\ravynOS\vmware\apple-services\apple-services.vmx`
- VMware Workstation Pro26.0 build25388281, generic `other-64` EFI/SATA/SVGA guest, no3D, no unlocker or VMware executable patch.
- First disk: `services-apple-rootmount.vmdk`; second disk: disposable real Catalina19H2 recovery root `catalina-services.vmdk`. Additional disks hold the read-only app payload, separate64GiB full-system target, and original CoreCPIO transport. The separate installed target has now booted to genuine launchd/serial CLI; full desktop is still pending.
- Source Darwin19.6 kernel, split source IOGraphicsFamily576.1/GOP, corrected ACPI interrupt-controller lookup, actual PS2 keyboard/mouse with optional detected VMware absolute-pointer protocol, restored native HID queue/pointer delivery.
- Actual Apple corecrypto/CoreTrust/AMFI/Sandbox/AppleMatch/Quarantine policies; actual IOSurface/GPUWrangler/GraphicsDeviceControl and disk-image drivers. Published binary hashes in `logs/apple-*-kexts.json`.
- VNC localhost5926; serial `\\.\pipe\ravynos-services`.

## Start and inspect

Inspect `vmrun list` first and reuse the running experimental VM. Do not open the stable CLI VM at the same time with the same writable root disk. From PowerShell, start only if off:

```powershell
& 'C:\Program Files\VMware\VMware Workstation\vmrun.exe' start 'C:\Users\Whoever\Documents\ravynOS\vmware\apple-services\apple-services.vmx' nogui
```

Open the VMware console or use the project VNC endpoint. Recovery GUI startup currently takes around90seconds; a serial shell prompt precedes WindowServer/app readiness. Observe processes rather than restarting on a short capture timeout.

The recovery installer can display an installation-failed dialog because its full installation sources/network are absent. Its Utilities menu launches Terminal. Do not click Restart or Shut Down during other tests. Terminal also launches directly from the normal serial shell:

```sh
/System/Applications/Utilities/Terminal.app/Contents/MacOS/Terminal >/tmp/terminal.log 2>&1 &
```

## Input evidence

- `apple-quarantine-terminal-input.png`: actual mouse focus and typed `echo gui-input-ok`/visible result.
- `apple-quarantine-terminal-menu.png`: View menu opened by pointer.
- `apple-quarantine-terminal-drag.png`: actual titlebar drag to a different position.
- `apple-gui-input-proof2.log`: independent serial read of a file created by a GUI-typed command.
- `apple-terminal-relaunch.log`: old Terminal337 exits after menu Quit; replacement357 executes.
- `apple-terminal-relaunch-verified.png`: recovery Utilities->Terminal reopens usable window and typed command returns expected text.
- `apple-terminal-command-shortcut.png`: Command-N opens a second native Terminal window.

For vncdotool, `super` maps the PC Windows key to macOS Command. `meta` is a different VNC keysym and does not substitute for Command. Its `type` command does not add Shift for all punctuation: use explicit chords such as `key shift-.` for greater-than. Genuine keyboard modifier operation is verified with `super-n`.

For serial sessions always use `--rx-quiet .03`, `--char-delay .02`, `--prompt '# '` and a JSON commands file for complex quoting. One reader per named pipe. Keep the normal launchd-managed shell; do not reintroduce the old early rc background shell.

## Build the current GUI cache in the existing Linux workspace

This assumes the verified SDK/toolchain, original KPI interfaces and authenticated Apple kext staging described in NOTES.md already exist; this is not a clean-machine installation recipe yet.

```sh
cd /mnt/build/ravynOS
bash tools/build-kext.sh AppleFileSystemDriver
bash tools/build-kext.sh IOACPIFamily
bash tools/build-kext.sh IOGraphics family
bash tools/build-kext.sh IOGraphics gop
bash tools/build-kext.sh IOHIDFamily
bash tools/build-kext.sh ApplePS2Controller
python3 tools/prelink-drivers.py --kernel build/obj/Kernel/xnu/RELEASE_X86_64/kernel.unstripped --apple-diskimages --apple-graphics --apple-quarantine --cache-name kernelcache-custom-gui
```

The verified current cache `kernelcache-source-apple-rootuuid-fat` is27527851bytes, SHA256 `53cc533146a1365d2237a0fdcf05de34cbf8ca8e49deef8e6f81a09a8d37d3cd`. Root is selected with `rd=uuid boot-uuid=F389B532-0677-366E-A301-36ADB8EF8A79`, derived from the actual recovery HFS header. AppleFileSystemDriver now probes whole raw HFS media without inventing partition hints. Kernel logs confirm recovery mounted as disk3 with all extra disks attached. Use `tools/hfs-volume-uuid.py` on offline disk images; disk numbers are not stable.

Build a separate boot image from the preserved raw EFI disk, replace its `/ravynOS/kernelcache` through mtools at offset1048576, convert locally on the Linux build drive with `qemu-img convert -m1`, require successful completion and `qemu-img check`, then copy to Windows. Never overwrite an active disk or switch the VM before conversion/copy completes. Sync the guest, stop only the exact project VM, back up its VMX and change only the first-disk filename.

## Pending

Broader input and app coverage, clean-machine packaging, Monterey compatibility, and the final alternate-desktop phase. CotEditor4.0.9 and installed Finder/Dock now have functional evidence in DESKTOP.md. Basic click tracking currently uses fixed thresholds; tablet/multiple-pointer semantics are not complete. EFI virtual runtime mapping/calls and actual SMBIOS platform UUID publication are now verified. Genuine NVRAM controller registration, hibernation and automatic guest clock initialization remain unfinished. The guest date was explicitly corrected to host UTC for downloaded-app validation; automatic clock initialization is not established.

## Installed-system GUI milestone

The active experimental first disk is services-catalina-keystore.vmdk, booting source Darwin19.6 against the populated Catalina19H15 root. Actual EndpointSecurity, AppleSMC/DSMOS and pinned Acidanthera Lilu/VirtualSMC are included. Boot arguments disable hibernation key dumping with vsmchbkp=0 because AppleRTC is absent; hibernation is not supported. Kernelcache SHA256 ec4762cbd71174de4fee6d108b839d3bbceeb8824023863de5d0f49e7f838c76.

This profile requires the split ACPI build (`bash tools/build-kext.sh IOACPIFamily platform`) and genuine staged Apple IOACPIFamily1.4. Prelink with --apple-diskimages --apple-graphics --apple-quarantine --apple-endpointsecurity --apple-smc --apple-acpi. Pair the new EFI runtime loader with the matching kernel's VM/pmap changes; do not replace only the loader on an old recovery profile.

Runtime evidence: real platform UUID releases directory/preferences waits; real kextd authentication completes and root IOKit busy reaches0. Setup Assistant PID728 rendered and accepted United States keyboard selection and mouse navigation through languages, offline networking, privacy and migration. Earlier keychain-create wait cleared naturally. Screenshots/logs apple-setup-*, apple-platform-uuid-* and apple-kextd-progress-check.log. This is interactive setup, not a completed Finder/Dock session.

Current unresolved input regression: after reaching migration, pointer motion/clicks and keyboard navigation no longer affect visible UI. Setup Assistant, WindowServer and hidd samples show idle event loops. IOHID kernel queue head/tail advance and drain for subsequent key events; pointer test did not visibly move the cursor. HIDIdleTime continues increasing despite input. Native pmset showed10minute sleep/display defaults; a temporary one-hour caffeinate assertion PID1011 is live, but did not restore visible response. Sleep/wake and event forwarding are hypotheses requiring further evidence, not established causes. No account has been created and .AppleSetupDone has not been fabricated.

`tools/vnc_action.py` takes explicit JSON actions and saves screenshot plus action JSON. Allowed methods are keyPress, mouseMove, mousePress, mouseDown, mouseUp, pause; key names are lowercase (enter, tab, super). Every new connection should move before clicking; allow input/render settling and inspect the next screenshot. Keep one serial reader at a time. Read-only serial probes can use --char-delay .002 --rx-drain; use conservative quiet pacing during boot chatter.

Current keystore profile adds --apple-keystore after tools/extract-keystore-closure.py stages unchanged dependencies against the prior profile command file. Its cache SHA256 is 1cac601515cdc8a7013f40cfb16ee247cab8a12d69853d751c68a84c1e762748. Runtime validation is pending; previous UUID/HID profiles are preserved.


## Follow-up: RTC and native reboot verified

The current profile is services-catalina-rtc.vmdk, with rtc.diffFromUTC="0" in the VMX. The platform expert now forwards calendar reads/writes to the actual published IORTC driver; it previously inherited a zero-returning time getter. Automatic RTC reads and calendar initialization now pass on cold boot and native /sbin/reboot, both within2seconds of a bracketed host UTC measurement, without manually setting guest time. Native reboot logged HFS unmount/flush completion and returned through firmware/loader/kernel/root mount to normal password login and desktop. Setter forwarding is implemented/compiled but not separately write-tested. Exact hashes/evidence are in logs/services-catalina-rtc-runtime.json. The original software-graphics/SMP/model findings above remain unchanged.