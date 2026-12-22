#!/usr/bin/env python3
"""Build the Mali-G52 image generators (malum-metal/rock3a/mali/) on the host and run one of them.

  m3  mali_m3_compute: a NIR kernel built in C, for `rock3a-mali m3|m4`.
  m5  mali_m5_air: a Metal kernel from AIR bitcode, with the CPU back end's result as the expected output;
      also needs `scripts/build-rock3a-mfcpu.py` (host libmfcpu.a) and the system LLVM 23.
  m6  mali_m6_clear: a fragment job clearing a BGRA8 render target (first render pass).
  m7  mali_m7_draw: vertex + tiler + fragment jobs drawing two triangles (first draw; IOSurface path only).
  m8  mali_m8_texture: a textured quad with premultiplied source-over blending (IOSurface path only).
  m9  mali_m9_skylight AIRDIR: SkyLight's SimpleVertex + SimpleTextureFragment from AIR, the expected image
      rendered by mfcpu (needs the host libmfcpu.a like m5; IOSurface path only).
  survey AIRDIR VS FS [VS FS ...]: mali_pipe_survey compiles function pairs with the plug-in's mfmali_pipe.c;
      --out is the report (needs the host libmfcpu.a like m5).
  decode DUMP.bin: mali_decode prints pandecode's view of a pass the plug-in dumped after a GPU failure
      (/private/tmp/mfmali-fail-N.bin); --out is the report.

Uses the patched Mesa 26.3.2 tree and the full NIR archive of `scripts/build-rock3a-mesa.py --target host`
(build/mfcpu/host/{mesa,lib/libmalum_nir.a}); configures a second Mesa build with `-Dtools=panfrost` in
build/mesa-pan-host for the panfrost compiler, genxml v7 and pandecode, then links the generator and writes
the image. The generator prints the Bifrost disassembly and pandecode's decoding of the job chain.
Usage: build-rock3a-mali-m3.py --out IMAGE [m3 | m5 FILE.bc FUNCTION GX GY GZ PARAMS_HEX | m6 | m7 | m8 | m9 AIRDIR
       | survey AIRDIR VS FS ... | decode DUMP.bin]
"""
import argparse
import json
import os
import shlex
import subprocess as sp
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / 'build/pytools/bin'
TREE = ROOT / 'build/mfcpu/host/mesa'
NIR = ROOT / 'build/mfcpu/host/lib/libmalum_nir.a'
BUILD = ROOT / 'build/mesa-pan-host'
MALI = ROOT / 'malum-metal/rock3a/mali'
AIR = ROOT / 'malum-air2v3d/runtime'
MFCPU = ROOT / 'build/mfcpu/host/lib/libmfcpu.a'
OPTIONS = ['-Dc_args=-fPIC', '-Dcpp_args=-fPIC', '-Dbuildtype=debugoptimized', '-Db_ndebug=true',
           '-Dvulkan-drivers=', '-Dgallium-drivers=', '-Dllvm=disabled', '-Dplatforms=', '-Dglx=disabled',
           '-Degl=disabled', '-Dgbm=disabled', '-Dopengl=false', '-Dgles1=disabled', '-Dgles2=disabled',
           '-Dvulkan-layers=', '-Dtools=panfrost', '-Dpanfrost-rust=false', '-Dzstd=disabled', '-Dexpat=disabled',
           '-Dxmlconfig=disabled', '-Dlibunwind=disabled', '-Dlmsensors=disabled', '-Dvalgrind=disabled',
           '-Dbuild-tests=false', '-Dvideo-codecs=', '-Dperfetto=false', '-Dshared-glapi=disabled']
