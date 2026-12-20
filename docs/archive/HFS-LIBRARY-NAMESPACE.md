# HFS Library namespace for genuine Monterey userspace

The experimental HFS root stages Data content under `/System/Volumes/Data`. A plain `/Library -> System/Volumes/Data/Library` symlink is insufficient for Apple Security. The unchanged Monterey securityd binary identifies system-domain databases using the `/Library/Keychains/` prefix. Security's database-name construction canonicalizes paths. With the forward symlink, native `realpath()` returned the Data path and the system-keychain unlock path entered a SecurityAgent/trust dependency cycle.

The tested layout is:

- `/Library`: the actual directory, preserving its files, metadata and directory inode through a same-device rename.
- `/System/Volumes/Data/Library -> /Library`: the reverse alias.
- `/private`: already canonical in this staged root; unchanged by the Library migration.

This is an HFS namespace arrangement. It supplies neither APFS volume groups nor SSV, FileVault or SecureToken support. No Security-framework, securityd, trustd or signature-policy patch is part of this layout correction.

## Reproducible migration artifact

`tools/prepare-canonical-library-layout-20261026-az.sh` performs the guarded native migration. It requires root and the kernel's `-s` single-user boot argument, validates the original symlink and same device, saves the original alias, renames the actual directory and creates the reverse alias. It compares before/after directory inode, keychain and SystemKey inodes and byte hashes. It does not copy, delete or recreate keychain data.

Run preparation in an isolated child of a clean-halted root, with the filesystem checked and mounted writable. AZ's observed raw root device was `/dev/rdisk1s1`; this is an observation, not a fixed disk-number contract. Native `mount` and the BSD-root boot record identify the actual partition for each preparation. The path probe executable is staged at `/cores/kpay/probe`, built from `tools/keychain-path-probe-20261026-ay.c`; expected SHA256 is `42e392d4e6c3189ab993c53c030dbcf4b451602fd8fdb421d8cb4c8f33a681ef`.

The first executed migration script used a pgrep guard that could not query sysmond in single-user mode. Its exact bytes are retained in `logs/library-layout-executed-script-20261026-az.sh`. Execution had separately verified the single-user prompt and kernel `-s`. The reusable script now checks the kernel boot arguments directly.

## Native evidence and limits

AZ uses the original AX kernel SHA256 `32b6bc588df53a2b5ceb795806794b42933472ea079c1942f8a65b9219b0b91f` and cache SHA256 `de7e31c5f7f8fc0467157337c0e923750a5cfb5dc7ad95d536b6c6176f6882fb`. The earlier AY vnode-alias experiment was not promoted: it corrected F_GETPATH but left realpath resolving to Data.

AZ migration preserves inode/content identity. Subsequent native Security use can legitimately update the mutable keychain database, so runtime byte immutability is not asserted. The SystemKey remained unchanged through ordinary password login and a native clean halt/cold restart. On that restart, both realpath and F_GETPATH return `/Library/Keychains/System.keychain`, the original checker completes, `security -R show-keychain-info` and CotEditor strict signature verification return zero, and the saved document reopens visually with its expected hash. Four CPUs and AVX1/2 remain enabled; WindowServer uses `-daemon` without `-x`.

This is one completed ordinary cold repetition. The first normal run had an automatically recovered CoreDisplay virtual-framebuffer SIGSEGV; the cold run had WindowServer runs1 and no recorded WindowServer crash through app reopen. Broader startup reliability and earlier intermittent kernel heap corruption remain open.

Evidence: `logs/library-canonical-layout-prep-20261026-az.json`, `logs/library-canonical-layout-runtime-20261026-az.json`, `logs/library-canonical-layout-cold-runtime-20261026-az.json` and their raw serial logs/screenshots. The separate graphics fault is recorded in `logs/coredisplay-vfb-startup-fault-20261026-az.json`.
