from pathlib import Path
import shutil,subprocess
r=Path('/mnt/build/ravynOS');a=r/'arm64';p=r/'src/ravynos/Kernel/xnu/osfmk/vm/vm_compressor.c';before=a/'build/source-before/vm_compressor-before-arm-pack-base.c';shutil.copy2(p,before);s=p.read_text();needle='#define C_SLOT_PACK_PTR(ptr)';i=s.index(needle);s=s[:i]+'''/* BCM2837 uses 4 KiB bootstrap tables with a 16 KiB VM page size.
 * Its zone map starts at VM_MIN_KERNEL_ADDRESS, below low globals. Use
 * the actual zone-map base for this zone-only offset encoding. The existing
 * startup round-trip checks validate both ends of the representable range. */
#if defined(__arm64__) && defined(ARM64_BOARD_CONFIG_BCM2837)
#define C_SLOT_POINTER_BASE ((uintptr_t)zone_map_min_address)
#else
#define C_SLOT_POINTER_BASE ((uintptr_t)KERNEL_PMAP_HEAP_RANGE_START)
#endif
'''+s[i:];s=s.replace('(uintptr_t) KERNEL_PMAP_HEAP_RANGE_START','C_SLOT_POINTER_BASE');p.write_text(s)
(a/'docs/arm-compressor-pack-base.patch').write_text(subprocess.run(['diff','-u',str(before),str(p)],capture_output=True,text=True).stdout)