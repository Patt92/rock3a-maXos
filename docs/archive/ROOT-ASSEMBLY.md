# Historical Catalina full-root assembly record

This is the historical procedure and evidence for assembling the Catalina HFS root. Its original status text predates the verified login, Finder/Dock, CotEditor, Chess, RTC and native reboot documented in DESKTOP.md. Do not repeat the destructive extraction over the populated target. Preserve the current working desktop and recovery profiles.

## Disk identity and preservation

The populated writable target is Windows `C:\Users\Whoever\Documents\ravynOS\vmware\apple-services\catalina-full-root.vmdk`. Its Linux `images/` namesake is the original BLANK image. Never copy that blank image over the populated disk.

Target size64GiB, real HFS UUID `BB5E7AD2-5612-3730-820D-2B0919A2FE9A`. Recovery UUID `F389B532-0677-366E-A301-36ADB8EF8A79`. Resolve devices from live IOMedia sizes/UUID, never assume SATA port equals BSD disk number. Inspect offline UUID with `python3 tools/hfs-volume-uuid.py IMAGE --format vmdk`. Never run qemu-img against a live writable VM disk.

## Verified assembly

1. Authenticate original installer/chunks/XAR and decompress Core PBZX into the checked CPIO. See logs/catalina-core-root-assembly.md and download verification manifests.
2. Transfer the unchanged CPIO through a checked read-only VMDK. Native disk-identity helper checks exact capacity/unmounted/zero prefix before formatting only the new target.
3. Native `newfs_hfs -J -v RavynCatalina /dev/rdiskN`, then mount target at `/Volumes/RavynCatalina`. The source CPIO is a different raw device.
4. Extract with native `dd if=/dev/rdiskSOURCE bs=1m | pax -r -pe` while current directory is target. Require pax status0, empty error log and full15340583936byte read. This workspace extraction passed; do not repeat over the populated target.
5. Run tools/finalize-catalina-flat-root.sh with its guards intact. It merges real Data template preserving metadata, prepares18 explicit Data-view aliases, validates permissions and installs the managed serial job. This experimental flat HFS layout is not an APFS system/data volume group or faithful firmlink implementation.
6. Apply reviewed original Core setFileMetadata and createApplicationsSymlinks scripts with installer destination argument exactly `/Volumes/RavynCatalina`. Inspect logs and actual ACLs, not just exit status. Both passed here.
7. Extract Core.pkg original `Bom` using XAR offsets/encoding, verify SHA1 `ee2cdb54c5b133e669ee550cff5e749e095ab6ae` and52001182bytes. Store unchanged at target `/System/Library/Receipts/com.apple.pkg.Core.bom`. This receipt describes the actual extracted Core payload; it does not assert completion of other installer packages.
8. Run target Apple `/Volumes/RavynCatalina/usr/bin/update_dyld_shared_cache -root /Volumes/RavynCatalina -arch x86_64 -force`. Background it with separate log and exit-status file so console observation cannot interrupt it. Require process exit, status0 and actual cache artifacts before boot. First attempt without BOM failed; corrected attempt completed status0. Actual ~2GB cache plus425KB map present; native dd verified dyld_v1 x86_64 header. Target unmounted cleanly and sync returned0 before first boot.

## Boot profiles

Recovery first disk `services-apple-rootmount.vmdk`; current full-root first disk `services-catalina-platform-uuid.vmdk`. Both use source-built kernel/cache; full-root profile selects the target's actual UUID. Latest cache SHA256 `ec4762cbd71174de4fee6d108b839d3bbceeb8824023863de5d0f49e7f838c76`.

The source kernel now preserves the actual IOFindBSDRoot device as mount source rather than literal root_device. Recovery rc uses `mount -u -w /`. Runtime confirms recovery mounted writable as /dev/disk3 in this attachment configuration. BSD numbers may change.

Before changing profile: finish active guest disk jobs, sync, stop only the exact project VM, back up VMX, change first-disk filename, then start. Keep the recovery root attached as a rescue disk; do not boot two VMs with these shared writable disks. Historical note: this statement predates the later verified desktop. Finder/Dock and downloaded CotEditor evidence is in DESKTOP.md; VLC playback remains a documented graphics failure in VLC-TEST.md.


