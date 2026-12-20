from pathlib import Path
import re

r = Path('/mnt/build/ravynOS')
s = r / 'src/ravynos/Kernel/xnu'
ref = r / 'src/apple-xnu-8020.140.41-reference'

# The reference has two constructors with the same initial formatting. Keep
# only the new six-argument constructor, and the tree's original three-arg one.
p = s / 'libkern/c++/OSMetaClass.cpp'
t = p.read_text()
starts = [m.start() for m in re.finditer(r'OSMetaClass::OSMetaClass\(', t)]
assert len(starts) == 3
t = t[:starts[1]] + t[starts[2]:]
p.write_text(t)

p = s / 'iokit/Kernel/IOMemoryDescriptor.cpp'
t = p.read_text().replace('#include <sys/kdebug_kernel.h>',
    '#include <sys/kdebug_kernel.h>\n#include <IOKit/IOTimeStamp.h>')
t = t.replace('os_unlikely(', '__improbable(')
a = t.index('uint64_t\nIOGeneralMemoryDescriptor::memoryReferenceGetDMAMapLength(')
b = t.index('uint64_t\nIOMemoryDescriptor::getDMAMapLength(', a)
t = t[:a] + '''uint64_t
IOGeneralMemoryDescriptor::memoryReferenceGetDMAMapLength(
    IOMemoryReference *ref, uint64_t *offset)
{
    if (offset) *offset = 0;
    uint64_t total = 0;
    for (uint32_t idx = 0; idx < ref->count; ++idx) {
        vm_object_offset_t dataOffset = 0;
        kern_return_t kr = mach_memory_entry_phys_page_offset(
            ref->entries[idx].entry, &dataOffset);
        if (kr != KERN_SUCCESS) return 0;
        if (!idx && offset) *offset = dataOffset;
        uint64_t span = round_page_64(dataOffset + ref->entries[idx].size);
        if (span < dataOffset || total > UINT64_MAX - span) return 0;
        total += span;
    }
    return total;
}

''' + t[b:]
p.write_text(t)

p = s / 'osfmk/mach/kern_return.h'
t = p.read_text()
assert '#define KERN_NOT_FOUND ' not in t
t = t.replace('#define KERN_RETURN_MAX',
    '/* XNU 8020 task identity protocol return values. */\n'
    '#define KERN_DENIED 53\n#define KERN_NOT_FOUND 56\n\n#define KERN_RETURN_MAX')
p.write_text(t)

print('Adapted reference constructor selection, trace includes and Mach return values')
