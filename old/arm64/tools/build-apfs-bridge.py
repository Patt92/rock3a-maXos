#!/usr/bin/env python3
"""Build the APFS bridge, Unicode normalization, and packaging for ravynOS ARM64."""
import argparse
import json
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent
ARM = HERE.parent
BUILD_APFS = ARM / "build/recovery-apfs-01"
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--adapt-probe", action="store_true")
options = parser.parse_args()
if options.adapt_probe:
    BUILD_APFS /= "host-media-probe"
XNU_REF = ARM.parent / "src/apple-xnu-8020.140.41-reference"

# Read missing symbols from apfs-kernel-object.json
object_report = json.loads((BUILD_APFS / "apfs-kernel-object.json").read_text())
missing_from_host = object_report["missing_from_host"]

reserved_stubs = [s for s in missing_from_host if "RESERVED" in s]
print(f"Generating stubs for {len(reserved_stubs)} reserved vtable methods...")

# Write apfs-constructors.S
asm_source = BUILD_APFS / "apfs-constructors.S"
asm_source.write_text('''// APFS static initializer caller
.text
.p2align 2
.globl _ravyn_call_apfs_constructors
_ravyn_call_apfs_constructors:
    stp x29, x30, [sp, #-16]!
    mov x29, sp
    bl __GLOBAL__sub_I_apfs_iokit.cpp
    bl __GLOBAL__sub_I_apfs_filter.cpp
    ldp x29, x30, [sp], #16
    ret
''')

