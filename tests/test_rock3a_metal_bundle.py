"""Build MalumRock3aMetal.bundle and check slices, fixups, signatures and the kernel contract."""
import hashlib
import importlib.util
from pathlib import Path
import re
import shutil
import struct
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('bundle', ROOT/'scripts/build-rock3a-metal-bundle.py')
bundle = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bundle)


def independent_cdhash(slice_bytes):
    """Same walk as malum_pack._macho_cdhashes, written separately from the build script."""
    ncmds = struct.unpack_from('<I', slice_bytes, 16)[0]
    off = 32
    for _ in range(ncmds):
        cmd, size = struct.unpack_from('<II', slice_bytes, off)
        if cmd == 0x1D:
            cs = struct.unpack_from('<I', slice_bytes, off + 8)[0]
            break
        off += size
    count = struct.unpack_from('>I', slice_bytes, cs + 8)[0]
    for i in range(count):
        pos = cs + struct.unpack_from('>II', slice_bytes, cs + 12 + 8*i)[1]
        magic, length = struct.unpack_from('>II', slice_bytes, pos)
        if magic == 0xFADE0C02:
            return hashlib.sha256(slice_bytes[pos:pos + length]).hexdigest()[:40]
    raise AssertionError('no CodeDirectory')


def ar_archive(members, mtime, names=None):
    """BSD ar with long names (#1/N), as llvm-ar writes the Darwin archives."""
    out = b'!<arch>\n'
    for i, data in enumerate(members):
        name = (names[i] if names else f'm{i}.o').encode()
        pad = (-len(name)) % 8
        body = name + b'\0' * pad + data
        out += (b'#1/%-13d' % (len(name) + pad)) + (b'%-12d' % mtime) + b'0     0     100644  '
        out += (b'%-10d' % len(body)) + b'`\n' + body + (b'\n' if len(body) & 1 else b'')
    return out


