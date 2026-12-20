# GitHub & Collaborator Repository Layout

This workspace is organized as a multi-repository project so proprietary Apple assets, multi-hundred-gigabyte VM disk images, downloads, compiled kernels, and build trees stay out of Git history while all source code, patches, tooling, and experiment notes remain version-controlled.

## Repositories & Branches

1. **Lab / Tooling / Patches / Docs** (`/mnt/build/ravynOS`, branch `main`)
   - License: MIT for original tooling/docs (`LICENSE`), with upstream component licenses and base commits documented in `THIRD_PARTY_NOTICES.md`.
   - Contains plans (`PLAN.md`), chronological notes (`NOTES.md`), component docs (`README.md`, `X64-REMAINING.md`, `arm64/*.md`), extracted diffs (`patches/`, `arm64/docs/`, including full QEMU recovery-disk diff `arm64/docs/qemu-pi5-core-recovery-disk.patch`), and host/bridge scripts (`tools/`, `arm64/tools/`, including `arm64/tools/bootkc.py`).
   - Excludes via `.gitignore`: `build/`, `downloads/`, `images/`, `lab/`, `logs/`, `src/`, `arm64/{build,downloads,images,logs,src}/`, `tools/vendor/`, `arm64/tools/qemu-source/`, `__pycache__/`, disk images, compiled probe/kernel binaries, and proprietary Apple files.

2. **Modified XNU / IOKit / Kexts / plktool** (`src/ravynos`, branch `macos-bringup`)
   - Branched from `ravynsoft/ravynos` `darwin` (`60aa4ff4b16a54ef8cc1a9ea656b8a827b3419b7`).
   - Push to a fork of `ravynsoft/ravynos` (`git push <fork-remote> macos-bringup`).

3. **Modified EFI Loader** (`src/efiloader`, branch `macos-bringup`)
   - Branched from `ravynsoft/efiloader` `main` (`05c194f2a59f582f0ffcf3c68bcd86a982de80c5`).
   - Includes `BaseTools/Source/Python/build/EDK2_PROVENANCE.json` (`edk2-stable202602` source pin) and host unit tests (`MdeModulePkg/Application/Loader/tests/`).
   - Push to a fork of `ravynsoft/efiloader` (`git push <fork-remote> macos-bringup`).

## Collaborator Prerequisites (Keep Local, Do Not Commit)

- ravynOS Linux cross-toolchain (`SDK_0.7.0.1` / `Default.xctoolchain` — see `MANIFEST.json` and `DESKTOP.md`)
- Compiled x86-64 test probes under `build/` (compiled from `tools/*-probe.c`; loaded at runtime by `tools/local_probe_cmds.py`)
- QEMU patched with `arm64/docs/qemu-pi5-core-recovery-disk.patch` (based on QEMU `4fc49f46dc95d4a27de2509e7fceb2931e91faeb`)
- Apple macOS media obtained locally (Catalina `19H2`, Monterey `21H1320`, Big Sur `20G165`)
