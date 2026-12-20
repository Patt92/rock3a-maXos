# Monterey image builder — current experimental workflow

This profile runs the source-built ravynOS Darwin 19.6 kernel and genuine Catalina 10.15.7/19H2 tools. It assembled and verified the Monterey 12.7.6/21H1320 System and Data trees. The first target executable attempt reached genuine Monterey dyld, then aborted on shared-cache mapping; echo main, Monterey launchd and a Monterey boot have not passed.

## Isolated VM and disks

VMX: `C:\Users\Whoever\Documents\ravynOS\vmware\monterey-root-builder\monterey-root-builder.vmx`.

The builder uses stock VMware Workstation, generic `other-64`, one vCPU, 8 GiB RAM, SATA, serial pipe `\\.\pipe\ravynos-monterey-builder`, and localhost VNC port 5930. This one-CPU staging profile is separate from the audited 2/4/8-vCPU desktop experiments.

| SATA slot / guest disk | Purpose | Persistence |
|---|---|---|
| 0 / disk0 | ravynos-builder-crypto.vmdk, own native boot/root clone | Persistent clone |
| 1 / disk1 | Original Catalina BaseSystem input | VMware nonpersistent; mount read-only |
| 2 / disk2 | Earlier small app transfer disk | Nonpersistent; unused here |
| 3 / disk3s1 | 40 GiB Monterey FAT32 input disk | Nonpersistent; mount read-only |
| 4 / disk4s1 | New 128 GiB journaled HFS+ MontereyLab target | Persistent |
| 5 / disk5 | 16 MiB FAT16 native utility disk | Nonpersistent; mount read-only |
| 6 / disk6 | 16 MiB FAT16 monterey-symlink-utils.vmdk, revised System/Data helpers and regression fixtures | Nonpersistent; mount read-only |

Confirm disk enumeration and capacity before any format operation. The target was created, partitioned, formatted and checked in the guest; its GPT partition starts at sector 2048, size 268431360 sectors. Stop only this exact VMX when a builder operation requires it.

## Build inputs

- `tools/build-neoaa-darwin.py`: original Darwin archive reader; small real-shard content checks pass.
- `tools/inspect-yaa-records.py`: independent streaming record audit.
- `tools/prepare-monterey-transfer.py` and `tools/make-monterey-transfer-disk.py`: stage 36 decoded archives plus metadata, then make the MBR/FAT32 transfer disk. Image creation refuses overwriting its output directory.
- `tools/yaa-materialize.c` and `tools/build-monterey-utils.py`: bounded-memory Darwin materializer and utility VMDK. The utility builder refuses existing disk outputs. Compile flags and source/binary hashes are recorded in `build/yaa-materialize-darwin19/build-manifest.json`.
- `tools/verify-existing-monterey-shards.py`: independently re-decodes the 15 reused archives and compares complete SHA-256 values; all 15 matched.
- `tools/audit-monterey-data-template.py`: independent Data-template contents/metadata expectations, including archive-data hashes.

The current cache was built with:

```sh
python3 /mnt/build/ravynOS/tools/prelink-drivers.py --apple-corecrypto --kernel /mnt/build/ravynOS/logs/kernel-syscall536-slide-state.bin --cache-name kernelcache-monterey-builder-crypto
```

The explicit corecrypto selector substitutes the staged genuine Catalina corecrypto bundle for the native incomplete crypto implementation. It does not add the other security bundles. Cache SHA-256: `d03a6a79191795d4dcc3e6e4080eaf83f1f35b8809419a8b007223412b0880c2`.

The old demo/native-corecrypto builder panicked in swap encryption: its AES-XTS descriptors have null init callbacks. Preserve the crypto selector and writable swap configuration for bulk work. The replacement genuine crypto passed all startup self-tests, including AES-XTS, and actual encrypted swap use has been observed during the retry.

## Start and mount

```powershell
& 'C:\Program Files\VMware\VMware Workstation\vmrun.exe' -T ws start 'C:\Users\Whoever\Documents\ravynOS\vmware\monterey-root-builder\monterey-root-builder.vmx' nogui
```

Use `tools/serial_console.py --pipe \\.\pipe\ravynos-monterey-builder --attach --log <new-log>` with the following guest commands. `--attach` sends a newline immediately to expose the shell prompt. The wrapper captures raw serial evidence.

```text
/sbin/mount_hfs -o rdonly /dev/disk1 /Volumes
chroot /Volumes /sbin/mount -t devfs devfs /dev
```

If the target was not cleanly unmounted, check it before mounting:

```text
chroot /Volumes /sbin/fsck_hfs -fy /dev/rdisk4s1
```

Require successful completion, then mount:

```text
chroot /Volumes /sbin/mount_hfs /dev/disk4s1 /Volumes
chroot /Volumes /sbin/mount_msdos -o rdonly /dev/disk3s1 /private/tmp
chroot /Volumes /sbin/mount_msdos -o rdonly /dev/disk5 /private/var/tmp
chroot /Volumes /bin/mkdir -p /Volumes/.ravyn-lab/data-utils
chroot /Volumes /sbin/mount_msdos -o rdonly /dev/disk6 /Volumes/.ravyn-lab/data-utils
chroot /Volumes /bin/mkdir -p /Volumes/.ravyn-lab/swap
chroot /Volumes /usr/sbin/sysctl -w vm.swapfileprefix=/Volumes/Volumes/.ravyn-lab/swap/swapfile
```

