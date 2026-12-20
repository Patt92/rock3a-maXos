from pathlib import Path
import shutil,json
r=Path("/mnt/build/ravynOS");x=r/"src/ravynos/Kernel/xnu";b=r/"build/monterey-iokit-allocator-before";b.mkdir()
files=["osfmk/kern/kalloc.c","osfmk/kern/kalloc.h","iokit/Kernel/IOLib.cpp","iokit/IOKit/IOLib.h","config/IOKit.exports"]
for n in files:
 p=b/n;p.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(x/n,p)
def edit(n,a,z):
 p=x/n;s=p.read_text();assert s.count(a)==1,(n,a,s.count(a));p.write_text(s.replace(a,z))
# Separate data zones and a VM submap: no data allocations share ordinary kalloc zones.
edit("osfmk/kern/kalloc.c","static __inline zone_t\nget_zone_dlut(vm_size_t size)","static __inline zone_t\nget_zone_dlut(vm_size_t size)")
p=x/"osfmk/kern/kalloc.c";s=p.read_text()
needle="void\nkalloc_init(\n";i=s.index(needle)
state=r'''
/* The legacy kernel has no KHEAP_DATA_BUFFERS. Keep its data storage in
 * distinct zones and a dedicated VM map, retaining ordinary kalloc behavior. */
static zone_t ravyn_data_zones[MAX_K_ZONE];
static char ravyn_data_zone_names[MAX_K_ZONE][32];
static vm_map_t ravyn_data_map;
static vm_offset_t ravyn_data_min, ravyn_data_max;

static void
ravyn_kalloc_data_init(vm_size_t map_size, vm_map_kernel_flags_t vmk_flags)
{
    vm_offset_t minimum;
    /* Reserve VA only; pages are committed as actual allocations are made.
     * A physical-memory-sized map bounds the data heap without mixing it
     * into the pointer heap on exhaustion. */
    if (map_size < (vm_size_t)sane_size) map_size = (vm_size_t)sane_size;
    map_size = round_page(map_size);
    if (kmem_suballoc(kernel_map, &minimum, map_size, FALSE, VM_FLAGS_ANYWHERE,
        vmk_flags, VM_KERN_MEMORY_KALLOC, &ravyn_data_map) != KERN_SUCCESS)
        panic("kalloc data: submap allocation failed");
    ravyn_data_min = minimum;
    ravyn_data_max = minimum + map_size;
    for (int i = 0; i < MAX_K_ZONE; i++) {
        vm_size_t size = k_zone_config[i].kzc_size;
        if (size >= kalloc_max) break;
        snprintf(ravyn_data_zone_names[i], sizeof(ravyn_data_zone_names[i]),
            "kalloc.data.%u", (unsigned)size);
        zone_t zone = zinit(size, size, size, ravyn_data_zone_names[i]);
        zone_change(zone, Z_CALLERACCT, FALSE);
        zone_change(zone, Z_KASAN_QUARANTINE, FALSE);
        /* Separate zones intentionally start without per-CPU caching. */
        ravyn_data_zones[i] = zone;
    }
}

'''
s=s[:i]+state+s[i:]
needle="\tOSMalloc_init();";assert s.count(needle)==1;s=s.replace(needle,"\travyn_kalloc_data_init(kalloc_map_size, vmk_flags);\n"+needle)
p.write_text(s)
code=r'''
/* Modern IOKit data-heap backend, separate from all legacy pointer zones. */
static zone_t
ravyn_kalloc_data_zone(vm_size_t size)
{
    for (int i = 0; i < MAX_K_ZONE; i++) {
        if ((vm_size_t)k_zone_config[i].kzc_size >= size)
            return ravyn_data_zones[i];
    }
    return ZONE_NULL;
}

void *
ravyn_kalloc_data(vm_size_t size, boolean_t zero)
{
    if (size >> VM_KERNEL_POINTER_SIGNIFICANT_BITS) return NULL;
    void *address = NULL;
    if (size < kalloc_max_prerounded) {
        zone_t zone = ravyn_kalloc_data_zone(size);
        assert(zone != ZONE_NULL);
        address = zalloc_canblock_tag(zone, TRUE, size, VM_KERN_MEMORY_KALLOC);
    } else {
        /* Validate before page rounding; never wrap an overflow sentinel. */
        vm_size_t extent = round_page(size);
        if (extent < size || extent > ravyn_data_max - ravyn_data_min) return NULL;
        vm_offset_t allocation = 0;
        if (kmem_alloc_flags(ravyn_data_map, &allocation, extent,
            VM_KERN_MEMORY_KALLOC, KMA_ATOMIC) == KERN_SUCCESS) {
            address = (void *)allocation;
            KALLOC_ZINFO_SALLOC(extent);
        }
    }
    if (address && zero) bzero(address, size);
    return address;
}

void
ravyn_kfree_data(void *address, vm_size_t size)
{
    if (address == NULL) return;
    if (size >> VM_KERNEL_POINTER_SIGNIFICANT_BITS)
        panic("kalloc data: invalid free size %lu", (unsigned long)size);
    if (size < kalloc_max_prerounded) {
        zone_t zone = ravyn_kalloc_data_zone(size);
        assert(zone != ZONE_NULL);
        zone_require(address, zone);
        zfree(zone, address);
        return;
    }
    vm_offset_t va = (vm_offset_t)address;
    if (va < ravyn_data_min || va >= ravyn_data_max)
        panic("kalloc data: pointer outside data map %p", address);
    vm_size_t extent = round_page(size);
    if (extent < size) panic("kalloc data: free extent overflow");
    vm_map_lock(ravyn_data_map);
    vm_size_t actual = vm_map_lookup_kalloc_entry_locked(ravyn_data_map, address);
    if (actual != extent) panic("kalloc data: free extent mismatch");
    kern_return_t kr = vm_map_remove_locked(ravyn_data_map, va, va + actual,
        VM_MAP_REMOVE_KUNWIRE);
    vm_map_unlock(ravyn_data_map);
    if (kr != KERN_SUCCESS) panic("kalloc data: VM free failed %d", kr);
    KALLOC_ZINFO_SFREE(actual);
}

boolean_t
ravyn_kalloc_is_data(void *address)
{
    if (address == NULL) return FALSE;
    vm_offset_t va = (vm_offset_t)address;
    if (va >= ravyn_data_min && va < ravyn_data_max) return TRUE;
    zone_t zone = ZONE_NULL;
    if (!zone_element_size(address, &zone)) return FALSE;
    for (int i = 0; i < MAX_K_ZONE; i++)
        if (zone && zone == ravyn_data_zones[i]) return TRUE;
    return FALSE;
}
'''
p.write_text(p.read_text()+code)
edit("osfmk/kern/kalloc.h","extern vm_size_t\nkalloc_bucket_size(","/* Private isolated data-heap backend used by modern IOKit allocation APIs. */\nextern void *ravyn_kalloc_data(vm_size_t size, boolean_t zero);\nextern void ravyn_kfree_data(void *address, vm_size_t size);\nextern boolean_t ravyn_kalloc_is_data(void *address);\n\nextern vm_size_t\nkalloc_bucket_size(")
decl=r'''
#if KERNEL_PRIVATE
struct kalloc_type_view;
struct kalloc_type_var_view;
typedef struct kalloc_type_view *kalloc_type_view_t;
typedef struct kalloc_type_var_view *kalloc_type_var_view_t;
void *IOMallocData(vm_size_t size);
void IOFreeData(void *address, vm_size_t size);
void *IOMallocTypeImpl(kalloc_type_view_t view);
void IOFreeTypeImpl(kalloc_type_view_t view, void *address);
void *IOMallocTypeVarImpl(kalloc_type_var_view_t view, vm_size_t size);
void IOFreeTypeVarImpl(kalloc_type_var_view_t view, void *address, vm_size_t size);
#endif
'''
edit("iokit/IOKit/IOLib.h","void * IOMallocZero(vm_size_t size)  __attribute__((alloc_size(1)));","void * IOMallocZero(vm_size_t size)  __attribute__((alloc_size(1)));\n"+decl)
# The exact modern descriptors are unprocessed external callsites. Mirror their
# layout, without interpreting modern zone pointers as legacy zone objects.
code=r'''
/* Pinned external kalloc-type descriptor ABI. Native legacy zone ABI is never
 * overlaid with a modern zone_view. Processed descriptors need a separate
 * boot-time type-heap implementation and are rejected explicitly. */
extern vm_size_t kalloc_max_prerounded;

struct kalloc_type_view {
    void *zone, *stats;
    const char *name;
    void *next;
    const char *signature;
    uint32_t flags, size;
    void *unused1, *unused2;
};
struct kalloc_type_var_view {
    uint16_t version, header_size;
    uint32_t type_size;
    void *stats;
    const char *name;
    void *next;
    uint16_t heap_start;
    uint8_t zones[20];
    const char *header_signature, *type_signature;
    uint32_t flags;
};
static_assert(sizeof(kalloc_type_view) == 64, "fixed descriptor ABI");
static_assert(__builtin_offsetof(kalloc_type_view, size) == 44, "fixed size ABI");
static_assert(sizeof(kalloc_type_var_view) == 80, "variable descriptor ABI");
static_assert(__builtin_offsetof(kalloc_type_var_view, flags) == 72, "variable flags ABI");

static vm_size_t
ravyn_iokit_fixed_size(kalloc_type_view_t view)
{
    if (!view || view->zone || (view->flags & 0x8000))
        panic("IOKit typed allocation: unsupported processed descriptor");
    return view->size & 0x00ffffffU;
}

static bool
ravyn_iokit_var_is_data(kalloc_type_var_view_t view)
{
    if (!view || view->version != 1 || (view->flags & 0x8000) || view->heap_start)
        panic("IOKit typed allocation: unsupported variable descriptor");
    for (unsigned i = 0; i < sizeof(view->zones); i++)
        if (view->zones[i]) panic("IOKit typed allocation: processed variable zones");
    return (view->flags & 0x8) != 0;
}

void *
IOMallocData(vm_size_t size)
{
    return ravyn_kalloc_data(size, FALSE);
}

void
IOFreeData(void *address, vm_size_t size)
{
    ravyn_kfree_data(address, size);
}

void *
IOMallocTypeImpl(kalloc_type_view_t view)
{
    vm_size_t size = ravyn_iokit_fixed_size(view);
    bool nofail = (view->flags & 0x20) ? !(view->flags & 0x10) :
        size < kalloc_max_prerounded;
    if (nofail && size >= kalloc_max_prerounded)
        panic("IOKit typed allocation: no-fail large allocation");
    /* Match the reference external descriptor's NULL-zone fallback. Distinct
     * allocation/free descriptors for the same type are valid. */
    void *address = kalloc_tag_bt(size, VM_KERN_MEMORY_KALLOC);
    if (!address && nofail) panic("IOKit typed allocation: no-fail allocation failed");
    if (address) bzero(address, size);
    return address;
}

void
IOFreeTypeImpl(kalloc_type_view_t view, void *address)
{
    if (!address) return;
    vm_size_t size = ravyn_iokit_fixed_size(view);
    if (ravyn_kalloc_is_data(address)) panic("IOKit typed free: data heap mismatch");
    kfree(address, size);
}

void *
IOMallocTypeVarImpl(kalloc_type_var_view_t view, vm_size_t size)
{
    bool data = ravyn_iokit_var_is_data(view);
    if (size >> VM_KERNEL_POINTER_SIGNIFICANT_BITS) return NULL;
    if (data) return ravyn_kalloc_data(size, TRUE);
    void *address = kalloc_tag_bt(size, VM_KERN_MEMORY_KALLOC);
    if (address) bzero(address, size);
    return address;
}

void
IOFreeTypeVarImpl(kalloc_type_var_view_t view, void *address, vm_size_t size)
{
    if (!address) return;
    bool data = ravyn_iokit_var_is_data(view);
    if (size >> VM_KERNEL_POINTER_SIGNIFICANT_BITS)
        panic("IOKit typed free: absurd size");
    if (data) {
        ravyn_kfree_data(address, size);
    } else {
        if (ravyn_kalloc_is_data(address)) panic("IOKit typed free: data heap mismatch");
        kfree(address, size);
    }
}
'''
p=x/"iokit/Kernel/IOLib.cpp";p.write_text(p.read_text()+code)
edit("config/IOKit.exports","_IOMallocZero","_IOMallocZero\n_IOMallocData\n_IOFreeData\n_IOMallocTypeImpl\n_IOFreeTypeImpl\n_IOMallocTypeVarImpl\n_IOFreeTypeVarImpl")
(r/"logs/monterey-iokit-allocator-source.json").write_text(json.dumps({"files":files,"descriptor_support":"unprocessed external fixed/variable pinned ABI; processed descriptors rejected","data_heap":"separate size-class zones and physical-memory-sized dedicated VA submap; no pointer-heap fallback","runtime":"UNTESTED"},indent=2)+"\n")
print("Implemented six IOKit allocation/free APIs and isolated data storage; build pending.")