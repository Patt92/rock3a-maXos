"""Read the pinned ARM64e Big Sur base kernel collection in place."""
from dataclasses import dataclass
import hashlib
import struct


SHA256_20G165 = '0b4d53a766af793411e3ba6e46ea527eac64c7b87fea4163554bea8a2393fe97'


@dataclass(frozen=True)
class Fixup:
    offset: int
    target: int
    authenticated: bool
    diversity: int
    address_diversity: bool
    key: int


class MachImage:
    def __init__(self, image):
        self.image = image

    def read(self, offset, fmt):
        return struct.unpack_from('<' + fmt, self.image, offset)

    def commands(self, offset):
        magic, cpu, _, kind, count, size = self.read(offset, '6I')
        assert magic == 0xfeedfacf and cpu == 0x100000c
        assert kind in (0x2, 0xb, 0xc), (hex(offset), hex(kind))
        offset += 32
        end = offset + size
        assert end <= len(self.image)
        for _ in range(count):
            cmd, size = self.read(offset, 'II')
            assert size >= 8 and offset + size <= end and size % 8 == 0
            yield cmd, offset, size
            offset += size
        assert offset == end

    def cstring(self, offset, limit):
        end = self.image.find(b'\0', offset, limit)
        assert end >= offset
        return self.image[offset:end].decode('utf-8', errors='surrogateescape')

    def segments(self, commands):
        result = {}
        for cmd, off, _ in commands:
            if cmd == 0x19:  # LC_SEGMENT_64
                name, vm, vs, file, fs = self.read(off + 8, '16sQQQQ')
                assert file + fs <= len(self.image)
                result[name.rstrip(b'\0').decode()] = vm, vs, file, fs
        return result

    def symbols(self, commands, names=None):
        table, = [off for cmd, off, _ in commands if cmd == 2]  # LC_SYMTAB
        off, count, strings, size = self.read(table + 8, 'IIII')
        assert off + count * 16 <= len(self.image) and strings + size <= len(self.image)
        result = {}
        for i in range(count):
            index, kind, _, _, value = self.read(off + i * 16, 'IBBHQ')
            if kind & 0xe0 or kind & 0xe != 0xe:  # Only defined section symbols.
                continue
            assert index < size
            name = self.cstring(strings + index, strings + size)
            if names is None or name in names:
                result[name] = value
        return result


class KernelCollection(MachImage):
    def __init__(self, source, image):
        self.digest = hashlib.file_digest(source, 'sha256').hexdigest()
        if self.digest != SHA256_20G165:
            raise ValueError(f'unexpected BootKC SHA-256 {self.digest}')
        super().__init__(image)
        assert self.read(0, 'I' * 4)[3] == 0xc
        outer = tuple(self.commands(0))
        self.ranges = self.segments(outer)
        self.base = self.ranges['__TEXT'][0]
        self.entries = {}
        for cmd, offset, size in outer:
            if cmd == 0x80000035:  # LC_FILESET_ENTRY
                addr, file, ident, _ = self.read(offset + 8, 'QQII')
                self.entries[self.cstring(offset + ident, offset + size)] = (addr, file)

        fixup, = [off for cmd, off, _ in outer if cmd == 0x80000034]
        fixoff, fixsize = self.read(fixup + 8, 'II')
        self.fixup_end = fixoff + fixsize
        version, starts_offset, _, _, imports_count, _, _ = self.read(fixoff, '7I')
        assert version == imports_count == 0 and self.fixup_end <= len(image)
        self.fixup_table = fixoff + starts_offset
        count, = self.read(self.fixup_table, 'I')
        assert count == len(self.ranges)
        self.segment_starts = self.read(self.fixup_table + 4, f'{count}I')

    def member(self, ident):
        return tuple(self.commands(self.entries[ident][1]))

    def fixups(self, region):
        vm, vsize, file, size = region
        if not size:
            return
        for (outer_vm, outer_vs, outer_file, outer_size), relative in zip(
                self.ranges.values(), self.segment_starts, strict=True):
            if outer_vm <= vm and vm + vsize <= outer_vm + outer_vs:
                break
        else:
            raise ValueError('module region missing from BootKC segments')
        assert vm - outer_vm == file - outer_file and file + size <= outer_file + outer_size
        if not relative:
            return
        descriptor = self.fixup_table + relative
        desc_size, page_size, fmt, seg_rel, max_pointer, pages = self.read(descriptor, 'IHHQIH')
        assert fmt == 8 and page_size == 0x4000 and max_pointer == 0
        assert seg_rel == outer_vm - self.base and descriptor + desc_size <= self.fixup_end
        first = (file - outer_file) // page_size
        last = (file + size - 1 - outer_file) // page_size
        assert last < pages and 22 + (last + 1) * 2 <= desc_size
        for page in range(first, last + 1):
            within, = self.read(descriptor + 22 + page * 2, 'H')
            if within == 0xffff:  # DYLD_CHAINED_PTR_START_NONE
                continue
            assert within < 0x8000, 'unexpected multiple chain starts'
            page_file = outer_file + page * page_size
            while True:
                assert within % 4 == 0 and within + 8 <= page_size
                offset = page_file + within
                assert offset + 8 <= outer_file + outer_size
                word, = self.read(offset, 'Q')
                if file <= offset < file + size:
                    assert offset + 8 <= file + size and (word >> 30) & 3 == 0
                    yield Fixup(offset - file, self.base + (word & 0x3fffffff), bool(word >> 63),
                                (word >> 32) & 0xffff, bool((word >> 48) & 1), (word >> 49) & 3)
                stride = ((word >> 51) & 0xfff) * 4
                if not stride:
                    break
                assert stride >= 8
                within += stride
