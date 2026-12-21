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
| Build | mali37, 2026-12-21, `python3 scripts/build-rock3a-metal-bundle.py` on Linux (`e51ab73`) |
| Executable SHA-256 | `ac921203aaf90adc39e759b22115cb6f36fdfc83e57936465f004e5086c222da` |
| CDHashes | arm64 `6306af7920c6cc4dccbd8ef25f58d8c0c1454b72`, arm64e `e4662409a439a20eeb706c0a6c6aac409ad77e4c` |
| Verified | installed on the ROCK 3A with macOS 27.3: login window, 30 min logged in without a hang, load back to idle |
| Change from mali36 | `iconservicesagent` gets no Metal device (icon cache on Apple's CPU renderer; load ~300 → idle in 30 min instead of ~340 for 20+ min) |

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
