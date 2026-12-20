# Graphics compatibility test

**Environment:** genuine macOS Catalina 10.15.7 userspace on the source-built ravynOS Darwin 19.6 kernel, stock VMware Workstation Pro. The guest display path is VMware's firmware GOP framebuffer at 1024x768; VMware SVGA3D is disabled and not working in this profile.

## Native OpenGL/CGL matrix

`tools/gl-context-matrix.c` is a small native x86_64 Catalina binary. Build reproducibly with `tools/build-gl-context-matrix.py`; the pinned local clang/ld64 and ravynOS SDK paths, full command, environment, source hash, binary size and SHA256 are recorded in `logs/gl-context-matrix-build.json`.

It resolves public CGL/OpenGL entry points in the guest and exercises both offscreen rendering and the pixel-format cases relevant to VLC. Native process exit status was 0. Guest transcript is `logs/apple-gl-context-read3-output.txt`; it reports:

- Default and software-allowed contexts: pixel-format selection, context creation and make-current all return 0; renderer is `Apple Software Renderer`.
- Both cases create a complete framebuffer object and draw/read back the expected red pixel (`255,0,0,255`) with no GL error.
- An accelerated-required pixel format returns CGL error `10002`, no format present, `invalid pixel format`.
- The exact CAOpenGLLayer-style accelerated/no-recovery request used by VLC also returns `10002` with no format.
- Guest transcript MD5: `b26695f393dc3a93f8061d4cf3404bef`. Transferred native executable MD5: `39376b181dfdfa6d16f4d2244504e21f` (build SHA256 in the JSON manifest).

This verifies a functioning *software* OpenGL path and a concrete failure at accelerated pixel-format negotiation. It does not demonstrate VMware GPU acceleration, Metal, or general OpenGL compatibility. Chess' 3D board works through Apple's software renderer; Grapher 3D remains black.

## Application consequence

The independently tested official VLC 3.0.24 Intel build launches and opens the test movie, but displays a black frame. It reports 262 decoded blocks and zero displayed frames. Its verbose log reports failure to create a CGL context / initialize the macOS OpenGL view. Forcing software video decoding does not repair the output path. The app and test evidence, versions, checksums and reproduction steps are in [VLC-TEST.md](VLC-TEST.md).

This matches the CGL matrix: ordinary software contexts work, while the accelerated pixel formats VLC requests are unavailable. The exact VLC 3.0.24 macOS `macosx.m` source independently requests `NSOpenGLPFAAccelerated` and `NSOpenGLPFANoRecovery`; its `caopengllayer.m` source requests the corresponding CGL attributes. Thus trying the other built-in macOS output still requires an accelerated context. The installed bundle's inspected output modules include both `libvout_macosx_plugin.dylib` and `libcaopengllayer_plugin.dylib`; `--vout=macosx` was actually tested and also failed context creation. Source snapshots and SHA256 values are recorded in `logs/vlc-source-analysis.json`. This evidence supports the observed VLC failure; it does not prove every VLC issue or every black 3D view has the same cause.

## VMware driver research

The local VMsvga2 repositories are historical macOS guest-driver sources. Their code includes VMware SVGA3D / IOAccelerator components, but the old GLD integration references legacy Apple GMA950 renderer components and is not a ready Catalina driver transplant. The project's own [VMsvga2 wiki](https://sourceforge.net/p/vmsvga2/wiki/Home/) says the project is inactive and VMwareGfx became the maintained replacement starting with Fusion 7. No driver has been installed or claimed working here. Source revisions and provenance: `src/VMsvga2`, `src/VMSvga2ForHighSierra`, and `logs/vmware-graphics-sources.json`.

## Practical next step

Keep this software-rendered path as the known-good diagnostic baseline. Investigate the guest-facing VMware SVGA/IOGraphics user-client ABI and compare it against source-compatible drivers before attempting acceleration. Any candidate must be tested in a disposable cloned profile; keep the current Catalina desktop and GOP path recoverable. If no viable renderer exists, prioritize responsive software-rendered apps and explicitly track accelerated apps such as VLC as unsupported.