The swap path deliberately uses the outer kernel namespace: the target is mounted at `/Volumes/Volumes` outside the Catalina chroot. Verify the value with `sysctl vm.swapfileprefix vm.swapusage`. The BaseSystem remains read-only. Catalina's FAT mount helper can print rejected attempts to replace the source-prelinked FAT driver; verify the actual mount table and file access rather than assuming the warning means the mount failed.

## Materialization gates

Inside the Catalina chroot, the revised helper is `/Volumes/.ravyn-lab/data-utils/yaa-materialize`, payloads are `/private/tmp/MONTEREY/payload`, and the target is `/Volumes`. The utility disk includes `run-root.sh` with separate phases:

```text
/bin/sh /Volumes/.ravyn-lab/data-utils/run-root.sh extract
/bin/sh /Volumes/.ravyn-lab/data-utils/run-root.sh hardlinks
/bin/sh /Volumes/.ravyn-lab/data-utils/run-root.sh metadata
/bin/sh /Volumes/.ravyn-lab/data-utils/run-root.sh verify
/bin/sh /Volumes/.ravyn-lab/data-utils/run-root.sh verify-links
```

Run and verify each phase in order. The extraction phase does not restore restrictive metadata until the hard links are created. `links.txt` has 70,418 additional hard-link paths; the 6,945 actual symbolic links are separate archive records. Logs and status live under `/Volumes/.ravyn-lab/`. Verify a live guest PID with `ps`; a status file alone does not prove a job is running. Preserve first-attempt logs before retries. Do not run two extraction/metadata jobs at once.

The original disk5 helper rejects xattrs on symbolic links; the real final shard contains such entries. Use the revised disk6 helpers for metadata and verification. tools/build-monterey-symlink-utils.py builds both helpers, an independent link-versus-target attribute checker, fixtures and revised phase scripts into new media without overwriting old disks. Native regression verifies link attributes with XATTR_NOFOLLOW and independently confirms the target has no attribute. The earlier monterey-data-utils.vmdk is preserved but superseded and is not attached.

The helper checks complete file bytes, file types, symbolic-link targets, ownership, modes, flags, modification-time seconds, xattrs, and hard-link inode identity. Expanded OTA file contents are materialized without UF_COMPRESSED because no decmpfs xattrs are present. HFS+ modification times have second granularity. These are explicit storage normalizations.

## Data layout and next runtime gate

The OTA supplies the System volume, including a seed tree at `System/Library/Templates/Data`: 12,500 files, 4,994 directories and 43 symbolic links, totaling 755,581,384 logical file bytes. All 17 firmlink destinations have template directories. `firmlinks_payload` supplies separate cross-volume directory attributes; blindly applying those APFS attributes on HFS+ is not an initialized Data volume.

After System content and metadata verification, seed Data with genuine Catalina `ditto --nocache --nopreserveHFSCompression` from `/Volumes/System/Library/Templates/Data` into an empty `/Volumes/System/Volumes/Data`. The existing destination root keeps its prior flags/time under ditto, so run `/bin/sh /Volumes/.ravyn-lab/data-utils/run-data.sh metadata`, then `verify`. Capture all 36 summaries plus data-status and validate with `tools/verify-monterey-phase-log.py --scope data`. Data now passes 17,537 records and 755,581,384 bytes. Its regular files have no multiple links to the System tree. Prepared alias commands and actual preflight/create/inode-check evidence are in logs/monterey-hfs-alias-*. All 17 pass. These ordinary symbolic links are experimental HFS pathname aliases, not native APFS firmlinks (including their cross-volume/parent-traversal semantics).

The immutable logical-verification checkpoints are logs/monterey-system-full-verification.json and logs/monterey-data-full-verification.json. System's checkpoint precedes intentional Data and alias directory metadata changes. logs/monterey-staging-runtime.json records that scope and the first failing target launch. The builder clock was set with genuine Catalina date -u before runtime testing; this is not a claim that its RTC initialization is fixed.

The first attempt `chroot /Volumes/Volumes /bin/echo RAVYN_MONTEREY_ECHO_PROBE` reached target dyld and exited 134: the cache-mapping syscall failed and dyld could not fall back to a loose libSystem (which normally lives in the cache). Do not add Catalina libraries to hide this failure. Syscall536 explicitly rejects chroot callers; use a separate actual-root boot profile. Source also needed the newer x86_64 shared-region/nesting window. The new candidate kernel and cache compiled/prelinked (logs/monterey-shared-window-build.json) but have not booted; the running builder still uses the prior e411a785 kernel. Retain the old kernel/cache, perform Catalina cache/ASLR/backward-boot regression, then clone the staged target after a clean shutdown for actual-root Monterey testing.

Use shared_region_trace_level 2 for the new syscall diagnostics. Level 3 floods the native shell's shared-region polling and can drop serial input; it was restored to 1 using --rx-drain and slower character pacing after the first attempt. The normal Catalina desktop and final alternative-desktop phases retain their acceptance gates in PLAN.md.
