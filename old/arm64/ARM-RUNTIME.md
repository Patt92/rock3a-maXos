> Current: unmodified Apple Big Sur Bash/echo/ls pass on a PAuth-capable reference CPU. See ARM-BIGSUR.md and logs/bigsur-arm64-userspace-acceptance.json. Pi5 A76 still runs only our diagnostic init; native16KiB Pi3 is not accepted. Earlier checkpoints below are historical.

# ARM64 runtime checkpoint

## ARM64 root and diagnostic PID 1 checkpoint - 2026-10-28

The real Darwin 19.6 ARM64 kernel now mounts a 32 MiB HFS+ RAM-disk root, mounts devfs, and executes our static ARM64 diagnostic init as PID 1 on the partial ravyn-pi5-core model. Two independent 15-second cold runs pass getpid, open, dup2, write, gettimeofday, an unmapped user-pointer EFAULT check, and timed select/heartbeat returns. This is our small assembly test program installed at /sbin/launchd for the kernel init path; it is not Apple launchd, macOS ARM userspace, an interactive shell, or a desktop. Actual Darwin remains one CPU; QEMU exposes four A76 cores, with 8 GiB recognized.

Built the real pthread sources and registered their actual function table in the normal KEC startup phase. Fixed private-global symbol collisions and used the real priority-header helpers. Built a limited LibTomCrypt v1.18.2 provider: real AES ECB/CBC 128/192/256, MD5/SHA1/SHA256/SHA384/SHA512, existing XNU HMAC and seeded early RNG. All 28 independently generated known-answer checks pass in the guest before registration. Unsupported algorithms remain NULL; the source tree's dummy crypto handlers were not registered. Apple corecrypto reference checkout is not used in the build.

Built the real HFS driver and registered its IOResources/IOBSD personality. The C++ part uses the actual embedded-kernel vtable ABI, rather than the desktop SDK layout. Static HFS does not retain an unloadable KEXT load tag; regular builds keep their original behavior. The loader reserves and describes the RAM disk in the Apple device tree and selects rd=md0. Root mount exposed a compressor pointer-packing base that was above the zone map: BCM now encodes offsets from the zone map base, retaining the existing startup round-trip checks for both ends. Memory-pressure compression is not yet validated.

A76 hardware PAN exposed a copyinstr permission-fault loop: the old A53 board configuration omitted user-access toggles. Runtime feature detection now initializes/restores PAN on CPUs that implement it, clears it only around checked copy operations, and skips PAN registers on A53. The register-form write requires bit 22, not integer 1; initial candidates caught this with the retained assertion. Valid user copies plus an unmapped-pointer EFAULT and repeated syscalls pass in the accepted candidate.

Accepted kernel SHA256 29ebf9bd91fbd01166ce86e4c7955ae431ac77870124e0fa56f37b3d8996ddb2. Inputs arm64/images/pi5-init-checked-03, matching unstripped symbols saved there. Accepted logs pi5-init-checked-03-cold-a/b; report arm64/logs/pi5-userspace-acceptance.json. The earlier pi5-init-04/cold-b also run the simpler diagnostic init. Pi3 control mounts HFS but fails later with pmap_remove_pv unexpected PV head 0x2000000000000000; this is unresolved, not an accepted Pi3 userspace boot. No x64 VMware VM/disk/backing chain changed.

Next: fix the Pi3 mapping regression, expand ARM process/VM tests and shell, bring up native SMP, then platform storage and a compatible real ARM userspace. Full Pi5 peripherals, Apple ARM userspace/GUI and physical hardware remain separate future gates. X64 remaining work stays in X64-REMAINING.md. Overall goal incomplete.

Reproduce the accepted runtime with existing immutable inputs:

```sh
python3 /mnt/build/ravynOS/arm64/tools/run-pi3-probe.py --name YOUR_UNIQUE_NAME --image-dir /mnt/build/ravynOS/arm64/images/pi5-init-checked-03 --handoff handoff.img --boot-args boot-args.bin --seconds 15
```

For a new root, build host hfsprogs and libdmg-hfsplus first, then run `build-init-root.py --name UNIQUE`. Use `prepare-pi3-kernel.py --board pi5-core --name UNIQUE --ramdisk /absolute/path/to/root.hfs`. The helper refuses to overwrite existing inputs. Kernel build order after SDK headers: build-firehose.py, build-cxa-runtime.py, build-profile-runtime.py, build-pthread-runtime.py, build-bootstrap-crypto.py, build-hfs-runtime.py, build-kernel.py build. Existing source patches must already be applied; mutation scripts in tools record investigation history and are not an idempotent install sequence. `all` ancillary symbol-set generation is still not accepted; `build` links the actual tested kernel.

Host filesystem tools can be rebuilt locally with `python3 /mnt/build/ravynOS/arm64/tools/build-host-hfsprogs.py`.

Host filesystem tools: hfsprogs repository with its Debian patch series and the obsolete Linux sys/sysctl.h include removed, plus libdmg-hfsplus hfsplus target built by CMake. Their versions and source diffs are in the acceptance JSON and docs. Crypto KATs use Python hashlib/hmac and OpenSSL expected outputs, not the backend under test. This checkpoint contains no Apple ARM userspace payload.