bridge_source = BUILD_APFS / "apfs-bridge.cpp"
with bridge_source.open("w") as f:
    f.write('''// APFS Bridge and Runtime Compatibility for ravynOS ARM64
#include <sys/types.h>
#include <sys/systm.h>
#include <IOKit/IOService.h>
#include <IOKit/IOLib.h>
#include <IOKit/storage/IOStorage.h>

#include "native-policy-pac.h"

extern "C" {
    extern const struct native_pac_fixup rvn_apfs_fixups_begin[], rvn_apfs_fixups_end[];
    extern const struct native_pac_fixup rvn_zlib_fixups_begin[], rvn_zlib_fixups_end[];
    extern bool fscomp_zlib_register_all(void *self, void *provider);
    extern void *decmpfs_ctx;
    extern unsigned char rvn_apfs_const_begin[], rvn_apfs_const_end[];
    extern unsigned char rvn_apfs_data_begin[], rvn_apfs_data_end[];
    extern void ravyn_call_apfs_constructors(void);
    extern int apfs_module_start(void *kmod, void *data);
    extern void *apfs_kmod_info;
    extern int ravyn_kernel_pauth_status(void);
}

// PAC Fixup Preparation
extern "C" int ravyn_native_apfs_prepare(void) {
    if (ravyn_kernel_pauth_status() != 1) {
        printf("RAVYN_APFS: Warning, kernel pauth inactive (status=%d)\\n", ravyn_kernel_pauth_status());
    }
    const struct native_pac_fixup *row = rvn_apfs_fixups_begin;
    const struct native_pac_fixup *end = rvn_apfs_fixups_end;
    size_t count = 0;
    while (row < end) {
        uintptr_t authenticated = native_sign_fixup(row);
        *(uintptr_t *)row->slot = authenticated;
        row++;
        count++;
    }
    const struct native_pac_fixup *zrow = rvn_zlib_fixups_begin;
    const struct native_pac_fixup *zend = rvn_zlib_fixups_end;
    size_t zcount = 0;
    while (zrow < zend) {
        *(uintptr_t *)zrow->slot = native_sign_fixup(zrow);
        zrow++;
        zcount++;
    }
    printf("RAVYN_APFS: Signed %zu PAC fixups (+%zu fscomp-zlib)\\n", count, zcount);
    return 0;
}

// APFS Subsystem Initialization
extern "C" int ravyn_native_apfs_init(void) {
    printf("RAVYN_APFS: Preparing native Big Sur APFS provider...\\n");
    ravyn_native_apfs_prepare();

    printf("RAVYN_APFS: Pre-mod loading with OSMetaClass...\\n");
    void *loadHandle = OSMetaClass::preModLoad("__kernel__");

    printf("RAVYN_APFS: Running IOKit and Filter static initializers...\\n");
    ravyn_call_apfs_constructors();

    OSReturn post_ret = OSMetaClass::postModLoad(loadHandle);
    printf("RAVYN_APFS: postModLoad returned 0x%x\\n", (unsigned int)post_ret);

    printf("RAVYN_APFS: Starting APFS kmod...\\n");
    int ret = apfs_module_start(&apfs_kmod_info, NULL);
    printf("RAVYN_APFS: apfs_module_start returned %d\\n", ret);

    return ret;
}

// Reserved VTable Padding Methods
''')
    for sym in sorted(reserved_stubs):
        f.write(f'extern "C" void {sym[1:]}(void) {{}}\n')

    f.write('''
// Memory Allocation Wrappers
extern "C" {
    extern void * OSMalloc(uint32_t size, void *tag);
    extern void OSFree(void *addr, uint32_t size, void *tag);
    extern void * OSMalloc_Tagalloc(const char *name, uint32_t flags);
    extern void OSMalloc_Tagfree(void *tag);

    void * IOMalloc_external(vm_size_t size) { return IOMalloc(size); }
    void * OSMalloc_external(uint32_t size, void *tag) { return OSMalloc(size, tag); }
    void OSFree_external(void *addr, uint32_t size, void *tag) { OSFree(addr, size, tag); }
    void * OSMalloc_Tagalloc_external(const char *name, uint32_t flags) { return OSMalloc_Tagalloc(name, flags); }
    void OSMalloc_Tagfree_external(void *tag) { OSMalloc_Tagfree(tag); }
}

// Zone Allocator Compatibility Wrapper
extern "C" {
    void * rvn_apfs_zone_create(const char *name, vm_size_t size, uint64_t flags) {
        const uint64_t supported = 0x00000010 | 0x00000020 | 0x02000000 | 0x04000000 |
                                   0x08000000 | 0x10000000 | 0x20000000 | 0x40000000;
        zone_create_flags_t sanitized = (zone_create_flags_t)(flags & supported);
        printf("RAVYN_APFS: zone_create '%s' size=%lu flags=0x%llx (sanitized=0x%x)\\n",
               name ? name : "null", (unsigned long)size, (unsigned long long)flags, (unsigned int)sanitized);
        return (void *)zone_create(name, size, sanitized);
    }
}

// OSNumber Allocator
extern "C" {
    void * _ZN8OSNumbernwEm(unsigned long size) { return IOMalloc(size); }
    void _ZN8OSNumberdlEPvm(void *p, unsigned long size) { if (p) IOFree(p, size); }
}

// CoreCrypto Wrappers
extern "C" {
    extern void * rvn_cc_ccsha512_di;
    void * rvn_cc_ccsha512_256_di = (void*)&rvn_cc_ccsha512_di;

    int rvn_cc_cc_cmp_safe(size_t len, const void *ptr1, const void *ptr2) {
        const unsigned char *p1 = (const unsigned char *)ptr1;
        const unsigned char *p2 = (const unsigned char *)ptr2;
        int diff = 0;
        for (size_t i = 0; i < len; ++i) {
            diff |= (p1[i] ^ p2[i]);
        }
        return diff;
    }
}

// VFS VNOP Descriptor
extern "C" {
    struct vnodeop_desc {
        int vdesc_offset;
        const char *vdesc_name;
        int vdesc_flags;
        int *vdesc_vp_offsets;
        int vdesc_vpp_offset;
        int vdesc_cred_offset;
        int vdesc_proc_offset;
        int vdesc_componentname_offset;
        int vdesc_context_offset;
        int (*vdesc_call)(void *);
    };
    struct vnodeop_desc vnop_verify_desc = {
        0, "verify", 0x10000, NULL, -1, -1, -1, -1, -1, NULL
    };
}

// AppleEffaceableStorage Stubs
extern "C" {
    void * _ZN22AppleEffaceableStorage9metaClassE = (void*)0x1000;
    int _ZN22AppleEffaceableStorage9getLockerEjPvPyb(unsigned int a, void *b, unsigned long long *c, bool d) { return -1; }
    int _ZN22AppleEffaceableStorage9setLockerEjPKvyb(unsigned int a, const void *b, unsigned long long c, bool d) { return -1; }
    int _ZN22AppleEffaceableStorage12effaceLockerEjb(unsigned int a, bool b) { return -1; }
    int _ZN22AppleEffaceableStorage14spaceForLockerEjPy(unsigned int a, unsigned long long *b) { return -1; }
}

// CoreAnalyticsHub Stubs
extern "C" {
    void * _ZN16CoreAnalyticsHub9metaClassE = (void*)0x2000;
    bool _ZN16CoreAnalyticsHub22analyticsSendEventLazyEP8OSStringP8OSObject(void *a, void *b) { return true; }
}

// Thread FS Private Storage
static uint64_t g_thread_fs_private = 0;
extern "C" {
    int vfs_set_thread_fs_private(uint8_t tag, uint64_t fs_private) {
        g_thread_fs_private = fs_private;
        return 0;
    }
    int vfs_get_thread_fs_private(uint8_t tag, uint64_t *fs_private) {
        if (fs_private) *fs_private = g_thread_fs_private;
        return 0;
    }
}

// VFS Mount Flag Helpers
extern "C" {
    extern void mount_lock(void *);
    extern void mount_unlock(void *);

    void vfs_setmntsystem(void *mp) {
        if (mp) {
            mount_lock(mp);
            ((uint32_t *)mp)[0x74 / 4] |= 0x00000040;
            mount_unlock(mp);
        }
    }
    void vfs_setmntsystemdata(void *mp) {
        if (mp) {
            mount_lock(mp);
            ((uint32_t *)mp)[0x74 / 4] |= 0x00000040;
            mount_unlock(mp);
        }
    }
    void vfs_setmntswap(void *mp) {
        if (mp) {
            mount_lock(mp);
            ((uint32_t *)mp)[0x74 / 4] |= (0x00000040 | 0x00000100);
            mount_unlock(mp);
        }
    }
    int vnode_willberecycled(void *vp) { return 0; }
    void bufattr_markexpeditedmeta(void *bap) {}
    bool proc_ignores_content_protection(void *p) { return false; }
    bool proc_skip_mtime_update(void *p) { return false; }
    void task_update_physical_writes(void *t, int flavor, uint64_t size, int flags) {}
    int throttle_thread_io_tier_above_metadata(void) { return 0; }
    bool bsd_boot_to_recovery(int mode, void *uuid, bool reboot) { return false; }
}

// IOStorage Missing Methods
extern "C" {
    bool _ZN9IOStorage6attachEP9IOService(IOStorage *self, IOService *provider) {
        return self->IOService::attach(provider);
    }
    IOReturn _ZN9IOStorage16synchronizeCacheEP9IOService(IOStorage *self, IOService *client) {
        return 0;
    }
    IOReturn _ZN9IOStorage7discardEP9IOServiceyy(IOStorage *self, IOService *client, UInt64 byteStart, UInt64 byteCount) {
        return 0;
    }
    IOReturn _ZN9IOStorage5unmapEP9IOServiceP15IOStorageExtentjj(IOStorage *self, IOService *client, void *extents, UInt32 count, UInt32 options) {
        return 0;
    }
    IOReturn _ZN9IOStorage11synchronizeEP9IOServiceyyj(IOStorage *self, IOService *client, UInt64 byteStart, UInt64 byteCount, UInt32 options) {
        return 0;
    }
}

// Libkern Container VTable Compatibility Wrappers
extern "C" {
    extern void * rvn_apfs_base___ZTV12OSDictionary[];
    extern void * rvn_apfs_base___ZTV7OSArray[];
    extern void * rvn_apfs_base___ZTV5OSSet[];
    extern void * rvn_apfs_base___ZTV11OSSerialize[];
    extern void * rvn_apfs_base___ZTV6OSData[];
    extern void * rvn_apfs_base___ZTV8OSString[];
    extern void * rvn_apfs_base___ZTV8OSSymbol[];
    extern void * rvn_apfs_base___ZTV8OSNumber[];

    void * _ZN12OSDictionary12withCapacityEj(unsigned int capacity);
    void * _ZN9IOService15serviceMatchingEPKcP12OSDictionary(const char *name, void *table);
    void * _ZN9IOService16resourceMatchingEPKcP12OSDictionary(const char *name, void *table);
    void * _ZN9IOService23registryEntryIDMatchingEyP12OSDictionary(uint64_t entryID, void *table);
    void * _ZN7OSArray12withCapacityEj(unsigned int capacity);
    void * _ZN5OSSet12withCapacityEj(unsigned int capacity);
    void * _ZN11OSSerialize12withCapacityEj(unsigned int capacity);
    void * _ZN6OSData9withBytesEPKvj(const void *bytes, unsigned int len);
    void * _ZN8OSString11withCStringEPKc(const char *cStr);
    void * _ZN8OSString17withCStringNoCopyEPKc(const char *cStr);
    void * _ZN8OSSymbol17withCStringNoCopyEPKc(const char *cStr);
    void * _ZN8OSNumber10withNumberEyj(uint64_t value, unsigned int numberOfBits);

    void * rvn_apfs_OSDictionary_withCapacity(unsigned int capacity) {
        void *obj = _ZN12OSDictionary12withCapacityEj(capacity);
        if (obj) *(void **)obj = (void *)&rvn_apfs_base___ZTV12OSDictionary[2];
        return obj;
    }

    void * rvn_apfs_IOService_serviceMatching(const char *name, void *table) {
        void *obj = _ZN9IOService15serviceMatchingEPKcP12OSDictionary(name, table);
        if (obj) *(void **)obj = (void *)&rvn_apfs_base___ZTV12OSDictionary[2];
        return obj;
    }

    void * rvn_apfs_IOService_resourceMatching(const char *name, void *table) {
        void *obj = _ZN9IOService16resourceMatchingEPKcP12OSDictionary(name, table);
        if (obj) *(void **)obj = (void *)&rvn_apfs_base___ZTV12OSDictionary[2];
        return obj;
    }

    void * rvn_apfs_IOService_registryEntryIDMatching(uint64_t entryID, void *table) {
        void *obj = _ZN9IOService23registryEntryIDMatchingEyP12OSDictionary(entryID, table);
        if (obj) *(void **)obj = (void *)&rvn_apfs_base___ZTV12OSDictionary[2];
        return obj;
    }

    void * rvn_apfs_OSNumber_withNumber(uint64_t value, unsigned int numberOfBits) {
        void *obj = _ZN8OSNumber10withNumberEyj(value, numberOfBits);
        if (obj) *(void **)obj = (void *)&rvn_apfs_base___ZTV8OSNumber[2];
        return obj;
    }

    void * rvn_apfs_OSArray_withCapacity(unsigned int capacity) {
        void *obj = _ZN7OSArray12withCapacityEj(capacity);
        if (obj) *(void **)obj = (void *)&rvn_apfs_base___ZTV7OSArray[2];
        return obj;
    }

    void * rvn_apfs_OSSet_withCapacity(unsigned int capacity) {
        void *obj = _ZN5OSSet12withCapacityEj(capacity);
        if (obj) *(void **)obj = (void *)&rvn_apfs_base___ZTV5OSSet[2];
        return obj;
    }

    void * rvn_apfs_OSSerialize_withCapacity(unsigned int capacity) {
        void *obj = _ZN11OSSerialize12withCapacityEj(capacity);
        if (obj) *(void **)obj = (void *)&rvn_apfs_base___ZTV11OSSerialize[2];
        return obj;
    }

    void * rvn_apfs_OSData_withBytes(const void *bytes, unsigned int len) {
        void *obj = _ZN6OSData9withBytesEPKvj(bytes, len);
        if (obj) *(void **)obj = (void *)&rvn_apfs_base___ZTV6OSData[2];
        return obj;
    }

    void * rvn_apfs_OSString_withCString(const char *cStr) {
        void *obj = _ZN8OSString11withCStringEPKc(cStr);
        if (obj) *(void **)obj = (void *)&rvn_apfs_base___ZTV8OSString[2];
        return obj;
    }

    void * rvn_apfs_OSString_withCStringNoCopy(const char *cStr) {
        void *obj = _ZN8OSString17withCStringNoCopyEPKc(cStr);
        if (obj) *(void **)obj = (void *)&rvn_apfs_base___ZTV8OSString[2];
        return obj;
    }

    void * rvn_apfs_OSSymbol_withCStringNoCopy(const char *cStr) {
        void *obj = _ZN8OSSymbol17withCStringNoCopyEPKc(cStr);
        if (obj) *(void **)obj = (void *)&rvn_apfs_base___ZTV8OSSymbol[2];
        return obj;
    }

    void _ZN11OSSerialize9MetaClassD0Ev(void) {}
    void _ZN6OSData9MetaClassD0Ev(void) {}
    void _ZN8OSNumber9MetaClassD0Ev(void) {}
    void _ZN8OSString9MetaClassD0Ev(void) {}
    void _ZN8OSSymbol9MetaClassD0Ev(void) {}
}
''')

