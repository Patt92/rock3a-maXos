"""The ROCK 3A CPU shader back end (malum-metal/rock3a/cpu/mfcpu_*.c) on the Linux host.

Runs the tools scripts/build-rock3a-mfcpu.py builds against real macOS 27.2.1 shaders
(build/mfcpu/air, extracted from the IPSW's metallibs):
  - mfcpu_render_test: RenderBox and SkyLight pipelines drawn through mfrp_* and checked per pixel
    (opaque, blended, 4x MSAA with resolve, textured with a vertex descriptor), plus every RenderBox
    fragment function drawn once;
  - alu_equiv_test: the native ALU loops against NIR's constant evaluator, bit for bit;
  - mfcpu_survey: every AIR function translated, compiled and run once.
Skipped when the host build or the extracted shaders are missing (they need the IPSW and LLVM).
"""
from pathlib import Path
import os
import shutil
import shlex
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
BIN = ROOT/'build/mfcpu/host/bin'
AIR = ROOT/'build/mfcpu/air'


@unittest.skipUnless((BIN/'mfcpu_render_test').exists() and (AIR/'renderbox').is_dir(),
                     'mfcpu host build or extracted shaders missing (scripts/build-rock3a-mfcpu.py)')
class TestRock3aMfcpu(unittest.TestCase):
    def test_render_path_pixels(self):
        r = subprocess.run([BIN/'mfcpu_render_test', AIR/'renderbox', '--all'], capture_output=True, text=True,
                           timeout=600, env={'MFCPU_LOG': ''})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('ALL PASS', r.stdout)
        self.assertNotIn('FAIL ', r.stdout)

    def test_native_alu_matches_nir(self):
        """The native ALU loops in mfcpu_alu.c give the same bits as NIR's constant evaluator."""
        r = subprocess.run([BIN/'alu_equiv_test'], capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('ALL PASS', r.stdout)

    def test_every_shader_runs(self):
        out = ROOT/'build/mfcpu/survey/mfcpu_survey.txt'
        out.parent.mkdir(parents=True, exist_ok=True)
        dirs = sorted(str(d) for d in AIR.iterdir() if d.is_dir())
        r = subprocess.run([BIN/'mfcpu_survey', out, *dirs], capture_output=True, text=True, timeout=600)
        self.assertEqual(r.returncode, 0, r.stderr)
        last = r.stdout.strip().splitlines()[-1]
        translated, compiled, ran = (int(w) for w in last.replace(',', '').split() if w.isdigit())
        self.assertGreater(translated, 300, last)
        self.assertEqual((compiled, ran), (translated, translated), last)


@unittest.skipUnless((BIN/'air_dump').exists() and shutil.which('llvm-as'),
                     'mfcpu host build or llvm-as missing (scripts/build-rock3a-mfcpu.py)')
class TestRock3aAirSystemValues(unittest.TestCase):
    def test_ushort_vertex_id_is_narrowed(self):
        """A [[vertex_id]] declared ushort is read as 16 bits: with the 32-bit system value in its 16-bit
        arithmetic the Mali compiler doubled the constants (vid & 3 < 2 became < 0x20002) and RenderBox's
        stroke quads had no area."""
        with tempfile.TemporaryDirectory() as tmp:
            bc = Path(tmp)/'vertex_id_ushort.bc'
            subprocess.run(['llvm-as', ROOT/'tests/graphics/air-unit/vertex_id_ushort.ll', '-o', bc], check=True,
                           capture_output=True, text=True)
            r = subprocess.run([BIN/'air_dump', bc, 'vid_corner'], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        lines = r.stdout.splitlines()
        vid = next(l.split()[1] for l in lines if '@load_vertex_id' in l)
        narrowed = next((l.split()[1] for l in lines if f'= u2u16 {vid}' in l and l.split()[:1] == ['16']), None)
        self.assertIsNotNone(narrowed, r.stdout)
        for l in lines:
            if ' = ' in l and vid in l.split(' = ', 1)[1].replace(',', ' ').split():
                self.assertIn('u2u16', l, 'the 32-bit vertex id is used directly: ' + l)
        self.assertTrue(any(l.split()[:1] == ['16'] and f'= iand {narrowed}' in l for l in lines), r.stdout)


SURVEY = ROOT/'build/mali-m3/mali_pipe_survey'


@unittest.skipUnless(SURVEY.exists() and shutil.which('llvm-as'),
                     'Mali host survey or llvm-as missing (scripts/build-rock3a-mali-m3.py survey)')
class TestRock3aMaliPrograms(unittest.TestCase):
    fragment = ROOT/'tests/graphics/air-unit/frag_position.ll'

    def survey(self, tmp, **env):
        for source, function in ((ROOT/'tests/graphics/air-unit/vertex_id_ushort.ll', 'vid_corner'),
                                 (self.fragment, 'frag_position')):
            subprocess.run(['llvm-as', source, '-o', Path(tmp)/f'{function}.bc'], check=True, capture_output=True,
                           text=True)
        report = Path(tmp)/'report.txt'
        r = subprocess.run([SURVEY, tmp, 'vid_corner', 'frag_position', report], capture_output=True, text=True,
                           timeout=120, env={'MFCPU_LOG': '-', **env})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('vid_corner/frag_position: ok', report.read_text())
        self.output = r.stdout + r.stderr
        return report.read_text(), self.output.count('precompiled program from the shader cache')

    def test_16_bit_unorm_textures(self):
        """R16, RG16 and RGBA16Unorm textures are drawn on the GPU: the 10-bit 4K desktop picture (format 20) and
        128x128 pictures with mip levels (110) put every 1080p pass on the CPU (2026-12-23)."""
        with tempfile.TemporaryDirectory() as tmp:
            line = next(l for l in self.survey(tmp)[0].splitlines() if l.startswith('pixel formats:'))
        formats = dict(f.split(':') for f in line.split()[2:])
        words = [formats.get(f) for f in ('20', '60', '110')]
        self.assertNotIn(None, words)
        self.assertEqual(len(set(words) | {formats['25'], formats['65'], formats['115']}), 6)

    def test_user_cache(self):
        """Programs compiled once are read from the user's cache afterwards; a damaged file is compiled and
        written again, and a directory others may write is not used."""
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp)/'malum-mali'
            run = lambda build: self.survey(tmp, MFMALI_USER_CACHE=tmp, MFMALI_BUILD_ID=build)[1]
            # the copy programs share stages, so even the first run finds some of its own
            first = run('a')
            files = sorted(cache.glob('*.bin'))
            self.assertTrue(files)
            self.assertEqual(cache.stat().st_mode & 0o777, 0o700)
            hits = run('b') # another binary: no whole pipelines, but every stage
            self.assertEqual(hits, first + len(files))
            good = files[0].read_bytes()
            half = len(good)//2 # contents lost in a power cut, size unchanged
            files[0].write_bytes(good[:half] + bytes(b ^ 0xff for b in good[half:]))
            self.assertLess(run('c'), hits)
            self.assertEqual(files[0].read_bytes(), good)
            self.assertEqual([f.name for f in cache.iterdir() if f.suffix not in ('.bin', '.prog')], [])
            cache.chmod(0o777)
            self.assertEqual(run('d'), 0)

    def test_program_cache(self):
        """A pipeline drawn before comes back whole, without translating its AIR (a second on the A55), the same
        as it was built; another binary or a changed function builds it again, and so does a damaged file."""
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp)/'malum-mali'
            def run(build='a'):
                report = self.survey(tmp, MFMALI_USER_CACHE=tmp, MFMALI_BUILD_ID=build)[0]
                return report, 'from the program cache' in self.output
            built, cached = run()
            self.assertFalse(cached)
            self.assertEqual(run(), (built, True))
            self.assertEqual(run('b'), (built, False))
            progs = sorted(cache.glob('*.prog'))
            self.assertEqual(len(progs), 2)
            for f in progs:
                data = f.read_bytes()
                f.write_bytes(data[:-1] + bytes([data[-1] ^ 1]))
            self.assertEqual(run(), (built, False))
            self.assertEqual(run(), (built, True))
            source = (ROOT/'tests/graphics/air-unit/frag_position.ll').read_text()
            changed = Path(tmp)/'changed.ll'
            changed.write_text(source + '\ndefine void @unrelated() {\n  ret void\n}\n')
            self.fragment = changed
            self.assertEqual(run(), (built, False))

    def test_program_cache_is_stable(self):
        """The key of a program is BLAKE3 over the file's fields, not over its length: two files that differ
        anywhere in their content must not collide (a power cut that rewrites pages changes content)."""
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp)/'malum-mali'
            self.survey(tmp, MFMALI_USER_CACHE=tmp, MFMALI_BUILD_ID='stable')
            self.assertTrue(list(cache.glob('*.prog')), 'the survey wrote no program')
            for f in sorted(cache.glob('*.prog')):
                data = f.read_bytes()
                f.write_bytes(data[:-1] + bytes([data[-1] ^ 1])) # one bit, at the very end
            report, cached = (self.survey(tmp, MFMALI_USER_CACHE=tmp, MFMALI_BUILD_ID='stable')[0],
                              'from the program cache' in self.output)
            self.assertFalse(cached, 'a changed file was taken for the program it replaced')

