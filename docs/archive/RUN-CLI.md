# Verified CLI milestone — stock VMware Workstation

This runs ravynOS's Darwin 19.6 kernel and real Catalina 10.15.7/19H2 userspace. Official downloaded jq 1.6 and ripgrep 13.0.0 execute unchanged. It is a serial-console prototype, not a complete macOS desktop or a Waydroid-style container.

## Existing Windows baseline

VM: `C:\Users\Whoever\Documents\ravynOS\vmware\ravynos.vmx`.

This VM uses generic other-64, EFI, SATA and VMware SVGA. No unlocker or VMware executable patches were used. Root disk is ravynos-sata.vmdk; Apple userspace is catalina-19H2.vmdk; app payload is apps-payload.vmdk. The original Apple download and demo image remain untouched.

Start it in PowerShell:

```powershell
& 'C:\Program Files\VMware\VMware Workstation\vmrun.exe' -T ws start 'C:\Users\Whoever\Documents\ravynOS\vmware\ravynos.vmx' nogui
```

Then run commands through its COM1 named pipe:

```powershell
& C:\Python314\python.exe C:\Users\Whoever\Documents\ravynOS\tools\serial_console.py --log C:\Users\Whoever\Documents\ravynOS\logs\cli-session.log '/sbin/mount_hfs -o rdonly /dev/disk1 /Volumes' 'chroot /Volumes /usr/bin/sw_vers' 'chroot /Volumes /tmp/jq --version' 'chroot /Volumes /tmp/rg --version'
```

Use `--attach` when connecting after the shell prompt has already appeared. The wrapper accepts multiple commands or `--commands-file` with a JSON array. Expected versions are 10.15.7/19H2, jq-1.6, ripgrep 13.0.0. It captures raw serial output in the supplied log. It does not depend on VMware Tools. VNC keyboard input remains unresolved; serial=3 intentionally sends the console to COM1.

The application files above were copied exactly into this disposable Apple VMDK during validation. Rebuilding from pristine recovery requires repeating transfer: see NOTES.md and vmware-app-transfer.log. Their original downloads remain under Linux downloads/ and build/test-apps/rg13/.

For a guest reboot, mount devfs inside the Apple root, then run Apple sync and reboot:

```text
chroot /Volumes /sbin/mount -t devfs devfs /dev
chroot /Volumes /bin/sync
chroot /Volumes /sbin/reboot -q
```

A reboot takes around 30 seconds in the current prototype and returns to the native shell. Re-mount the Apple userspace afterward. Stop only this exact VM if an experiment hangs; do not stop unrelated VMs or restart WSL.

## Linux build entry points

Everything is under `/mnt/build/ravynOS/`. Source pins and initial provenance are in PLAN.md and MANIFEST.md. Do not replace the archived originals.

```sh
python3 /mnt/build/ravynOS/tools/restore-edk2-build.py
python3 /mnt/build/ravynOS/tools/build-all-drivers.py --clean
python3 /mnt/build/ravynOS/tools/prelink-drivers.py
```

These expect the project SDK, released compiler, classic ld64 and project-local host libraries already described in NOTES.md. This is not yet a clean-machine installer. EFI loader build uses SDK=.../ravynOS.sdk bash buildloader.sh in src/efiloader. Source patches are under patches/. The prelink tool wrapper verifies actual output because upstream returns 1 on successful true, rather than conventional exit0.

## Evidence and limits

Windows logs/vmware-apple-cli.log, vmware-downloaded-apps-verified.log, vmware-app-functional-tests.log and vmware-reboot-test.log record the verified milestone. Apple echo/sw_vers and downloaded jq/rg returned status0; a jq pipeline computed12; file write/reopen returned42; rg correctly returned1 for no match. Runtime MD5 values match the original downloaded executables, whose SHA256 values are in NOTES.md.

The separate vmware/apple-services/apple-services.vmx profile is an experiment. It must not be described as a working Apple desktop. Apple launchd/XPC, WindowServer, GUI applications, Monterey compatibility, graphical input and the final alternative-DE phase remain pending.
