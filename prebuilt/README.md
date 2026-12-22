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
| Build | mali45, 2026-12-22, `python3 scripts/build-rock3a-metal-bundle.py --mali-cache DIR` on Linux (`1206b06`) |
| Executable SHA-256 | `65f7c67e405068fd1eaac111a751db2bb56379246a3bb42f2117b71ba3be663c` |
| CDHashes | arm64 `2d3530b5a95e0d7b37482ebc8ede2572770299c5`, arm64e `3c7b17608dbd34def9fa60bd04026d1a95f16e9e` |
| Verified | installed on the ROCK 3A with macOS 27.3 and a BOOT from the same source state: login window with the wallpaper, a session with System Settings and App Store drawn correctly, WindowServer idle at 0.29 s CPU in 120 s |
| Change from mali37 | WindowServer draws every pipeline from its AIR on the Mali-G52, no-copy buffers are bound in place (needs the kernel's read-only import, same commit), passes are bounded to what they change, and QuartzCore's largest shader comes from the shader cache below |

The bundle's two kinds of files:

- `Contents/MacOS/MalumRock3aMetal`: built from this repository's sources and statically linked Mesa and
  LLVM. No Apple code is linked in.
- `Contents/Resources/mali-cache/<key>.bin`: three precompiled Mali-G52 programs for QuartzCore's
  `fixed_vert_lph_gen` / `fixed_frag_lph_cpf` (render targets RGBA16Float and BGRA8). They are machine code
  that this project's host tool (`malum-metal/rock3a/mali/mali_pipe_survey.c`) compiled from the shader
  bitcode in macOS 27.3's (26C62) `QuartzCore.framework/.../default.metallib`, with the constants
  WindowServer uses; the shaders themselves are Apple's. They are in Git by the maintainer's decision of
  2026-12-22, because the Bifrost compiler needs 20 s and 520 MB for one of them and froze the board. A
  program is used only if its key (the shader's NIR, the compile inputs) matches; on any other macOS build
  it is ignored and that shader runs on the CPU. Deleting the directory has the same effect and nothing
  else. Whether the keys match on 27.3.1 is not checked. How they are made:
  [docs/ROCK3A.md](../docs/ROCK3A.md) ("Shader cache for QuartzCore's uber shader").

The bundle's resources are not sealed: the signature is the linker's ad-hoc CodeDirectory over the
executable, and trust comes from the boot trust cache. The cache files therefore do not change the CDHashes. Do not re-sign it with `codesign`. Re-signing changes the CDHashes, and
WindowServer then refuses the bundle.

It statically links parts of Mesa (MIT) and LLVM (Apache-2.0 WITH LLVM-exception): see
[licenses/mesa.txt](../licenses/mesa.txt), [licenses/mesa-runtime.txt](../licenses/mesa-runtime.txt) and
[licenses/llvm.txt](../licenses/llvm.txt).

To update it after a new board-verified build:

```bash
python3 scripts/build-rock3a-metal-bundle.py --out build/rock3a-metal/MalumRock3aMetal.bundle --mali-cache DIR
git rm -r prebuilt/rock3a-metal/MalumRock3aMetal.bundle
cp -a build/rock3a-metal/MalumRock3aMetal.bundle build/rock3a-metal/CDHASHES.txt prebuilt/rock3a-metal/
```