PAN = 'src/panfrost'
LIBS = [f'{PAN}/compiler/libpanfrost_compiler.a', f'{PAN}/compiler/bifrost/libpanfrost_bifrost.a',
        f'{PAN}/compiler/midgard/libpanfrost_midgard.a', f'{PAN}/genxml/libpanfrost_decode.a',
        *(f'{PAN}/genxml/libpandecode-arch-v{v}.a' for v in (4, 5, 6, 7, 9, 10, 11, 12, 13, 14)),
        f'{PAN}/compiler/bifrost/libpanfrost_bifrost_disasm.a',
        f'{PAN}/compiler/bifrost/valhall/libpanfrost_valhall_disasm.a',
        f'{PAN}/compiler/midgard/libpanfrost_midgard_disasm.a', f'{PAN}/model/libpanfrost_model_lib.a',
        f'{PAN}/shared/libpanfrost_shared.a', f'{PAN}/lib/libpan-format-v7.a', f'{PAN}/lib/libpan-arch-v7.a',
        f'{PAN}/lib/libpanfrost_lib.a']


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--out', type=Path, required=True)
    ap.add_argument('tool', nargs='?', default='m3', choices=('m3', 'm5', 'm6', 'm7', 'm8', 'm9', 'survey', 'decode', 'fragtest'))
    ap.add_argument('tool_args', nargs='*')
    args = ap.parse_args()
    if args.out.exists():
        raise SystemExit(f'{args.out} exists')
    if not (TREE / 'meson.build').is_file() or not NIR.is_file():
        raise SystemExit('run scripts/build-rock3a-mesa.py --target host first')
    # clang like the plug-in's Darwin build (see build-rock3a-mesa.py: argument evaluation order)
    env = dict(os.environ, PATH=f'{TOOLS}:{os.environ["PATH"]}', CC='clang', CXX='clang++')
    if not (BUILD / 'build.ninja').is_file():
        sp.run([TOOLS / 'meson', 'setup', BUILD, TREE, '--wrap-mode=nodownload', *OPTIONS], env=env, check=True)
    sp.run([TOOLS / 'ninja', '-C', BUILD, f'{PAN}/genxml/v7_pack.h', *LIBS], env=env, check=True)
    # Include paths and configuration defines of a PAN_ARCH 7 panfrost source, minus PAN_ARCH itself.
    entry = next(e for e in json.loads((BUILD / 'compile_commands.json').read_text())
                 if e['file'].endswith('pan_desc.c') and 'arch-v7' in e['output'])
    flags = []
    for a in shlex.split(entry['command']):
        if a.startswith('-I'):
            path = Path(a[2:])
            flags.append('-I' + str(path if path.is_absolute() else BUILD / path))
        elif a.startswith('-D') and not a.startswith('-DPAN_ARCH'):
            flags.append(a)
    work = ROOT / 'build/mali-m3'
    work.mkdir(exist_ok=True)
    m5 = args.tool in ('m5', 'm9', 'survey') # AIR input and the mfcpu reference
    if m5 and not MFCPU.is_file():
        raise SystemExit('run scripts/build-rock3a-mfcpu.py first')
    extra = [f'-I{AIR}', f'-I{ROOT}/malum-metal/rock3a/cpu', f'-I{ROOT}/malum-metal/v3d',
             '-I' + sp.check_output(['llvm-config', '--includedir'], text=True).strip()] if m5 else []
    main_src = {'m3': 'mali_m3_compute.c', 'm5': 'mali_m5_air.c', 'm6': 'mali_m6_clear.c',
                'm7': 'mali_m7_draw.c', 'm8': 'mali_m8_texture.c', 'm9': 'mali_m9_skylight.c',
                'survey': 'mali_pipe_survey.c', 'decode': 'mali_decode.c',
                'fragtest': 'mali_frag_test.c'}[args.tool]
    sources = [MALI / 'mfmali_job.c', MALI / main_src]
    if args.tool == 'survey':
        sources += [MALI / 'mfmali_pipe.c', MALI / 'mfmali_cache.c', MALI / 'mfmali_desc.c']
    if m5:
        sources.append(MALI / 'mfmali_nir.c')
    if args.tool in ('m6', 'm7', 'm8', 'm9', 'fragtest'):
        sources += [MALI / 'mfmali_frag.c', TREE / 'src/panfrost/lib/pan_samples.c',
                    TREE / 'src/panfrost/lib/pan_util.c']
    objects = []
    for src in sources:
        obj = work / (src.stem + '.o')
        sp.run(['clang', '-std=gnu11', '-O1', '-Wall', '-Wextra', '-Wno-unused-parameter', '-Wno-unused-function',
                '-Wno-missing-field-initializers', '-Wno-sign-compare', f'-I{MALI}', *flags, *extra,
                *(['-DMFMALI_SURVEY'] if args.tool == 'survey' else []), '-c', src,
                '-o', obj], check=True)
        objects.append(obj)
    exe = work / Path(main_src).stem
    libs = [MFCPU, NIR, '-lLLVM-23'] if m5 else [NIR]
    sp.run(['clang++', '-o', exe, *objects, '-Wl,--start-group', *(BUILD / lib for lib in LIBS), *libs,
            '-Wl,--end-group', '-lm', '-lpthread', '-lz'], check=True)
    sp.run([exe, *args.tool_args, args.out], check=True)

if __name__ == '__main__':
    main()