class TestRock3aCompilerId(unittest.TestCase):
    """The pipeline cache (.prog, mfmali_cache.c) is keyed by the archives that translate AIR, not the bundle's
    LC_UUID: before, every new bundle threw the board's pipelines away and WindowServer drew on the CPU for
    minutes after the next login while it translated them again (2026-12-24)."""

    def ident(self, tmp, *archives):
        paths = []
        for i, data in enumerate(archives):
            path = Path(tmp)/f'lib{i}.a'
            path.write_bytes(data)
            paths.append(path)
        return bundle.compiler_id(paths)

    def test_same_code_same_id(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = self.ident(tmp, ar_archive([b'abc', b'defg'], 1), ar_archive([b'x'], 1))
            b = self.ident(tmp, ar_archive([b'abc', b'defg'], 999), ar_archive([b'x'], 5))  # rebuilt, other dates
            self.assertEqual(a, b)
            self.assertEqual(len(a), 16)

    def test_other_code_other_id(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = self.ident(tmp, ar_archive([b'abc', b'defg'], 1))
            self.assertNotEqual(base, self.ident(tmp, ar_archive([b'abc', b'defh'], 1)))
            self.assertNotEqual(base, self.ident(tmp, ar_archive([b'abcdefg'], 1)))  # same bytes, other split
            self.assertNotEqual(base, self.ident(tmp, ar_archive([b'abc'], 1), ar_archive([b'defg'], 1)))

    def test_runtime_only_members_do_not_count(self):
        with tempfile.TemporaryDirectory() as tmp:
            def ident(pass_o, pipe_o):
                path = Path(tmp)/'libmfmali.a'
                path.write_bytes(ar_archive([pass_o, pipe_o], 1, ['mfmali_mfmali_pass.o', 'mfmali_mfmali_pipe.o']))
                return bundle.compiler_id([path])
            base = ident(b'pass v1', b'pipe v1')
            self.assertEqual(base, ident(b'pass v2 with timing', b'pipe v1'))
            self.assertNotEqual(base, ident(b'pass v1', b'pipe v2'))

    def test_runtime_only_members_are_not_called_by_the_translation(self):
        """The members compiler_id leaves out must not be reachable from the ones it keeps, or a change in them
        could change a cached program without changing its key."""
        archives = {Path(a).name: Path(a) for a in (bundle.mfcpu_archives() or [])}
        if not shutil.which('llvm-nm') or not all(n in archives for n in bundle.RUNTIME_ONLY):
            self.skipTest('Darwin libmfmali.a/libmfcpu.a not built')
        defined, undefined = {}, {}
        for name in bundle.RUNTIME_ONLY:
            out = subprocess.run(['llvm-nm', '-A', archives[name]], check=True, capture_output=True, text=True).stdout
            for line in out.splitlines():
                parts = line.split()
                if len(parts) < 3:
                    continue
                member = parts[0].rstrip(':').split('(')[-1].split('[')[-1].rstrip(')]').split(':')[-1]
                kind, symbol = parts[-2], parts[-1]
                if kind == 'U':
                    undefined.setdefault((name, member), set()).add(symbol)
                elif kind.isupper():
                    defined[symbol] = (name, member)
        names = {(a, m) for a, m in undefined} | set(defined.values())
        for archive, members in bundle.RUNTIME_ONLY.items():
            for member in members:
                self.assertIn((archive, member), names, f'{member} is not in {archive} any more')
        crossings = sorted(f'{m} -> {s} ({defined[s][1]})' for (a, m), symbols in undefined.items()
                           if m not in bundle.RUNTIME_ONLY[a] for s in symbols
                           if s in defined and defined[s][1] in bundle.RUNTIME_ONLY[defined[s][0]]
                           and s not in bundle.RUNTIME_ONLY_CALLS)
        self.assertEqual(crossings, [])

    def test_malformed_archive(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                self.ident(tmp, b'not an archive')
            with self.assertRaises(ValueError):
                self.ident(tmp, ar_archive([b'abcd'], 1)[:-2])


@unittest.skipUnless(all(shutil.which(t) for t in ('clang', 'ld64.lld', 'llvm-lipo')), 'needs clang/lld/lipo')
class TestRock3aMetalBundle(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.out = Path(cls.tmp.name)/'MalumRock3aMetal.bundle'
        cls.report = subprocess.run(['python3', ROOT/'scripts/build-rock3a-metal-bundle.py', '--out', cls.out],
                                    check=True, timeout=900, capture_output=True, text=True).stdout
        cls.mfcpu = bundle.mfcpu_archives() is not None
        cls.exe = (cls.out/'Contents/MacOS/MalumRock3aMetal').read_bytes()
        cls.slices = bundle.fat_slices(cls.exe)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_slices_and_fixups(self):
        arm64 = self.slices[(bundle.CPU_TYPE_ARM64, 0)]
        arm64e = self.slices[(bundle.CPU_TYPE_ARM64, 0x80000002)]
        self.assertEqual(len(self.slices), 2)
        # Two decoders (DYLD_CHAINED_PTR_64 vs ARM64E_USERLAND24) must agree on every pointer.
        fixups = bundle.fixups(arm64)
        self.assertTrue(any(f[0] == 'bind' for f in fixups) and any(f[0] == 'rebase' for f in fixups))
        self.assertEqual(fixups, bundle.fixups(arm64e))
        dump = subprocess.run(['llvm-objdump', '--macho', '--chained-fixups', '--arch=arm64e',
                               self.out/'Contents/MacOS/MalumRock3aMetal'],
                              capture_output=True, text=True, check=True).stdout
        self.assertIn('DYLD_CHAINED_PTR_ARM64E_USERLAND24', dump)
        self.assertNotIn('DYLD_CHAINED_PTR_64)', dump)

    def test_signatures(self):
        listed = dict(line.split() for line in (self.out.parent/'CDHASHES.txt').read_text().splitlines())
        for arch, body in (('arm64', self.slices[(bundle.CPU_TYPE_ARM64, 0)]),
                           ('arm64e', self.slices[(bundle.CPU_TYPE_ARM64, 0x80000002)])):
            with self.subTest(arch=arch):
                self.assertTrue(bundle.verify_signature(body))
                self.assertEqual(independent_cdhash(body), listed[arch])
                cd = bundle.code_directory(body)
                self.assertEqual(struct.unpack_from('>I', body, cd + 12)[0], bundle.CS_ADHOC)
                broken = bytearray(body)
                broken[0x4000] ^= 1  # inside __TEXT, covered by a page hash
                self.assertFalse(bundle.verify_signature(broken))

    def test_kernel_contract(self):
        accel = (ROOT/'malum-kext/rock3a/accel_rk3568.cpp').read_text()
        header = (ROOT/'malum-kext/rock3a/accel_rk3568.hpp').read_text()
        device = (ROOT/'malum-metal/rock3a/cpu/CpuDevice.m').read_text()
        plist = (self.out/'Contents/Info.plist').read_text()
        self.assertIn(f'"MetalPluginName", "{bundle.NAME}"', accel)
        self.assertIn(f'"MetalPluginClassName", "{bundle.PRINCIPAL}"', accel)
        renderer = re.search(r'kRenderer\[\] = "([^"]+)"', header).group(1)
        self.assertIn(f'kRock3aRenderer[] = "{renderer}"', device)
        self.assertIn(f'<string>{bundle.PRINCIPAL}</string>', plist)
        self.assertIn(f'<string>{bundle.NAME}</string>', plist)
        self.assertIn(f'_OBJC_CLASS_$_{bundle.PRINCIPAL}'.encode(), self.exe)
        self.assertIn(b'/private/var/db/malum-rock3a-ws-metal', self.exe)  # WindowServer opt-in
        for selector in (b'initWithAcceleratorPort:options:', b'conformsToProtocol:', b'MTLDeviceSPI',
                         b'newRenderPipelineStateWithDescriptor:error:', b'newLibraryWithData:error:',
                         b'drawPrimitives:vertexStart:vertexCount:', b'encodeSignalEvent:value:',
                         b'methodSignatureForSelector:', b'forwardInvocation:'):
            with self.subTest(selector=selector):
                self.assertIn(selector, self.exe)
        # The process-local test device (Device.m) is not part of the bundle.
        for name in ('R3Texture', 'R3Device', 'R3Queue', 'R3Encoder', 'R3Commands'):
            self.assertNotIn(f'_OBJC_CLASS_$_{name}'.encode(), self.exe)
            self.assertNotIn(f'_OBJC_CLASS_$_MalumRock3a{name}'.encode(), self.exe)

    def test_imports_only_system_images(self):
        arm64 = self.out/'Contents/MacOS/MalumRock3aMetal'
        used = subprocess.run(['llvm-objdump', '--macho', '--arch=arm64', '--dylibs-used', arm64],
                              capture_output=True, text=True, check=True).stdout.splitlines()[1:]
        expected = {path for path, _ in bundle.IMAGES.values()} | (bundle.CXX_IMAGES if self.mfcpu else set())
        self.assertEqual(sorted(line.split(' (')[0].strip() for line in used), sorted(expected))
        names = subprocess.run(['llvm-nm', '--arch=arm64', '--defined-only', '--just-symbol-name', arm64],
                               capture_output=True, text=True, check=True).stdout.split()
        self.assertIn('_mfrp_pipeline_create', names)
        self.assertFalse([n for n in names if n.startswith(('_v3d_compile', '_vir_'))])  # never the V3D compiler
        if self.mfcpu:
            # the CPU shader back end with its NIR and LLVM, and the build says so
            self.assertIn('AIR_BACKEND=mfcpu', self.report)
            self.assertIn(b'CPU: Metal compute and render on the CPU back end', self.exe)
            self.assertTrue([n for n in names if n.startswith('_nir_')])
            self.assertIn('_mfcpu_mem_register', names)
        else:
            # the local "unavailable" stubs, not Mesa/LLVM code
            self.assertIn('AIR_BACKEND=absent', self.report)
            self.assertFalse([n for n in names if n.startswith(('_LLVM', '_nir_'))])

    def test_unknown_import_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            obj = Path(td)/'unknown.o'
            subprocess.run(['clang', '-target', 'arm64-apple-macos15.0', '-x', 'c', '-c', '-o', obj, '-'],
                           input=b'extern int nir_shader_create(void); int f(void) { return nir_shader_create(); }',
                           check=True, timeout=60)
            with self.assertRaisesRegex(ValueError, '_nir_shader_create'):
                bundle.stubs(Path(td), [obj])

    def test_rejects_wrong_input(self):
        arm64e = self.slices[(bundle.CPU_TYPE_ARM64, 0x80000002)]
        with self.assertRaises(ValueError):
            bundle.make_arm64e(arm64e)  # already converted
        with self.assertRaises(ValueError):
            bundle.make_arm64e(b'\0' * 64)


if __name__ == '__main__':
    unittest.main()
