# Installed Catalina desktop on ravynOS / stock VMware

Verified functional session: 2026-10-19. This uses the source-built ravynOS Darwin19.6 kernel and genuine Catalina10.15.7 (19H15) userspace. Stock VMware Workstation26.0 build25388281, generic other-64 guest, no unlocker or VMware executable patch.

The full desktop and one downloaded GUI application passed functional tests. A subsequent complete native shutdown capture logged HFS unmount, buffer-flush completion and CPU halted. Host-controlled power cycling then returned to normal password login, Finder and the saved CotEditor document. The currently running profile is services-catalina-rtc.vmdk. It builds on the verified desktop profile and adds native RTC forwarding and correct automatic UTC initialization. Native guest-initiated reboot and clean shutdown are verified; see the RTC follow-up below and RUN-GUI.md for the active VMX/disk settings. See SYSTEM-REPORT.md for system identity, software OpenGL, Chess gameplay and the remaining Grapher3D failure.

## Verified behavior

- Normal Setup Assistant created local offline account ravynlab (UID501), its home directory and the normal setup marker. No setup marker was manually created.
- Finder, Dock, and the user loginwindow ran under UID501. Finder opened windows, navigated to Applications, and opened a menu through pointer input.
- Genuine publisher-signed CotEditor4.0.9 launched from Finder, accepted typing, saved a document through the normal Save dialog, quit, reopened the document, accepted another edit, and saved again. Its window moved by pointer drag; Edit menu opened by pointer.
- An independent serial read confirmed /Users/ravynlab/Documents/ravynos-coteditor-proof.txt,70bytes,SHA256c5c5593e8bcbf69bb17302ac9e078755fc95c0059ac1b8d9fb7b780482aa8863.
- Native codesign --verify --deep --strict /Applications/CotEditor.app returned0. No re-signing, entitlement removal or signature-policy bypass was used.

Evidence is in logs/apple-keystore-desktop-settled.png, apple-desktop-finder-menu.png, apple-coteditor-functional-proof.png, apple-coteditor-functional-check.log and apple-coteditor-quit-result.log. Original CotEditor DMG SHA256969e891f4a36146c317150806fee01559d177f956734595c73537affc8897e79.

## Profiles and data preservation

Project VMX: C:\Users\Whoever\Documents\ravynOS\vmware\apple-services\apple-services.vmx. Query its actual first-disk setting before launch or profile changes; experiments may use a diagnostic EFI disk. Preserve all other disks, especially the populated Windows catalina-full-root.vmdk. The Linux file with that name is the original blank image and MUST NOT replace the populated Windows disk.

Desktop EFI image: services-catalina-desktop.vmdk, SHA2566d0c3bc5267bb658f021e1aa12797bf4390efb9e7fc00dcc61f4b42118944434. Its kernel cache kernelcache-source-builtin-arch-fat SHA256af5c5ec2660cd440e1687200ba5fe44ee01c1b3f52c2f937635f0a9ae68706d9 is the cache used in the verified desktop session. Its plist removes the optional root stackshot diagnostic bootarg.

Original successful desktop session used services-builtin-arch.vmdk with that diagnostic enabled. Source fixes and optional diagnostics are retained in patches/ravynos-drivers-build.patch. Earlier working Recovery profiles remain available; see RUN-GUI.md. Full-root HFS UUID BB5E7AD2-5612-3730-820D-2B0919A2FE9A; identify mounted disks by capacity/UUID, not assumed BSD numbering.

Lab credentials are stored locally in Windows build/lab-account.json. The VM network is disabled. Initial tests manually set time; the current RTC profile subsequently passed automatic UTC initialization on cold boot and native reboot without setting guest time. NVRAM controller registration, hibernation, GPU acceleration and networking remain unverified.

## Rebuilding with existing staged prerequisites

This is an existing-workspace workflow, not yet a clean-machine installer. Original Apple inputs, SDK and pinned build toolchain must already be present under /mnt/build/ravynOS.

```sh
cd /mnt/build/ravynOS
python3 tools/build-kernel.py all
python3 tools/prelink-drivers.py --kernel build/obj/Kernel/xnu/RELEASE_X86_64/kernel.unstripped --apple-diskimages --apple-graphics --apple-quarantine --apple-endpointsecurity --apple-smc --apple-acpi --apple-keystore --cache-name kernelcache-desktop-new
python3 tools/build-efi-image.py --loader src/efiloader/Build/EmulatorX64/DEBUG_GCC5/X64/loader.efi --cache images/kernelcache-desktop-new-fat --plist build/catalina-desktop-boot.plist --name services-desktop-new
```

Use a unique image name: the image helper refuses overwrite. Copy only the new EFI disk to Windows after validation. Stop only this exact project VM for changes, after normal shutdown where possible, and preserve the VMX backup. Never alter unrelated VMs.

## Why the keystore experiment initially blocked boot

The real cache contained one source IOStorageFamily2.1; there was no second Apple IOStorageFamily collision. Adding AppleKeyStore's genuine dependencies exposed a built-in catalogue bug. plktool copies driver dictionaries into __BUILTIN as well as normal prelink metadata. The built-in personality reader ignored IOKitPersonalities_x86_64, inserting generic USB host matches alongside correctly selected Intel matches. Generic USB matching started early and waited for AppleBusPowerController, blocking shared IOResources matching before the latter could start. The Intel personality correctly waits for IORTC.

The source fix selects the Intel personality dictionary in the built-in reader. Live trace then showed RTC -> AppleBusPowerController -> USB host successful startup, SATA/root discovery, genuine AppleKeyStore registration and real user clients, followed by normal desktop setup. Original Apple driver bytes and matching dictionaries remain unchanged.

## Remaining work

Address SMP/model reporting and graphics gaps, package clean-machine Windows/Linux instructions and provenance, broaden application coverage, investigate actual Monterey ABI compatibility, then pursue the alternative desktop alongside macOS apps. The overall goal remains active.
## Follow-up: RTC and native reboot verified

The current profile is services-catalina-rtc.vmdk, with rtc.diffFromUTC="0" in the VMX. The platform expert now forwards calendar reads/writes to the actual published IORTC driver; it previously inherited a zero-returning time getter. Automatic RTC reads and calendar initialization now pass on cold boot and native /sbin/reboot, both within2seconds of a bracketed host UTC measurement, without manually setting guest time. Native reboot logged HFS unmount/flush completion and returned through firmware/loader/kernel/root mount to normal password login and desktop. Setter forwarding is implemented/compiled but not separately write-tested. Exact hashes/evidence are in logs/services-catalina-rtc-runtime.json. The original software-graphics/SMP/model findings above remain unchanged.