@unittest.skipUnless(SURVEY.exists() and shutil.which('llvm-as'),
                     'Mali host survey or llvm-as missing (scripts/build-rock3a-mali-m3.py survey)')
class TestRock3aMaliFragmentPosition(unittest.TestCase):
    def test_position_is_the_pixel_centre(self):
        """[[position]] on the GPU path is the pixel centre like on the CPU (x + 0.5): Bifrost's frag coord is
        the integer pixel coordinate, and without the offset RenderBox's distance filter wrote one more column
        and row than the CPU (session compare #4/#13, 2026-12-22)."""
        with tempfile.TemporaryDirectory() as tmp:
            for fixture, function in (('vertex_id_ushort', 'vid_corner'), ('frag_position', 'frag_position')):
                subprocess.run(['llvm-as', ROOT/f'tests/graphics/air-unit/{fixture}.ll', '-o', Path(tmp)/f'{function}.bc'],
                               check=True, capture_output=True, text=True)
            report = Path(tmp)/'report.txt'
            r = subprocess.run([SURVEY, tmp, 'vid_corner', 'frag_position', report], capture_output=True, text=True,
                               timeout=120, env={'BIFROST_MESA_DEBUG': 'shaders,internal'})
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn('vid_corner/frag_position: ok', report.read_text())
        fs = (r.stdout + r.stderr).split('name: frag_position', 1)[1].split('name: ', 1)[0].splitlines()
        fs = [l.strip() for l in fs]
        coord = next(l.split()[1] for l in fs if '@load_pixel_coord' in l)
        for axis in ('x', 'y'):
            f = next(l.split()[1] for l in fs if l.endswith(f'u2f32 {coord}.{axis}'))
            self.assertTrue(any(f'= fadd {f}, ' in l and l.endswith('(0.500000)') for l in fs),
                            f'{axis}: the pixel coordinate is used without the centre offset')


