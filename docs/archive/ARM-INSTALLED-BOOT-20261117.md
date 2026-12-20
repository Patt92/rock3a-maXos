# ARM64 installed Big Sur boot checkpoint — 2026-11-17

## Verified result

The installed Big Sur 11.6 (20G165) System volume boots the original Apple
launchd with every Recovery RAM disk detached. Normal boot now passes real
APFS System/Data/VM/Preboot/XART/iSCPreboot mounting, writable Data setup,
swap initialization, and all Apple userspace corecrypto FIPS self-tests.
It next fails because the kernel does not publish EndpointSecurityDriver.
No desktop or Setup Assistant is visible. Saved scanout is black.

This is the QEMU ravyn-pi5-core development machine, Neoverse-V1/PAuth
reference, 8 GiB configured RAM, one Darwin CPU. It is not native Pi 5
hardware, GPU acceleration, SMP, stock Apple kernel boot, or a completed
installer acceptance result.

## Changes and evidence

1. **APFS volume discovery through the IOKit RPC layer.**
   Adapt donor getChildIterator/getParentIterator/getLocation/getName and both
   copyProperty overloads when the receiver has an APFS donor vtable.
   Before this change the real selector-9 role query succeeded, but the BSD
   Name lookup returned nothing. Boot 25 found the VM role and genuinely
   mounted its volume.
2. **Real asynchronous disk writes.**
   Adapt AppleAPFSContainerScheme::write statistics and memory-descriptor
   calls, plus internalWrite's forwarding to source-built GPT media.
   The previous path entered incompatible reserved vtable slots without
   delivering completion. In boot 29s the tx_flush_thread stack showed
   buf_bawrite -> vnode_waitforwrites, with sixteen outstanding writes.
   Boot 30s then created VM, Preboot and Data consecutively and synced them.
   Boot 31s read the exact marker APFS_WRITE_76 in a new QEMU process.
3. **Real System/Data volume group.**
   The native diagnostic calls Apple's installed APFS framework.
   APFSContainerVolumeGroupAdd returned success, grouping System index 1
   and Data index 4 as F77791C3-147D-4148-BCA2-64273CE67E32. Subsequent
   kernels automatically mounted Data beside the read-only System volume.
4. **Directory enumeration and vnode recycling.**
   Disable only the incompatible donor getattrlistbulk vnode operation;
   Darwin 19's existing readdirattr fallback supplies the actual metadata.
   Bulk ls subsequently worked. Copying the genuine Apple Data template
   exposed a null-mount dereference in vnode_on_reliable_media during
   recycling. The candidate now classifies an unmounted vnode as unreliable.
   Boot 33s completed cp -a of /System/Library/Templates/Data into Data,
   returning zero, followed by sync. Data contained 17,165 allocated inodes
   and about 683,524 KiB used. Only about 183,164 KiB shared container free
   space remained; expand the main container before sustained use.
5. **iSC storage layout and legitimate lab provisioning.**
   Only rvn_main_disk=1 designates the persistent device as
   EmbeddedDeviceTypeRoot. The APFS personality also matches the actual
   iSC GPT type 69646961-6700-11AA-AA11-00306543ECAC.
   The disposable image has a 2 GiB iSC test partition at byte 32 GiB.
   The main System partition and its payload were not relocated.
   The XART diagnostic declares only com.apple.private.apfs.xart, signed
   ad hoc for this development kernel. No Apple signing identity is used.
6. **Signature-presence bookkeeping.**
   The loader had accepted a signature and stored its real entitlement blob,
   but omitted CS_SIGNED. cs_entitlements_blob_get consequently hid it.
   The candidate records CS_SIGNED in load_code_signature's success branch.
   It does not add platform-trust flags or skip page/signature validation.
   Boot 35s: a signed helper lacking the right was denied (0xc001); the
   helper declaring the right returned success and created real XART.
7. **Normal boot advancement.**
   Boot 36 mounted real XART and iSCPreboot, found grouped Data, enabled
   swap and passed all FIPS tests. Original endpointsecurityd then waited
   30 seconds for EndpointSecurityDriver, exited 242, and launchd reported
   the boot-task failure. This is the next concrete blocker.

## Reproducible tools

- arm64/tools/stage-installed-apfs-profile.py: fresh kernel/DT staging,
  no Recovery media, bounded boot arguments, optional single-user/main disk.
- arm64/tools/apfs-provision.c and build-apfs-provision.py: native framework
  diagnostic for explicitly chosen disposable containers and volume groups.
- arm64/tools/inspect-arm-waiters.py: bounded paused-QEMU thread and frame
  snapshot, always resumes QEMU; offsets are specific to the current XNU dSYM.
- arm64/tools/build-native-apfs.py, build-apfs-bridge.py and
  build-recovery-apfs-kernel.py contain the isolated compatibility changes.
  Kernel source checkouts have not been changed by these private-source
  candidate builds. Keep them isolated until their broader contracts pass.

The lab tool transfer used a small tar archive placed in unused space at
byte 48 GiB in the disposable disk, then read with guest dd/tar. That is
diagnostic staging, not a USB installer or general bootloader feature.

## Primary evidence

- arm64/logs/arm-bigsur-installed-boot-25-serial.raw
- arm64/logs/arm-bigsur-installed-boot-29s-waiters2.json
- arm64/logs/arm-bigsur-installed-boot-30s-{realvols,group}.json
- arm64/logs/arm-bigsur-installed-boot-31s-provision.json (cold marker read)
- arm64/logs/arm-bigsur-installed-boot-33s-check2.json (template copy success)
- arm64/logs/arm-bigsur-installed-boot-35s-xart.json (negative/positive checks)
- arm64/logs/arm-bigsur-installed-boot-36-serial.raw and -waiters.json
- arm64/logs/arm-bigsur-installed-boot-36.png (black scanout)
- arm64/logs/endpointsecurity-kc-inventory-01.json

Accepted candidates: arm-recovery-apfs-81 and arm-recovery-apfs-82.
Candidate82 bounds per-read tracing. Its independent normal cold regression,
arm-bigsur-installed-boot-37, again mounted the volumes, passed all userspace
FIPS tests (174 ms), and reached the same explicit EndpointSecurityDriver
timeout/exit242. Both test QEMU processes were stopped through their own QMP.

## Next work

Bring up the genuine Big Sur com.apple.iokit.EndpointSecurity provider and
its required runtime/KPIs, using the same isolated extraction/import inventory
discipline as APFS. The pinned BootKC contains it (1,976 symbols, including
138 EndpointSecurityDriver symbols). Do not publish a dummy service or skip
the original boot-task failure. Enumerate its dependency closure first.

Also resolve the tolerated APFS firmlink-stitch c002 result, grow the main
APFS store/container, and then follow the next actual service failure toward
WindowServer and Setup Assistant. Hardware/iSC Hardware volumes were not
successfully provisioned; their absence was tolerated by this boot helper.

## Preservation

All writable experiments used arm64/images/apfs-root-disposable.raw.
arm64/images/install-target.raw still has 68,719,476,736 bytes and original
mtime 2026-11-12 02:12:25.834915152 -0600. Metadata was checked this turn;
a new full-image hash was not computed. Known-good Recovery inputs and the
x86 VMware checkpoint were preserved. No source was committed or pushed.
