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
import shutil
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


@unittest.skipUnless(shutil.which('cc'), 'no host C compiler')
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