@unittest.skipUnless(SURVEY.exists() and shutil.which('llvm-as'),
                     'Mali host survey or llvm-as missing (scripts/build-rock3a-mali-m3.py survey)')
class TestRock3aMaliCacheCommands(unittest.TestCase):
    """The commands of docs/GPU.md that compile pipelines and stages on the host."""

    def test_compile_commands(self):
        """Compiling on the host writes whole pipelines (.prog) and single stages (.bin) into the user's
        cache (MFMALI_USER_CACHE) and reads them back; MFMALI_BUILD_ID stands in for the binary's identity
        there, as the bundle's LC_UUID does on the board."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            fixtures = tmp/'air'
            fixtures.mkdir()
            for name in ('SimpleVertex', 'SimpleTextureFragment', 'SimpleColorVertex', 'SimpleColorFragment'):
                shutil.copy(AIR/'skylight'/f'{name}.bc', fixtures/f'{name}.bc')
            cache = tmp/'malum-mali'  # the tool keeps its files in $MFMALI_USER_CACHE/malum-mali
            env = dict(os.environ, MFCPU_LOG='-', MFMALI_USER_CACHE=str(tmp), MFMALI_BUILD_ID='test')

            def run(*pair):
                r = subprocess.run([SURVEY, fixtures, *pair, str(tmp/'report.txt')], check=True,
                                   capture_output=True, text=True, env=env)
                return r.stdout, sorted(f.name for f in cache.glob('*.prog'))

            out, programs = run('SimpleVertex', 'SimpleTextureFragment')
            self.assertEqual(len(programs), 1, programs)
            self.assertNotIn('from the program cache', out)
            out, _ = run('SimpleVertex', 'SimpleTextureFragment')
            self.assertIn('from the program cache', out)
            # another pipeline: its own program
            out, programs = run('SimpleColorVertex', 'SimpleColorFragment')
            self.assertNotIn('from the program cache', out)
            self.assertEqual(len(programs), 2, programs)
            out, _ = run('SimpleColorVertex', 'SimpleColorFragment')
            self.assertIn('from the program cache', out)


@unittest.skipUnless(shutil.which('cc'), 'no host C compiler')
class TestRock3aCompareKnob(unittest.TestCase):
    """Knob C (mfcpu_pass.c) draws a GPU pass again on the CPU and compares. With it on, WindowServer crashed
    at its first pass with more than four draws (2026-12-23, compare_save of 8bd5a82 wrote through an array it
    never allocated). Passes with 1 to 9 draws run through mfrp_pass_end under the address sanitizer."""

    def test_passes_with_many_draws(self):
        cpu = ROOT/'malum-metal/rock3a/cpu'
        flags = ROOT/'build/mfcpu/host/mesa.flags'
        if not flags.exists():
            self.skipTest('host Mesa build missing (scripts/build-rock3a-mesa.py --target host)')
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp)/'compare_knob_test'
            subprocess.run(['cc', '-std=gnu17', '-Wall', '-Wextra', '-Werror', '-Wno-sign-compare', '-O1', '-g',
                            '-fsanitize=address', '-I', cpu, '-I', ROOT/'malum-air2v3d/runtime',
                            '-I', ROOT/'malum-metal/v3d', '-I', ROOT/'malum-metal/rock3a/mali', '-DMFCPU_WITH_MALI',
                            *shlex.split(flags.read_text()), '-o', exe, ROOT/'tests/mfcpu/compare_knob_test.c',
                            cpu/'mfcpu_pass.c', cpu/'mfcpu_draw.c', cpu/'mfcpu_mem.c',
                            ROOT/'tests/mfcpu/mfcpu_pass_stubs.c', '-lpthread', '-lm'],
                           check=True, capture_output=True, text=True)
            r = subprocess.run([exe], capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('ALL PASS', r.stdout)


class TestRock3aProcessPolicy(unittest.TestCase):
    def test_iconservicesagent_gets_metal_on_one_thread(self):
        """Without a Metal device iconservicesagent's CoreImage had no renderer and drew the SF Symbol icons
        of System Settings empty (2026-12-24); process_policy.h gives it the device on one thread."""
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp)/'process_policy_test'
            subprocess.run(['cc', '-std=gnu17', '-Wall', '-Wextra', '-Werror', '-O1', '-g', '-fsanitize=address',
                            '-I', ROOT/'malum-metal/rock3a/cpu', '-o', exe, ROOT/'tests/mfcpu/process_policy_test.c'],
                           check=True, capture_output=True, text=True)
            r = subprocess.run([exe], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('ALL PASS', r.stdout)


class TestRock3aKnobFile(unittest.TestCase):
    def test_read_at_most_once_a_second(self):
        """mfmali_knob opened /private/tmp/malum_mali_knobs on every call, several times per draw (about a sixth
        of WindowServer's busy samples, 2026-12-24); mfmali_knob.c reads it at most once a second."""
        mali = ROOT/'malum-metal/rock3a/mali'
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp)/'knob_test'
            subprocess.run(['cc', '-std=gnu17', '-Wall', '-Wextra', '-Werror', '-O1', '-g', '-fsanitize=address',
                            '-I', mali, '-I', ROOT/'malum-metal/rock3a/cpu', '-I', ROOT/'malum-air2v3d/runtime',
                            '-I', ROOT/'malum-metal/v3d', '-o', exe, ROOT/'tests/mfcpu/knob_test.c',
                            mali/'mfmali_knob.c'], check=True, capture_output=True, text=True)
            r = subprocess.run([exe], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('ALL PASS', r.stdout)


class TestRock3aCpuBufferRequests(unittest.TestCase):
    def test_cpu_bo(self):
        """rock3a/cpu/cpu_bo.c answers the plug-in's V3D buffer requests with registered host memory."""
        cpu = ROOT/'malum-metal/rock3a/cpu'
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp)/'cpu_bo_test'
            subprocess.run(['cc', '-std=gnu17', '-Wall', '-Wextra', '-Werror', '-O1', '-I', cpu, '-o', exe,
                            ROOT/'tests/mfcpu/cpu_bo_test.c', cpu/'cpu_bo.c', cpu/'mfcpu_mem.c', '-lpthread'],
                           check=True, capture_output=True, text=True)
            r = subprocess.run([exe], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('ALL PASS', r.stdout)


class TestRock3aMfcpuSources(unittest.TestCase):
    def test_files_stay_small(self):
        cpu = ROOT/'malum-metal/rock3a/cpu'
        for f in sorted([*cpu.glob('mfcpu*.[ch]'), *cpu.glob('cpu_bo.[ch]'), cpu/'CpuDevice.m']):
            self.assertLess(len(f.read_text().splitlines()), 1000, f.name)

    def test_cpu_path_is_named(self):
        """Logs and errors of the back end say CPU (AGENTS.md: CPU and GPU paths stay identifiable)."""
        api = (ROOT/'malum-metal/rock3a/cpu/mfcpu_api.c').read_text()
        self.assertIn('"CPU: Metal compute and render on the CPU back end', api)

    def test_function_constant_limit(self):
        h = (ROOT/'malum-air2v3d/runtime/air2nir.h').read_text()
        m = (ROOT/'malum-air2v3d/runtime/mfcs.h').read_text()
        self.assertIn('#define MF_AIR_MAX_FUNCTION_CONSTANTS 256', h)
        self.assertIn('#define MFCS_MAX_FUNCTION_CONSTANTS 256', m)


if __name__ == '__main__':
    unittest.main()