if options.adapt_probe:
    with bridge_source.open("a") as f:
        f.write("""
#include <IOKit/storage/IOMedia.h>
#include <vm/vm_kern.h>
#include "apfs-registry-dispatch.h"

extern "C" kern_return_t
rvn_apfs_kmem_alloc(vm_map_t map, vm_offset_t *address, vm_size_t size)
{
    // The embedded provider has no separately registered OSKext allocation
    // site. Account its wired allocations as kext memory explicitly.
    return kmem_alloc(map, address, size, VM_KERN_MEMORY_KEXT);
}

extern "C" const char *
rvn_apfs_host_media_string_cstr(const OSString *value)
{
    return value->OSString::getCStringNoCopy();
}

extern "C" OSObject *
rvn_apfs_host_media_get_property(const IORegistryEntry *entry, const char *key)
{
    if (!entry || !key)
        return nullptr;
    using GetPropM = OSObject *(*)(const IORegistryEntry *, const char *);
    auto native = apfsIOKitMethod<GetPropM>(entry, 0x2d8);
    OSObject *res = native ? native(entry, key) : entry->getProperty(key);
    if (strcmp(key, "BSD Major") == 0 || strcmp(key, "BSD Minor") == 0) {
        IOLog("RAVYN_APFS: host_media_get_property entry=%p key=%s res=%p\\n", entry, key, res);
    }
    return res;
}

extern "C" OSObject *
rvn_apfs_host_media_get_property_in_plane(const IOMedia *media, const char *key,
    const IORegistryPlane *plane, IOOptionBits options)
{
    return media->getProperty(key, plane, options);
}

extern "C" OSObject *
rvn_apfs_host_media_copy_property_in_plane(const IORegistryEntry *entry, const char *key,
    const IORegistryPlane *plane, IOOptionBits options)
{
    using Method = OSObject *(*)(const IORegistryEntry *, const char *, const IORegistryPlane *, IOOptionBits);
    auto method = apfsIOKitMethod<Method>(entry, 0x138);
    return method ? method(entry, key, plane, options) : entry->copyProperty(key, plane, options);
}

extern "C" OSObject *
rvn_apfs_host_media_iterator_next_object(OSIterator *iterator)
{
    // Big Sur OSIterator: reset 0x138, isValid 0x140, getNextObject 0x148.
    // The iterator may be host-built (embedded vtable) or provider-built.
    using Method = OSObject *(*)(OSIterator *);
    auto method = apfsIOKitMethod<Method>(iterator, 0x148);
    OSObject *result = method ? method(iterator) : iterator->getNextObject();
    IOLog("RAVYN_APFS: iterator_next it=%p vptr=%p provider_slot=%d result=%p rvptr=%p\\n",
        iterator, *(void **)iterator, method != nullptr, result,
        result ? *(void **)result : nullptr);
    return result;
}

extern "C" OSObject *
rvn_apfs_host_media_copy_symbol_property_in_plane(const IORegistryEntry *entry, const OSSymbol *key,
    const IORegistryPlane *plane, IOOptionBits options)
{
    using Method = OSObject *(*)(const IORegistryEntry *, const OSSymbol *, const IORegistryPlane *, IOOptionBits);
    auto method = apfsIOKitMethod<Method>(entry, 0x148);
    return method ? method(entry, key, plane, options) : entry->copyProperty(key, plane, options);
}

extern "C" bool
rvn_apfs_host_media_set_string_property(IOMedia *media, const char *key, const char *value)
{
    return media->setProperty(key, value);
}

extern "C" IOOptionBits
rvn_apfs_host_media_attributes(const IOMedia *media)
{
    return media->getAttributes();
}

extern "C" bool
rvn_apfs_host_media_is_writable(const IOMedia *media)
{
    return media->isWritable();
}

extern "C" bool
rvn_apfs_host_media_is_formatted(const IOMedia *media)
{
    return media->isFormatted();
}

extern "C" UInt64
rvn_apfs_host_media_block_size(const IOMedia *media)
{
    return media->getPreferredBlockSize();
}

extern "C" UInt64
rvn_apfs_host_media_size(const IOMedia *media)
{
    return media->getSize();
}

extern "C" bool
rvn_apfs_host_media_open(IOMedia *media, IOService *client, IOOptionBits options,
    IOStorageAccess access)
{
    using OpenM = bool (*)(IOMedia *, IOService *, IOOptionBits, IOStorageAccess);
    auto native = apfsIOKitMethod<OpenM>(media, 0x880);
    bool ok = native ? native(media, client, options, access) : media->open(client, options, access);
    IOLog("RAVYN_APFS: media_open media=%p opts=0x%x access=%d ok=%d\\n", media, (unsigned)options, (int)access, ok);
    static bool fscomp_registered = false;
    if (!fscomp_registered && decmpfs_ctx != NULL) {
        fscomp_registered = true;
        bool zret = fscomp_zlib_register_all(NULL, NULL);
        IOLog("RAVYN_APFS: fscomp_zlib_register_all returned %d\\n", (int)zret);
    }
    return ok;
}

extern "C" IOReturn
rvn_apfs_host_media_read(IOMedia *media, IOService *client, UInt64 offset,
    IOMemoryDescriptor *buffer, IOStorageAttributes *attributes, UInt64 *actual)
{
    {
        using ReadM = IOReturn (*)(IOMedia *, IOService *, UInt64, IOMemoryDescriptor *, IOStorageAttributes *, UInt64 *);
        auto native = apfsIOKitMethod<ReadM>(media, 0x888);
        if (native) {
            IOLog("RAVYN_APFS: media_read native media=%p off=0x%llx\\n", media, offset);
            IOReturn nrc = native(media, client, offset, buffer, attributes, actual);
            IOLog("RAVYN_APFS: media_read native rc=0x%x\\n", nrc);
            return nrc;
        }
    }
    UInt64 len = buffer ? buffer->getLength() : 0;
    IOLog("RAVYN_APFS: media_read media=%p off=0x%llx len=0x%llx\\n", media, offset, len);
    IOReturn rc = static_cast<IOStorage *>(media)->read(client, offset, buffer, attributes, actual);
    IOLog("RAVYN_APFS: media_read rc=0x%x actual=0x%llx\\n", rc, actual ? *actual : 0ULL);
    return rc;
}

extern "C" IOReturn
rvn_apfs_host_media_md_prepare(IOMemoryDescriptor *md, IODirection direction)
{
    using M = IOReturn (*)(IOMemoryDescriptor *, IODirection);
    auto m = apfsIOKitMethod<M>(md, 0x218);
    IOReturn rc = m ? m(md, direction) : md->prepare(direction);
    IOLog("RAVYN_APFS: md_prepare md=%p native=%d rc=0x%x\\n", md, m != nullptr, rc);
    return rc;
}

extern "C" IOReturn
rvn_apfs_host_media_md_complete(IOMemoryDescriptor *md, IODirection direction)
{
    using M = IOReturn (*)(IOMemoryDescriptor *, IODirection);
    auto m = apfsIOKitMethod<M>(md, 0x220);
    return m ? m(md, direction) : md->complete(direction);
}

extern "C" IOByteCount
rvn_apfs_host_media_md_get_length(const IOMemoryDescriptor *md)
{
    using M = IOByteCount (*)(const IOMemoryDescriptor *);
    auto m = apfsIOKitMethod<M>(md, 0x1f0);
    return m ? m(md) : md->getLength();
}

extern "C" void
rvn_apfs_host_media_number_add(OSNumber *number, SInt64 value)
{
    using M = void (*)(OSNumber *, SInt64);
    auto m = apfsIOKitMethod<M>(number, 0x178);
    if (m) m(number, value); else number->addValue(value);
}

extern "C" void
rvn_apfs_host_media_async_read(IOStorage *provider, IOService *client, UInt64 offset,
    IOMemoryDescriptor *buffer, IOStorageAttributes *attributes, IOStorageCompletion *completion)
{
    using M = void (*)(IOStorage *, IOService *, UInt64, IOMemoryDescriptor *,
        IOStorageAttributes *, IOStorageCompletion *);
    auto m = apfsIOKitMethod<M>(provider, 0x8a0);
    IOLog("RAVYN_APFS: async_read provider=%p native=%d off=0x%llx\\n", provider, m != nullptr, offset);
    if (m) m(provider, client, offset, buffer, attributes, completion);
    else provider->read(client, offset, buffer, attributes, completion);
}

extern "C" void
rvn_apfs_host_media_close(IOMedia *media, IOService *client, IOOptionBits options)
{
    using CloseM = void (*)(IOMedia *, IOService *, IOOptionBits);
    auto native = apfsIOKitMethod<CloseM>(media, 0x608);
    if (native) native(media, client, options); else media->close(client, options);
}

extern "C" bool
rvn_apfs_host_media_string_equals_cstr(const OSString *str, const char *rhs)
{
    if (!str || !rhs)
        return false;
    using EqualsM = bool (*)(const OSString *, const char *);
    auto native = apfsIOKitMethod<EqualsM>(str, 0x178);
    return native ? native(str, rhs) : str->isEqualTo(rhs);
}

extern "C" OSObject *
rvn_apfs_host_media_dict_get_object(const OSDictionary *dict, const char *key)
{
    if (!dict || !key)
        return nullptr;
    using GetObjM = OSObject *(*)(const OSDictionary *, const char *);
    auto native = apfsIOKitMethod<GetObjM>(dict, 0x238);
    return native ? native(dict, key) : dict->getObject(key);
}

extern "C" OSObject *
rvn_apfs_host_media_copy_property_cstr(const IORegistryEntry *entry, const char *key)
{
    if (!entry || !key)
        return nullptr;
    using CopyPropM = OSObject *(*)(const IORegistryEntry *, const char *);
    auto native = apfsIOKitMethod<CopyPropM>(entry, 0x308);
    return native ? native(entry, key) : entry->copyProperty(key);
}

extern "C" IORegistryEntry *
rvn_apfs_host_media_get_parent_entry(const IORegistryEntry *entry, const IORegistryPlane *plane)
{
    if (!entry)
        return nullptr;
    using GetParentM = IORegistryEntry *(*)(const IORegistryEntry *, const IORegistryPlane *);
    auto native = apfsIOKitMethod<GetParentM>(entry, 0x338);
    return native ? native(entry, plane) : entry->getParentEntry(plane);
}

extern "C" const void *
rvn_apfs_host_media_data_bytes(const OSData *data)
{
    if (!data)
        return nullptr;
    using BytesM = const void *(*)(const OSData *);
    auto native = apfsIOKitMethod<BytesM>(data, 0x198);
    return native ? native(data) : data->getBytesNoCopy();
}

extern "C" unsigned int
rvn_apfs_host_media_data_length(const OSData *data)
{
    if (!data)
        return 0;
    using LenM = unsigned int (*)(const OSData *);
    auto native = apfsIOKitMethod<LenM>(data, 0x160);
    return native ? native(data) : data->getLength();
}

extern "C" unsigned int
rvn_apfs_host_media_number_u32(const OSNumber *num)
{
    if (!num)
        return 0;
    using U32M = unsigned int (*)(const OSNumber *);
    auto native = apfsIOKitMethod<U32M>(num, 0x168);
    return native ? native(num) : num->unsigned32BitValue();
}

extern "C" OSIterator *
rvn_apfs_host_media_get_child_iterator(const IORegistryEntry *entry, const IORegistryPlane *plane)
{
    if (!entry)
        return nullptr;
    using GetChildItM = OSIterator *(*)(const IORegistryEntry *, const IORegistryPlane *);
    auto native = apfsIOKitMethod<GetChildItM>(entry, 0x340);
    return native ? native(entry, plane) : entry->getChildIterator(plane);
}
""")

