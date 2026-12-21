# Prebuilt ROCK 3A Metal plug-in

`rock3a-metal/MalumRock3aMetal.bundle` is the Metal plug-in that runs on the board. It contains the
CPU shader back end (mfcpu) and the Mali-G52 render path (mfmali). A fresh clone can use it directly,
because building it needs a Darwin LLVM and Mesa build
(see [docs/ROCK3A.md](../docs/ROCK3A.md#cpu-shader-back-end-mfcpu)). `./rock3a-image` takes it when
no local build exists under `build/rock3a-metal*/`. It adds the CDHashes from
`rock3a-metal/CDHASHES.txt` to the BOOT trust cache and installs the bundle into
`/Library/GPUBundles`.

| | |
|---|---|
| Build | mali36, 2026-12-21, `python3 scripts/build-rock3a-metal-bundle.py` on Linux |
| Executable SHA-256 | `ca11c141268737cd80186f1b9baad3c3ace57cdb1d40208783d80a9c73a1bd84` |
| CDHashes | arm64 `ed5309cd6af2faaf7dbdb7e9627cf857891d79fe`, arm64e `f408fee2dfd6abbcc2270fa6c19e8ddca45615e9` |
| Verified | installed on the ROCK 3A, WindowServer renders on the Mali-G52 (BOOT mali53, 27.2.1) |

The bundle carries no sealed resources: the signature is the linker's ad-hoc CodeDirectory, and trust
comes from the boot trust cache. Do not re-sign it with `codesign`. Re-signing changes the CDHashes, and
WindowServer then refuses the bundle.

It statically links parts of Mesa (MIT) and LLVM (Apache-2.0 WITH LLVM-exception): see
[licenses/mesa.txt](../licenses/mesa.txt), [licenses/mesa-runtime.txt](../licenses/mesa-runtime.txt) and
[licenses/llvm.txt](../licenses/llvm.txt).

To update it after a new board-verified build:

```bash
python3 scripts/build-rock3a-metal-bundle.py --out build/rock3a-metal/MalumRock3aMetal.bundle
rm -r prebuilt/rock3a-metal/MalumRock3aMetal.bundle
cp -a build/rock3a-metal/MalumRock3aMetal.bundle build/rock3a-metal/CDHASHES.txt prebuilt/rock3a-metal/
```
