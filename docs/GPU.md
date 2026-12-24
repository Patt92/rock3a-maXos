# Mali-G52 GPU on the ROCK 3A

The RK3568's Mali-G52 (Bifrost, arch v7.4, GPU_ID `0x74021000`, one shader core) renders Metal passes for
macOS on the ROCK 3A. There is no Apple GPU driver for it: this project brings its own kernel driver, a
Metal back end that compiles Apple's shaders with Mesa's Bifrost compiler, and a CPU fallback for
everything the GPU path does not cover. This page describes the design and its current state; the
measurements and the bring-up log are in [ROCK3A.md](ROCK3A.md#mali-g52-experimental-boot-arg-rock3a_mali1-default-off).

## Status (2026-12-22, macOS 27.3 and 27.3.1)

| Area | State |
|---|---|
| Kernel driver | Powers and identifies the GPU at boot, MMU address spaces, job submission on slots 0 and 1, fault recovery by soft reset. Polled, no interrupts. |
| WindowServer | Renders on the Mali-G52 from its AIR shaders, login window and session drawn correctly (seen through a PiKVM). |
| Other processes | Since 2026-12-22 every process may use the GPU, each in its own GPU address space. RenderBox passes (two colour targets and a stencil attachment, as SecurityAgent's login window draws them) run on the GPU and match the CPU renderer pixel for pixel at the login window. Passes that need MSAA or depth still run on the CPU. |
| Load | Logged-in idle session: all processes 12 % of one core (114 % with the CPU renderer), load average 0.87. |
| Default | Off after every boot. Turned on per boot (see below); a GPU problem cannot outlive a reboot. |
| Session compare | Logged-in session with knob `C`. Bundle mali54 (2026-12-22): 41 attachment comparisons in Dock processes, 36 identical, five edge differences. Bundle mali55 with the pixel-centre fix (2026-12-23): 36 of 36 identical, see [Open](#open). NotificationCenter's sandbox refuses the GPU client (`0xe00002e2`); it draws on the CPU. |
| Not checked | Long runs, many clients at once, the driver's resource limits, a render target on read-only memory. |

## Turning it on

The kernel driver loads with the boot argument `rock3a_mali=1` (profile `graphics.mali`, default on). The
render path is a second, per-boot switch:

- `/private/tmp/malum_mali_on` (or `MALUM_MALI=1` for one process) turns it on. `/private/tmp` is emptied
  at boot.
- `/private/var/db/malum_mali_off` overrides it.
- Profile `graphics.autostart: true` installs the LaunchDaemon `local.rock3a.mali-autostart`, which creates
  the file at boot and restarts WindowServer once if it already started on the CPU, only at the login
  window.

Turning it on in a running system needs a WindowServer restart, which ends a logged-in session:

```bash
touch /private/tmp/malum_mali_on && launchctl kickstart -k system/com.apple.WindowServer
```

Every pass logs where it ran in `/private/tmp/malum-rock3a-cpu.log` (`GPU: …` or `CPU: … GPU: <reason>`).

## Architecture

```text
WindowServer / app
  Metal (MTLDevice from /Library/GPUBundles/MalumRock3aMetal.bundle)
    malum-metal/rock3a/cpu      mfcpu: CPU shader back end, records passes, fallback renderer
    malum-metal/rock3a/mali     mfmali: compiles pipelines, builds Mali job chains
  IOAccelMalumRock3aMaliClient  user client (malum-kext/rock3a/gpu_mali_client_rk3568.cpp)
    gpu_mali_bo / vm / job      imports process memory, page tables, submit and poll
  Mali-G52 at 0xfde60000
```

### Kernel driver (`malum-kext/rock3a/gpu_mali_*`)

- **Bring-up** (`gpu_mali_rk3568.cpp`): refuses the PVTPLL clock source, ungates `clk_gpu_src`/`clk_gpu`,
  releases the GPU resets, powers PD_GPU through the PMU, then reads `GPU_ID` and refuses anything but a
  G52. Soft reset, the JM quirk, then L2, shader and tiler power-on. Register sources: Linux panfrost and
  the RK3568 power-domain and clock drivers.
- **Clock** (before bring-up): firmware leaves `clk_gpu_src` at CPLL / 2. The board DTB's `gpu_opp_table` has
  600 MHz at 900 mV, 700 MHz at 950 mV and 800 MHz at 1.000 V, which is also every point's maximum.
  - 800 MHz (`raise_clock_fast`): firmware leaves NPLL locked at 1200 MHz but in slow mode (`MODE_CON0[11:10]`
    = 0), so nothing runs from it. Only then the driver sets `vdd_gpu` (RK809 DCDC2) to 1.000 V
    (`rk809::set_vdd_gpu`: exact 12.5 mV selectors up to 1.000 V, read back after the ramp), programs NPLL to
    1600 MHz and selects NPLL / 2 with the GPU clock gated. A measured clock below 760 MHz after bring-up
    switches the GPU to GPLL / 2 and `vdd_gpu` back (`fall_back_to_gpll`).
  - 600 MHz (`raise_clock`), when any 800 MHz step is refused or fails: `vdd_gpu` goes back to the value
    found, and GPLL / 2 is selected with the GPU clock gated if GPLL is locked in integer mode, the result is at
    most 600 MHz and `vdd_gpu` is at least 900 mV. Otherwise the clock stays and the log gives the reason.
  - There is no DVFS. The IORegistry holds `Rock3aMaliGpllHalfHz`, `Rock3aMaliVddUv`, `Rock3aMaliClockRaise`
    (7 = NPLL / 2, 0 = GPLL / 2), `Rock3aMaliMeasuredHz` (the GPU's own cycle counter) and the raw CPLL, NPLL,
    VPLL and `MODE_CON0` registers as firmware left them (`Rock3aCru*`).
  - Board (2026-12-24, one-shot A/B boot, then made the default): 799.6 MHz at 1.000 V, 0 GPU failures in
    17 664 passes, 79 to 81 °C at the login window as at 600 MHz; the login window's first 1920x1080 pass took
    1.84 s, 2.4 s at 600 MHz and 2.9 s at 500 MHz.
- **MMU** (`gpu_mali_vm_rk3568.hpp`): page tables in the `ARM_MALI_LPAE` format panfrost uses on the
  RK3568, 4 KiB pages, a 1 GiB window at GPU VA `0x40000000`. AS0 is the kernel's diagnostic space; AS1
  carries client work, with each client's own tables loaded before each of its chains.
- **Buffers** (`gpu_mali_bo_rk3568.cpp`): a client imports IOSurfaces or address ranges of its own task.
  Memory is wired while imported. A read-only range is wired with `kIODirectionOut`, mapped read-only in
  the kernel and read-only for the GPU. Limits: 48 address spaces, 256 buffers per client, 1024 buffers and
  1 GiB of wired memory in total.
- **Jobs** (`gpu_mali_job_rk3568.hpp`): fragment jobs on slot 0, vertex, tiler and compute jobs on slot 1,
  chosen from the first job header. Completion is polled from `JOB_INT_RAWSTAT`; the RK3568 has no GIC SPI
  path in this port yet. An MMU page or bus fault ends the job as panfrost's IRQ thread does; a slot that
  does not stop triggers a soft reset and power-up. A slot that still cannot be stopped marks the driver
  wedged: memory is then leaked rather than freed under a running job.
- **Access**: any process may open the client for itself (selectors 0 and 7–11); the diagnostic stages, the
  clock divider and the M3 page pool are root-only. The class name starts with `IOAccel` because
  WindowServer's sandbox opens only such user clients.
- **Cache maintenance**: the GPU is not coherent. The kernel cleans and invalidates the first job header;
  the plug-in maintains everything else from EL0 with `DC CIVAC` (macOS's `sys_dcache_flush` was not
  enough on this core).

### Metal back end (`malum-metal/rock3a/mali/`)

- **Pipelines** (`mfmali_pipe.c`, `mfmali_nir.c`): AIR → NIR (`malum-air2v3d`), buffer bindings lowered to
  64-bit global addresses from the push uniforms, then Mesa's Bifrost compiler with the G52 r1 model
  (`pan_get_model(0x74021000)`). Draw sysvals, texture queries and FAU constants come from the push
  uniforms. Compiles run on a background thread (WindowServer's drawing thread is never blocked by the
  compiler) and inside a guard that turns a compiler trap or fault into a CPU fallback.
- **Passes** (`mfmali_draw.c`, `mfmali_pass.c`, `mfmali_frag.c`): at pass end the recorded draws become one
  vertex+tiler chain and a fragment job. Load actions are a preload draw from the attachment, clears use
  the tile buffer clear. A pass that loads its target is bounded to the tiles its draws can touch (scissor
  cut to the triangles' extent), so a blinking caret no longer rewrites the whole 1080p target. A pass
  may have up to four colour targets (each with its own blend descriptor and write mask) and a stencil
  attachment that is cleared or undefined at the start and not stored: the stencil buffer exists only in
  the tile buffer. Stencil test and operations come from the draw's state; two-sided stencil is refused.
- **Fragment position**: a fragment function's `[[position]]` input is read as the frag coord (pixel
  centre, `LD_VAR_SPECIAL` for z and 1/w), not as a varying; on v7 the position is no vertex output.
- **Descriptors** (`mfmali_desc.c`, `mfmali_blend.c`): linear 2D and 3D textures, samplers, BGRA/RGBA8,
  RGBA16Float, 10-bit and integer formats. Fixed-function blending where the hardware allows it, Mesa's
  blend shaders otherwise (RGBA16Float). Framebuffer fetch reads the tile buffer (`load_tile_pan`).
- **Memory** (`mfmali_dev.c`): shader code, per-pass descriptors, a 4 MiB tiler heap and a 4 MiB spill
  stack are process memory imported once. Metal buffers and textures are imported on first use and evicted
  LRU. No-copy buffers (the 33 MB 4K wallpaper) are bound in place, falling back to a read-only import.
- **Shader cache** (`mfmali_cache.c`): QuartzCore's uber shader `fixed_vert_lph_gen/fixed_frag_lph_cpf`
  (62 210 NIR instructions) takes 20 s and 520 MB to compile and froze the board when compiled there.
  Precompiled programs ship in the bundle (`Contents/Resources/mali-cache/<key>.bin`, key = BLAKE3 over the
  compile inputs and the NIR before the Bifrost back end). A program is used only when its key matches;
  otherwise the shader stays on the CPU. Host and board NIR must come from a clang build of Mesa.
- **User cache** (`mfmali_cache.c`, 2026-12-23): what the board compiles itself is kept in
  `$(getconf DARWIN_USER_CACHE_DIR)malum-mali` (WindowServer: below its own subdirectory `WindowServer`), mode
  0700, every file with a BLAKE3 checksum. `.bin` files are single stages under the key above; `.prog` files are
  whole pipelines under a key of the caller's input and the bundle's LC_UUID, so a hit skips the AIR
  translation too (3 ms instead of 1–2 s per QuartzCore pipeline). The CPU program of such a pipeline is made
  only when the CPU draws it, or in the background for the pass bounds (`mfcpu_pipeline.c`). A new bundle
  builds each pipeline once more, but from the `.bin` stages. Deleting the directory is safe.

  | WindowServer start at the login window | pipelines built on the board | passes on the CPU | GPU failures |
  |---|---|---|---|
  | empty cache (mali56) | 60, 104 s | 54 | 0 |
  | stages cached (mali56) | 59, 49 s | 54 | 1 (500 ms limit) |
  | whole pipelines cached (mali57), after a reboot | 0 | 0 of 9984 | 0 |

  | logged-in session, after starting up (mali57) | 123, 879 s of one core | 270 of 40 690, all of them while compiling | 0 |

  The session's own blur and glass specialisations (`variable_blur_*`, `downsample_blur_*`, `sdf_filter_*`)
  are not among the precompiled entries and are compiled on the board (seconds each); with the user's cache a
  process that starts later finds them. QuartzCore's function bitcodes do not carry the constants an
  application resolves, so compiling them the way WindowServer does needs constants from a pipeline the board
  dumped (`/private/tmp/mfair`, knob `X`).

  The last row is WindowServer's first start with your desktop picture. Its blur and glass specialisations are
  not among the precompiled entries and take seconds each; after that the session was idle at load below 1.
  Compiling in the background keeps that start usable (`kill -STOP`ping WindowServer and waiting for the
  threads ended them all: the load average fell from 145 to 0.9).

### What still runs on the CPU

A pass goes to the GPU only if every draw in it is supported; otherwise the whole pass is drawn by mfcpu
and the reason is logged. Not on the GPU yet: MSAA, depth attachments, a stencil attachment that is
loaded or stored, two-sided stencil, more than four colour targets, fragment functions that write depth
or stencil, shaders above 10 000 NIR instructions without a cache entry, pipelines created after the
shader-code region is full (code is never freed). A pipeline whose GPU program is still being compiled
in the background is drawn by the CPU until the program is ready.

## Findings that cost the most time

| Symptom | Cause |
|---|---|
| Boot crash after the first GPU job | Freeing memory whose uncached Device alias was still mapped (no unmap KPI). Pools now use cached memory with explicit maintenance. |
| Tiler `DATA_INVALID_FAULT` | The G52's tiler supports 2 hierarchy levels (`TILER_FEATURES 0x209`); mask `0x82` as in panfrost. |
| `OUT_OF_MEMORY` in the tiler | Heaps below 2 MiB are too small. |
| Compiler trap in `bi_emit_alu` | NIR still carried air2nir's compiler options, so `fsub` reached Bifrost. Bifrost's options are now set per shader. |
| WindowServer's client denied (`0xe00002e2`) | Sandbox prefix rule: the class is now `IOAccelMalumRock3aMaliClient`. |
| IMPRECISE_FAULT `0x5b` / `0x51` in 36 % of glass passes | Mesa compiled with no GPU model, assumed v7.0 and emitted `CLPER_OLD`, which the v7.4 core rejects. With the G52 r1 model: 2800 passes, 0 failures. |
| `0x5b` with sampler 16 | Constexpr samplers sat above the sampler table Mesa sizes from the used textures; moved below 16. |
| Grey login wallpaper | Not a GPU bug: SecurityAgent decoded the 4K HEIC in software after the only full-screen pass. The image now ships a PNG in `/var/db/Wallpapers/<uid>/`. |
| RenderBox strokes (the login clock's digits) missing on the GPU | The stroke vertex function declares `[[vertex_id]]` as `ushort`; air2nir put the 32-bit id into its 16-bit arithmetic (invalid NIR). Bifrost then doubled the 16-bit constants (`corner < 2` became `< 0x20002`), every stroke quad collapsed to no area. Built-in integer inputs are now cast to the declared type (`tests/graphics/air-unit/vertex_id_ushort.ll`). |
| RenderBox plane draws wrote nothing on the GPU | The fragment `[[position]]` input was a varying filled with a constant, so the function saw position 0 and failed its bounds test. WindowServer's shaders use the position only for dither noise, which hid it. Now read as the frag coord. |
| Exception `0x04` on full-screen passes, then up to 67 s for the same pass on the CPU | TERMINATED: the driver hard-stopped the job at its own limit of 100 ms. The limit is now 10 s, and the waiting thread sleeps after 1 ms of polling (`gpu_mali_job_rk3568.hpp`); 0 failures in 16 000 passes. |
| WindowServer at 85–115 % while idle | First the Pi's hand-written rasteriser, then a 33 MB copy of the wallpaper per pass; fixed by the AIR path for every pipeline and in-place no-copy buffers. |

## Tools and tests

- Host tests: `tests/rock3a_gpu_driver.cpp`, `rock3a_gpu_job_driver.cpp` and `rock3a_gpu_vm_driver.cpp`
  model CRU, PMU, GPU, MMU and job slots (run by `bash scripts/check-rock3a.sh`). `mali_frag_test.c`
  (`python3 scripts/build-rock3a-mali-m3.py --out DIR fragtest`) checks pass bounds in the descriptors.
- Milestone generators M3–M9 (`mali_m*.c`, `build-rock3a-mali-m3.py --out IMG m3|m5|…|m9`) build job images
  on the host; the board tool `rock3a-mali` (`scripts/build-rock3a-mali-tool.py`) runs them and compares
  every byte, M9 against the CPU renderer.
- `mali_pipe_survey.c` compiles real macOS shaders on the host, produces shader-cache entries and prints
  the NIR behind a cache key. `mali_decode.c` decodes pass dumps.
- On the board: pass dumps `/private/tmp/mfmali-fail-N.bin`, framebuffer shots with
  `touch /private/tmp/malum_shot` (`scripts/rock3a-shot-to-png.py`; the shot also logs that pass and the
  next 48 passes of any size with their draws, to follow one frame), diagnostic letters in
  `/private/tmp/malum_mali_knobs` (`mfmali_dev.h`; the file is re-read when it changes). Letter `C` draws
  every pass of at most 512x512 with a second colour target or a stencil attachment on the GPU and again on
  the CPU, logs the differing pixels (`CMP:` lines), keeps the CPU's result and names the first draw that
  differs in the first three such passes of a process (`TestRock3aCompareKnob`). Letter `X` writes
  every pipeline's AIR to `/private/tmp/mfair` for the host survey.
- The user's cache on the board (`<DARWIN_USER_CACHE_DIR>/malum-mali`) holds whole pipelines (`.prog`) and
  single stages (`.bin`), keyed by the bundle's LC_UUID. The host survey writes the same files:
  `MFMALI_USER_CACHE=DIR MFMALI_BUILD_ID=<id> mali_pipe_survey AIRDIR PIPE.bin REPORT` for pipelines and
  `MFMALI_CACHE_DIR=DIR MFMALI_NIR_LIMIT=1000000` for stages. The pipelines go to `DIR/malum-mali`
  (`TestRock3aMaliCacheCommands`); a new bundle's identity (`llvm-otool -l … | grep uuid`) needs the pipelines built
  once more.
- Host: `BIFROST_MESA_DEBUG=shaders,internal` with `mali_pipe_survey` prints the lowered NIR and the
  Bifrost assembly of a dumped pipeline; that is how the doubled constants were found.
- `tests/metal/rock3a_mfcpu_probe.m` renders the same passes with the GPU path off and on and compares
  every pixel.

## Building

- Host Mesa with the panfrost tools: `python3 scripts/build-rock3a-mesa.py --target host` (forces clang).
- Darwin library: `python3 scripts/build-rock3a-mali-darwin.py --sdk build/MacOSX.sdk`.
- Bundle: `python3 scripts/build-rock3a-metal-bundle.py` (`--mali-cache DIR` to include cache entries). A
  fresh clone can use the committed bundle in [prebuilt/](../prebuilt/README.md) instead.

A kernel or bundle change reaches the board through a new BOOT, because the bundle's CDHashes are in the
BOOT trust cache. Try risky kernel changes as a [one-shot A/B boot](ROCK3A.md#risky-boot-changes-one-shot-ab-boot).

## Open

- WindowServer's clears (`MTLLoadActionClear` of a render target) were filled pixel by pixel on the CPU
  (`fill_texture`): the Pi's V3D compositor clear (`rv_gpu_clear`) is off on the ROCK. Since 2026-12-24 the
  encoder keeps the clear (`rv_ws_clear_now`) and the first AIR pass into the target takes it as its load
  action; every other writer clears on the CPU first. Board (bundle mali70, the same sequence of three
  Apple-menu openings and a new Finder window, `sample WindowServer 20 1`): 1143 busy samples, 69 % of them
  in the CPU clear, before; 643 and 3 % after. 100 of those 643 were `open()` of the knob file, once per
  `mfmali_knob` call; since bundle mali71 `mfmali_knob.c` reads it at most once a second (0 samples in
  `open` at the login window). The largest share left is `mfmali_cache_flush` (158 of 310 busy samples at
  the login window, 2026-12-24).
- Job completion is polled: 1 ms with `kpi_IODelay` steps, then one look per `kpi_IOSleep(1)`. GIC SPI
  interrupts would remove the rest of the polling.
- Knob `C` crashed WindowServer from commit `8bd5a82` until the evening of 2026-12-23: its "keep the GPU's
  result for a later check" (`compare_save`) wrote through an array it never allocated, at the first pass
  of a process with knob `C` on. The comparison is back at its state of `10fa811`; a crash report with
  `compare_save` or `mfcpu_pass_drop_draws` on top comes from a bundle of that time.
- RenderBox edge differences between GPU and CPU in a logged-in session (knob `C`, dumps of 2026-12-22):
  - `plane__vertex/fpba2ja11dheja4`, 160x160 RGBA16Float, scissor 148x148: the GPU writes the last column
    and row inside the scissor (293 pixels at x = 147 and y = 147), the CPU leaves them untouched.
  - `plane__vertex/foba2fmda10feja4` and `plane__vertex/fmba15feja4`, 128x128 BGRA8 (the Dock's calendar
    digits): 427 and 2270 pixels at glyph edges differ by up to 12 % of full scale.
  - `viba10la3dheja4/fiba10la3dheja4` (instanced triangles into the RG16Float target): a few pixels at the
    four corners of a rounded rectangle.
  - Cause of the first case (2026-12-23): on the GPU `[[position]]` was the integer pixel coordinate,
    0.5 px up and left of Metal's pixel centre. Bifrost's `nir_lower_frag_coord_to_pixel_coord` expects the
    centre already added (panvk does that with `nir_lower_wpos_center`); `mfmali_pipe.c` did not. The shader
    is RenderBox's `filter_distance`: it samples a distance texture at p ± d and writes 0 when one of the
    four points lies outside fixed bounds. With p half a pixel too small, column and row 147 passed on the
    GPU. The CPU's result (columns 1–146, symmetric) is the right one. Fixed in `lower_special_input`
    (+0.5 in x and y; the GPU path is single-sampled); host check
    `TestRock3aMaliFragmentPosition` (fails without the fix). WindowServer's uber shader reads the position
    too, so its cache entries were rebuilt (`build/mali-cache-274`, bundle mali55).
  - Session compare with bundle mali55 (2026-12-23 01:25–01:32, knob `C`): 18 passes of
    `com.apple.dock.extra` (36 attachment comparisons, among them the 160x160 filter passes and the 128x128
    calendar digits), all with 0 differing pixels (largest difference 3/1000). DockHelper did not draw a
    compared pass this time, so the corner case is not checked.
  - Ruled out on the board: the framebuffer descriptor's tie-break rule. With an axis-aligned quad whose
    right and bottom edges run through pixel centres (x, y = 31.5), all four rule values and both windings
    gave the top-left result (31×31 pixels), the same as the CPU's rasteriser.
- NotificationCenter cannot open the GPU client from its sandbox (`0xe00002e2`) and draws on the CPU.
- Textures of format 20 (R16Unorm, the 3840x2160 desktop picture) and 110 (RGBA16Unorm, 128x128 with 5 mip
  levels, 384x384) put every 1080p pass that used them on the CPU. 20, 60 (RG16Unorm) and 110 are now mapped in
  `mfmali_desc.c`. Host-tested; the login window does not use them, a logged-in session is not yet checked.
- Line primitives (`primitive 1`, single draws in 64 pixel high passes) are drawn on the CPU.
- A change in air2nir or in the NIR passes changes the cache key of the uber shader; its entries must
  then be rebuilt on the host from the board's `/private/tmp/mfmali-pipe-N.bin` (knob `X`'s dumps), or
  WindowServer draws those passes on the CPU. The committed
  `prebuilt/` bundle (mali45) matches its own cache; a bundle built from the current source needs the
  entries rebuilt after the fragment-position change.