print(f"Generated {bridge_source} and {asm_source}")

# Load compilation flags
base_flags = json.loads((ARM / "logs/iohid-embedded-commands.json").read_text())[0]
base_flags = base_flags[:base_flags.index("-c")]
pac_header_dir = ARM / "build/recovery-native-sandbox-85"

# Compile apfs-constructors.S
asm_obj = BUILD_APFS / "apfs-constructors.o"
subprocess.run(["/usr/bin/clang", "-target", "aarch64-apple-darwin19.6", "-c", str(asm_source), "-o", str(asm_obj)], check=True)

# Compile vfs_unicode.c
c_flags = [f for f in base_flags if not f.startswith("-std=")]
c_flags[0] = "/usr/bin/clang"
c_flags += ["-std=gnu11", f"-I{XNU_REF}/bsd", "-Wno-everything"]
vfs_unicode_src = XNU_REF / "bsd/vfs/vfs_unicode.c"
vfs_unicode_obj = BUILD_APFS / "vfs_unicode.o"
print("Compiling vfs_unicode.c...")
subprocess.run(c_flags + ["-c", str(vfs_unicode_src), "-o", str(vfs_unicode_obj)], check=True)

# Compile apfs-bridge.cpp
cpp_flags = list(base_flags) + [f"-I{ARM / 'tools'}"]
cpp_flags += [
    f"-I{pac_header_dir}",
    f"-I{XNU_REF}/bsd",
    f"-I{ARM.parent}/src/ravynos/Kernel/Extensions/IOStorageFamily",
    "-Wno-everything"
]
apfs_bridge_obj = BUILD_APFS / "apfs-bridge.o"
print("Compiling apfs-bridge.cpp...")
subprocess.run(cpp_flags + ["-c", str(bridge_source), "-o", str(apfs_bridge_obj)], check=True)

# Create libapfs_kernel.a
archive_path = BUILD_APFS / "libapfs_kernel.a"
print(f"Archiving objects into {archive_path}...")
apfs_kernel_obj = BUILD_APFS / "apfs-kernel.o"
fscomp_zlib_obj = BUILD_APFS / "fscomp-zlib-kernel.o"
subprocess.run(["llvm-ar", "rcs", str(archive_path),
                str(apfs_kernel_obj), str(fscomp_zlib_obj), str(vfs_unicode_obj), str(apfs_bridge_obj), str(asm_obj)], check=True)

print(f"Built {archive_path} ({archive_path.stat().st_size} bytes)")
