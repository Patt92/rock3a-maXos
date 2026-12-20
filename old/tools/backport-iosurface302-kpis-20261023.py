#!/usr/bin/env python3
"""Backport the actual Monterey IOSurface dependencies, preserving prior edits.

Reference implementations are pinned in apple-xnu-8020.140.41-reference.
This does not modify the proprietary driver or manufacture successful results.
"""
from pathlib import Path
import hashlib
import json
import shutil

root = Path('/mnt/build/ravynOS')
src = root / 'src/ravynos/Kernel/xnu'
ref = root / 'src/apple-xnu-8020.140.41-reference'
snapshot = root / 'build/iosurface302-backport-20261023-before'
assert not snapshot.exists(), 'Refuse to apply the backport twice'
changes = {}
pending = {}
original = {}


def edit(path, transform):
    p = src / path
    if path not in original:
        original[path] = p.read_text() if p.exists() else None
    old = pending.get(path, original[path])
    new = transform(old)
    assert old != new, path
    pending[path] = new
    before = original[path]
    changes[path] = {'before': hashlib.sha256(before.encode()).hexdigest() if before else None,
                     'after': hashlib.sha256(new.encode()).hexdigest()}


def replace(old, a, b):
    assert old.count(a) == 1, (a[:100], old.count(a))
    return old.replace(a, b, 1)


def append(path, text):
    edit(path, lambda s: s + '\n' + text + '\n')


def take(path, start, end):
    text = (ref / path).read_text()
    a = text.index(start)
    b = text.index(end, a)
    return text[a:b]


# Copy the actual shared-pointer ownership implementation rather than assuming
# that a C++ smart-pointer reference has the semantics of a borrowed raw pointer.
for name in ('OSSharedPtr.h', 'intrusive_shared_ptr.h'):
    rel = 'libkern/libkern/c++/' + name
    edit(rel, lambda old, rel=rel: (ref / rel).read_text())
edit('libkern/libkern/c++/Makefile', lambda s: replace(s, '          OSPtr.h \\\n',
     '          OSPtr.h \\\n          OSSharedPtr.h \\\n          intrusive_shared_ptr.h \\\n'))

# The named uint64 enum is significant to the six-argument C++ constructor ABI.
edit('osfmk/kern/zalloc.h', lambda s: replace(replace(s,
    'typedef uint64_t zone_create_flags_t;\n', ''),
    'enum { ZC_READONLY=0x00800000, ZC_ZFREE_CLEARMEM=0x02000000,\n       ZC_NOGC=0x04000000, ZC_NOCACHING=0x00000020 };',
    '__options_decl(zone_create_flags_t, uint64_t, {\n'
    ' ZC_NONE=0, ZC_NOCACHING=0x00000020, ZC_READONLY=0x00800000,\n'
    ' ZC_ZFREE_CLEARMEM=0x02000000, ZC_NOGC=0x04000000,\n'
    ' ZC_NOENCRYPT=0x08000000, ZC_ALIGNMENT_REQUIRED=0x10000000,\n'
    ' ZC_NOGZALLOC=0x20000000, ZC_NOCALLOUT=0x40000000\n});'))
edit('osfmk/kern/zalloc.h', lambda s: replace(s,
    '\t/* future    */ _reserved          :33;',
    '\t/* boolean_t */ zero_on_free       :1,\n\t/* future    */ _reserved          :32;'))
edit('osfmk/kern/zalloc.h', lambda s: replace(s,
    'extern zone_id_t zone_create_ro(',
    'extern zone_t zone_create(const char *, vm_size_t, zone_create_flags_t);\n'
    'extern void *zalloc_flags(zone_t, zalloc_flags_t);\n'
    'extern void kern_os_zfree(zone_t, void *, vm_size_t);\n\n'
    'extern zone_id_t zone_create_ro('))
edit('osfmk/kern/zalloc.c', lambda s: replace(s,
    '\tz->clear_memory = FALSE;',
    '\tz->clear_memory = FALSE;\n\tz->zero_on_free = FALSE;'))
edit('osfmk/kern/zalloc.c', lambda s: replace(s,
    '\t\tpoison = zfree_poison_element(zone, elem);',
    '\t\tif (zone->zero_on_free) {\n'
    '\t\t\tbzero(addr, zone->elem_size);\n'
    '\t\t}\n\t\tpoison = zfree_poison_element(zone, elem);'))
append('osfmk/kern/zalloc.c', r'''
/* XNU 8020 allocation contracts on the native Darwin 19 zone allocator.
 * Ordinary zones remain ordinary zone_t objects; never alias a modern view.
 */
zone_t
zone_create(const char *name, vm_size_t size, zone_create_flags_t flags)
{
    const uint64_t supported = ZC_NOCACHING | ZC_ZFREE_CLEARMEM | ZC_NOGC |
        ZC_NOENCRYPT | ZC_ALIGNMENT_REQUIRED | ZC_NOGZALLOC | ZC_NOCALLOUT;
    if (!name || !size || ((uint64_t)flags & ~supported))
        panic("zone_create: unsupported flags 0x%llx", (uint64_t)flags);
    zone_t zone = zinit(size, 0, 0, name);
    if (zone == ZONE_NULL) panic("zone_create: allocation failed");
    /* Disable caching for these new zones: every free traverses the clearing
     * path above, including on kernels built with CONFIG_ZCACHE enabled. */
    zone_change(zone, Z_CACHING_ENABLED, FALSE);
    zone->zero_on_free = (flags & ZC_ZFREE_CLEARMEM) != 0;
    if (flags & ZC_NOGC) zone_change(zone, Z_COLLECT, FALSE);
    if (flags & ZC_NOENCRYPT) zone_change(zone, Z_NOENCRYPT, TRUE);
    if (flags & ZC_ALIGNMENT_REQUIRED) zone_change(zone, Z_ALIGNMENT_REQUIRED, TRUE);
    if (flags & ZC_NOGZALLOC) zone_change(zone, Z_GZALLOC_EXEMPT, TRUE);
    if (flags & ZC_NOCALLOUT) zone_change(zone, Z_NOCALLOUT, TRUE);
    return zone;
}

void *
zalloc_flags(zone_t zone, zalloc_flags_t flags)
{
    const zalloc_flags_t supported = Z_NOWAIT | Z_NOPAGEWAIT | Z_ZERO | Z_NOFAIL;
    if (zone == ZONE_NULL || (flags & ~supported) ||
        ((flags & Z_NOFAIL) && (flags & Z_NOWAIT)))
        panic("zalloc_flags: invalid zone/flags 0x%x", flags);
    void *address;
    if (flags & Z_NOWAIT) address = zalloc_noblock(zone);
    else if (flags & Z_NOPAGEWAIT) address = zalloc_nopagewait(zone);
    else address = zalloc(zone);
    if (!address && (flags & Z_NOFAIL)) panic("zalloc_flags: no-fail allocation failed");
    if (address && (flags & Z_ZERO)) {
        vm_size_t size = zone->elem_size;
#if KASAN_ZALLOC
        size -= 2 * zone->kasan_redzone;
#endif
        bzero(address, size);
    }
    return address;
}

void
kern_os_zfree(zone_t zone, void *address, vm_size_t size)
{
    if (!address) return;
    zone_t owner = ZONE_NULL;
    vm_size_t element_size = zone_element_size(address, &owner);
    if (zone != ZONE_NULL && element_size && owner == zone) {
        if (size > element_size) panic("kern_os_zfree: size exceeds zone element");
        zfree(zone, address);
    } else {
        /* OSObject::operator new in this tree uses kalloc_tag_bt. Subclasses
         * that override allocation therefore keep its matching sized free. */
        kfree(address, size);
    }
}
''')

edit('libkern/libkern/c++/OSMetaClass.h', lambda s: replace(s,
    '#include <kern/debug.h>', '#include <kern/debug.h>\n#if KERNEL_PRIVATE\n#include <kern/zalloc.h>\n#endif'))
edit('libkern/libkern/c++/OSMetaClass.h', lambda s: replace(s,
    '\t    unsigned int         classSize);',
    '\t    unsigned int         classSize);\n\n'
    '#if KERNEL_PRIVATE\n\tOSMetaClass(const char *className, const OSMetaClass *superclass,\n'
    '\t    unsigned int classSize, zone_t *zone, const char *zoneName,\n'
    '\t    zone_create_flags_t flags);\n#endif'))
ctor = take('libkern/c++/OSMetaClass.cpp',
    'OSMetaClass::OSMetaClass(\n\tconst char        * inClassName',
    '/*********************************************************************\n*********************************************************************/\nOSMetaClass::~OSMetaClass()')
assert 'zone_create(zone_name' in ctor
edit('libkern/c++/OSMetaClass.cpp', lambda s: replace(s,
    'OSMetaClass::~OSMetaClass()', ctor + '\nOSMetaClass::~OSMetaClass()'))

append('iokit/Kernel/IOLib.cpp', '''void *
IOMallocZeroData(vm_size_t size)
{
    return ravyn_kalloc_data(size, TRUE);
}''')
edit('iokit/IOKit/IOLib.h', lambda s: replace(s,
    'void *IOMallocData(', 'void *IOMallocZeroData(vm_size_t size);\nvoid *IOMallocData('))

edit('libkern/libkern/c++/OSSet.h', lambda s: replace(s,
    'class OSArray;', 'template <typename T> class OSSharedPtr;\nclass OSArray;'))
edit('libkern/libkern/c++/OSSet.h', lambda s: replace(s,
    '\tvirtual bool setObject(const OSMetaClassBase * anObject);',
    '\tvirtual bool setObject(const OSMetaClassBase * anObject);\n'
    '\tbool setObject(const OSSharedPtr<const OSMetaClassBase>& anObject);'))
edit('libkern/c++/OSSet.cpp', lambda s: replace(s,
    '#include <libkern/c++/OSSet.h>',
    '#include <libkern/c++/OSSet.h>\n#include <libkern/c++/OSSharedPtr.h>'))
append('libkern/c++/OSSet.cpp', '''bool
OSSet::setObject(const OSSharedPtr<const OSMetaClassBase>& object)
{
    return setObject(object.get());
}''')
edit('iokit/IOKit/IOUserClient.h', lambda s: replace(s,
    'class IOUserClient;', 'template <typename T> class OSSharedPtr;\nclass IOUserClient;'))
edit('iokit/IOKit/IOUserClient.h', lambda s: replace(s,
    '\tstatic IOReturn copyObjectForPortNameInTask(task_t task, mach_port_name_t port_name,',
    '\tstatic IOReturn copyObjectForPortNameInTask(task_t task, mach_port_name_t port_name,\n'
    '\t    OSSharedPtr<OSObject>& object);\n'
    '\tstatic IOReturn copyObjectForPortNameInTask(task_t task, mach_port_name_t port_name,'))
edit('iokit/Kernel/IOUserClient.cpp', lambda s: replace(s,
    '#include <IOKit/IOUserClient.h>',
    '#include <IOKit/IOUserClient.h>\n#include <libkern/c++/OSSharedPtr.h>'))
append('iokit/Kernel/IOUserClient.cpp', '''IOReturn
IOUserClient::copyObjectForPortNameInTask(task_t task, mach_port_name_t name,
    OSSharedPtr<OSObject>& object)
{
    OSObject *raw = NULL;
    IOReturn result = copyObjectForPortNameInTask(task, name, &raw);
    object.reset(raw, OSNoRetain); /* raw lookup transfers an existing +1 */
    return result;
}''')
edit('iokit/IOKit/IORegistryEntry.h', lambda s: replace(s,
    '\tvirtual unsigned int getDepth( const IORegistryPlane * plane ) const;',
    '\tvirtual unsigned int getDepth( const IORegistryPlane * plane ) const;\n'
    '\tbool propertyExists(const char *key, const IORegistryPlane *plane,\n'
    '\t    unsigned int options) const;'))
append('iokit/Kernel/IORegistryEntry.cpp', '''bool
IORegistryEntry::propertyExists(const char *key, const IORegistryPlane *plane,
    unsigned int options) const
{
    return getProperty(key, plane, options) != NULL;
}''')

# Private extension only: preserve all pre-existing reserved offsets and vtables.
edit('iokit/Kernel/IOKitKernelInternal.h', lambda s: replace(s,
    '\ttask_t                        creator;\n',
    '\ttask_t                        creator;\n\tvolatile uint64_t             descriptorID;\n'))
edit('iokit/IOKit/IOMemoryDescriptor.h', lambda s: replace(s,
    '\tvoid             setPreparationID( void );',
    '\tvoid             setPreparationID( void );\n'
    '\tuint64_t getDescriptorID(void);\n\tvoid setDescriptorID(void);\n'
    '\tuint64_t getDMAMapLength(uint64_t *offset);\n'
    '\tIOReturn ktraceEmitPhysicalSegments(void);'))
edit('iokit/IOKit/IOMemoryDescriptor.h', lambda s: replace(s,
    '\tstatic IOReturn memoryReferenceGetPageCounts(',
    '\tstatic uint64_t memoryReferenceGetDMAMapLength(IOMemoryReference *, uint64_t *);\n'
    '\tstatic IOReturn memoryReferenceGetPageCounts('))
edit('iokit/Kernel/IOMemoryDescriptor.cpp', lambda s: replace(s,
    '#include <sys/uio.h>', '#include <sys/uio.h>\n#include <sys/kdebug_kernel.h>'))
edit('iokit/Kernel/IOMemoryDescriptor.cpp', lambda s: replace(s,
    '\t\treserved = IONewZero(IOMemoryDescriptorReserved, 1);',
    '\t\tIOMemoryDescriptorReserved *created = IONewZero(IOMemoryDescriptorReserved, 1);\n'
    '\t\tif (created && !OSCompareAndSwapPtr(NULL, created, &reserved)) {\n'
    '\t\t\tIODelete(created, IOMemoryDescriptorReserved, 1);\n\t\t}'))
desc = take('iokit/Kernel/IOMemoryDescriptor.cpp',
    'void\nIOMemoryDescriptor::setDescriptorID( void )',
    'void\nIOMemoryDescriptor::setVMTags(')
dma = take('iokit/Kernel/IOMemoryDescriptor.cpp',
    'uint64_t\nIOMemoryDescriptor::getDMAMapLength(',
    'IOReturn\nIOMemoryDescriptor::getPageCounts(')
dmahelper = take('iokit/Kernel/IOMemoryDescriptor.cpp',
    'uint64_t\nIOGeneralMemoryDescriptor::memoryReferenceGetDMAMapLength(',
    'IOReturn\nIOGeneralMemoryDescriptor::memoryReferenceGetPageCounts(')
append('iokit/Kernel/IOMemoryDescriptor.cpp',
    'static const uint64_t kIODescriptorIDInvalid = 0;\n'
    'static volatile SInt64 gIOMDDescriptorID __attribute__((aligned(8))) = 0;\n' + desc + dmahelper + dma)
append('iokit/IOKit/IOTimeStamp.h', '''#ifndef IODBG_IOMDPA
#define IODBG_IOMDPA(code) KDBG_CODE(DBG_IOKIT, DBG_IOMDPA, code)
#define IOMDPA_MAPPED 1
#define IOMDPA_UNMAPPED 2
#define IOMDPA_SEGMENTS_PAGE 3
#define IOMDPA_SEGMENTS_LONG 4
#endif''')
phys = take('osfmk/vm/vm_user.c',
    'kern_return_t\nmach_memory_entry_phys_page_offset(',
    'kern_return_t\nmach_memory_entry_map_size(')
phys = phys.replace('mem_entry = mach_memory_entry_from_port(entry_port);',
    'if (!offset_p || !IP_VALID(entry_port) ||\n'
    '        ip_kotype(entry_port) != IKOT_NAMED_ENTRY) return KERN_INVALID_ARGUMENT;\n'
    '    mem_entry = (vm_named_entry_t)ip_get_kobject(entry_port);')
phys = phys.replace('object = vm_named_entry_to_vm_object(mem_entry);', 'object = mem_entry->backing.object;')
phys = phys.replace('vm_object_trunc_page(offset)', 'trunc_page_64(offset)')
append('osfmk/vm/vm_user.c', phys)
edit('osfmk/vm/vm_protos.h', lambda s: replace(s,
    'extern kern_return_t mach_memory_entry_get_page_counts(',
    'extern kern_return_t mach_memory_entry_phys_page_offset(ipc_port_t, vm_object_offset_t *);\n\n'
    'extern kern_return_t mach_memory_entry_get_page_counts('))

# Stable task-identity tokens. Port rights hold a token ref, never a task ref.
# Old IPC has explicit no-senders dispatch instead of IPC_KOBJECT_DEFINE.
license_text = (ref / 'osfmk/kern/task_ident.c').read_text().split('#include <os/refcnt.h>')[0]
token_code = r'''
#include <os/refcnt.h>
#include <kern/task_ident.h>
#include <kern/task.h>
#include <kern/ipc_tt.h>
#include <kern/ipc_kobject.h>
#include <kern/kalloc.h>
#include <ipc/ipc_port.h>
#include <ipc/ipc_space.h>
#include <mach/notify.h>
#include <mach/task.h>

/* Keep the exact BSD proc_ident layout without importing BSD internals into
 * osfmk. proc_find_ident validates PID, uniqueid and exec identity version. */
struct proc_ident { uint64_t p_uniqueid; int p_pid; int p_idversion; };
struct proc;
struct ucred;
extern struct proc *proc_find(int);
extern struct proc *proc_find_ident(const struct proc_ident *);
extern struct proc_ident proc_ident(struct proc *);
extern int proc_rele(struct proc *);
extern task_t proc_task(struct proc *);
extern kern_return_t task_conversion_eval(task_t, task_t);
#if CONFIG_MACF
extern struct ucred *kauth_cred_get(void);
extern int mac_proc_check_get_task_v80(struct ucred *, struct proc *, unsigned int);
#endif

struct task_id_token {
    struct proc_ident ident;
    ipc_port_t port;
    os_refcnt_t refs;
};

void
task_id_token_release(task_id_token_t token)
{
    if (!token || os_ref_release(&token->refs) != 0) return;
    ipc_port_t port = token->port;
    if (IP_VALID(port)) {
        /* Serialize the last release with converter try-retains. A converter
         * must neither resurrect the object nor dereference a freed token. */
        ip_lock(port);
        assert(ip_get_kobject(port) == (ipc_kobject_t)token);
        ipc_kobject_set(port, IKO_NULL, IKOT_NONE);
        ip_unlock(port);
        ipc_port_dealloc_kernel(port);
    }
    bzero(token, sizeof(*token));
    kfree(token, sizeof(*token));
}

task_id_token_t
convert_port_to_task_id_token(ipc_port_t port)
{
    task_id_token_t token = TASK_ID_TOKEN_NULL;
    if (!IP_VALID(port)) return token;
    ip_lock(port);
    if (ip_active(port) && ip_kotype(port) == IKOT_TASK_ID_TOKEN) {
        task_id_token_t candidate = (task_id_token_t)ip_get_kobject(port);
        if (candidate && os_ref_retain_try(&candidate->refs)) token = candidate;
    }
    ip_unlock(port);
    return token;
}

ipc_port_t
convert_task_id_token_to_port(task_id_token_t token)
{
    if (!token) return IP_NULL;
    boolean_t donated = ipc_kobject_make_send_lazy_alloc_port(&token->port,
        (ipc_kobject_t)token, IKOT_TASK_ID_TOKEN);
    ipc_port_t port = token->port;
    if (!donated) task_id_token_release(token);
    return port;
}

void
task_id_token_notify(mach_msg_header_t *message)
{
    /* Called only after ipc_kobject_notify verifies the kernel audit/security
     * trailer. A stale no-senders notification still owns its donated ref. */
    ipc_port_t port = message->msgh_remote_port;
    ip_lock(port);
    task_id_token_t token = (task_id_token_t)ip_get_kobject(port);
    assert(ip_active(port) && ip_kotype(port) == IKOT_TASK_ID_TOKEN && token);
    ip_unlock(port);
    task_id_token_release(token);
}

kern_return_t
task_create_identity_token(task_t task, task_id_token_t *out)
{
    if (!out) return KERN_INVALID_ARGUMENT;
    *out = TASK_ID_TOKEN_NULL;
    if (task == TASK_NULL || task == kernel_task) return KERN_INVALID_ARGUMENT;
    /* Darwin 19 has no lookup-by-corpse-uniqueid lifetime protocol. */
    if (is_corpsetask(task)) return KERN_NOT_SUPPORTED;
    if (!task->active) return KERN_INVALID_ARGUMENT;
    struct proc *p = proc_find(task_pid(task));
    if (!p) return KERN_NOT_FOUND;
    struct proc_ident identity = proc_ident(p);
    if (proc_task(p) != task) {
        proc_rele(p);
        return KERN_NOT_FOUND;
    }
    proc_rele(p);
    task_id_token_t token = kalloc(sizeof(*token));
    if (!token) return KERN_RESOURCE_SHORTAGE;
    bzero(token, sizeof(*token));
    token->ident = identity;
    os_ref_init_count(&token->refs, NULL, 1);
    *out = token;
    return KERN_SUCCESS;
}

static kern_return_t
task_identity_token_resolve(task_id_token_t token, task_t *out)
{
    *out = TASK_NULL;
    if (!token) return KERN_INVALID_ARGUMENT;
    struct proc *p = proc_find_ident(&token->ident);
    if (!p) return KERN_NOT_FOUND;
    task_t task = proc_task(p);
    if (task == TASK_NULL || task == kernel_task || !task->active) {
        proc_rele(p);
        return KERN_NOT_FOUND;
    }
    task_reference(task);
    proc_rele(p);
    *out = task;
    return KERN_SUCCESS;
}

kern_return_t
task_id_token_port_name_to_task(mach_port_name_t name, task_t *out)
{
    if (!out) return KERN_INVALID_ARGUMENT;
    *out = TASK_NULL;
    if (!MACH_PORT_VALID(name)) return KERN_INVALID_ARGUMENT;
    ipc_port_t port;
    kern_return_t kr = ipc_port_translate_send(current_space(), name, &port);
    if (kr != KERN_SUCCESS) return KERN_INVALID_ARGUMENT;
    task_id_token_t token = TASK_ID_TOKEN_NULL;
    if (ip_kotype(port) == IKOT_TASK_ID_TOKEN) {
        task_id_token_t candidate = (task_id_token_t)ip_get_kobject(port);
        if (candidate && os_ref_retain_try(&candidate->refs)) token = candidate;
    }
    ip_unlock(port);
    kr = task_identity_token_resolve(token, out);
    task_id_token_release(token);
    return kr;
}

kern_return_t
task_identity_token_get_task_port(task_id_token_t token, task_flavor_t flavor,
    mach_port_t *out)
{
    if (!out) return KERN_INVALID_ARGUMENT;
    *out = IP_NULL;
    if (flavor > TASK_FLAVOR_NAME) return KERN_INVALID_ARGUMENT;
    /* Do not substitute a control port for an unsupported inspect flavor. */
    if (flavor == TASK_FLAVOR_INSPECT) return KERN_NOT_SUPPORTED;
    task_t task;
    kern_return_t kr = task_identity_token_resolve(token, &task);
    if (kr != KERN_SUCCESS) return kr;
    if (flavor != TASK_FLAVOR_NAME && task_conversion_eval(current_task(), task)) {
        task_deallocate(task);
        return KERN_INVALID_ARGUMENT;
    }
#if CONFIG_MACF
    if (task != current_task()) {
        struct proc *p = proc_find_ident(&token->ident);
        if (!p || proc_task(p) != task) {
            if (p) proc_rele(p);
            task_deallocate(task);
            return KERN_NOT_FOUND;
        }
        int denied = mac_proc_check_get_task_v80(kauth_cred_get(), p, flavor);
        proc_rele(p);
        if (denied) {
            task_deallocate(task);
            return KERN_DENIED;
        }
    }
#endif
    /* Each real converter consumes the referenced task. */
    switch (flavor) {
    case TASK_FLAVOR_CONTROL: *out = convert_task_to_port(task); break;
    case TASK_FLAVOR_READ: *out = convert_task_read_to_port(task); break;
    case TASK_FLAVOR_NAME: *out = convert_task_name_to_port(task); break;
    default: task_deallocate(task); return KERN_INVALID_ARGUMENT;
    }
    return IP_VALID(*out) ? KERN_SUCCESS : KERN_FAILURE;
}
'''
edit('osfmk/kern/task_ident.c', lambda old: license_text + token_code)
edit('osfmk/kern/task_ident.h', lambda old: license_text + r'''
#ifndef _KERN_TASK_IDENT_H
#define _KERN_TASK_IDENT_H
#include <kern/kern_types.h>
#include <mach/mach_types.h>
#include <mach/task_info.h>
__BEGIN_DECLS
typedef struct task_id_token *task_id_token_t;
#define TASK_ID_TOKEN_NULL ((task_id_token_t)0)
kern_return_t task_id_token_port_name_to_task(mach_port_name_t, task_t *);
void task_id_token_release(task_id_token_t);
ipc_port_t convert_task_id_token_to_port(task_id_token_t);
task_id_token_t convert_port_to_task_id_token(ipc_port_t);
void task_id_token_notify(mach_msg_header_t *);
kern_return_t task_create_identity_token(task_t, task_id_token_t *);
kern_return_t task_identity_token_get_task_port(task_id_token_t, task_flavor_t, mach_port_t *);
__END_DECLS
#endif
''')
edit('osfmk/mach/mach_types.h', lambda s: replace(s,
    'typedef struct suid_cred               *suid_cred_t;',
    'typedef struct suid_cred               *suid_cred_t;\n'
    'typedef struct task_id_token           *task_id_token_t;'))
edit('osfmk/mach/mach_types.h', lambda s: replace(s,
    'typedef mach_port_t             suid_cred_t;',
    'typedef mach_port_t             suid_cred_t;\ntypedef mach_port_t             task_id_token_t;'))
edit('osfmk/mach/mach_types.defs', lambda s: replace(s,
    'type suid_cred_path_t =',
    'type task_id_token_t = mach_port_t\n#if KERNEL_SERVER\n'
    '        intran: task_id_token_t convert_port_to_task_id_token(mach_port_t)\n'
    '        outtran: mach_port_t convert_task_id_token_to_port(task_id_token_t)\n'
    '        destructor: task_id_token_release(task_id_token_t)\n#endif\n        ;\n\n'
    'type suid_cred_path_t ='))
edit('osfmk/mach/task.defs', lambda s: replace(s,
    '/* vim: set ft=c : */',
    '/* Wire slots 3455 (mach_task_is_self), 3456 (dyld notify register). */\n'
    'skip;\nskip;\n'
    'routine task_create_identity_token(task: task_t; out token: task_id_token_t);\n'
    'routine task_identity_token_get_task_port(token: task_id_token_t;\n'
    '    flavor: task_flavor_t; out task_port: mach_port_t);\n\n'
    '/* vim: set ft=c : */'))
edit('osfmk/conf/files', lambda s: replace(s,
    'osfmk/kern/suid_cred.c\t\tstandard',
    'osfmk/kern/suid_cred.c\t\tstandard\nosfmk/kern/task_ident.c\t\tstandard'))
edit('osfmk/kern/Makefile', lambda s: replace(s,
    '\ttask.h \\\n', '\ttask.h \\\n\ttask_ident.h \\\n'))
edit('osfmk/kern/ipc_tt.h', lambda s: s + '\n#include <kern/task_ident.h>\n')
edit('osfmk/kern/ipc_kobject.h', lambda s: replace(s,
    '#define IKOT_UNKNOWN                    49',
    '/* 49 reserved for modern TASK_INSPECT; do not reuse it for tokens. */\n'
    '#define IKOT_TASK_ID_TOKEN              50\n'
    '#define IKOT_UNKNOWN                    51'))
edit('osfmk/kern/ipc_kobject.c', lambda s: replace(s,
    '#include <kern/suid_cred.h>', '#include <kern/suid_cred.h>\n#include <kern/task_ident.h>'))
edit('osfmk/kern/ipc_kobject.c', lambda s: replace(s,
    '\t\tcase IKOT_SUID_CRED:\n\t\t\tsuid_cred_notify(request_header);',
    '\t\tcase IKOT_TASK_ID_TOKEN:\n\t\t\ttask_id_token_notify(request_header);\n\t\t\treturn TRUE;\n\n'
    '\t\tcase IKOT_SUID_CRED:\n\t\t\tsuid_cred_notify(request_header);'))

# Export only the APIs that are really implemented, under their owning KPIs.
exports = {
    'IOKit': ['_IOMallocZeroData', '__ZN18IOMemoryDescriptor15getDMAMapLengthEPy',
        '__ZN18IOMemoryDescriptor15getDescriptorIDEv', '__ZN18IOMemoryDescriptor26ktraceEmitPhysicalSegmentsEv',
        '__ZNK15IORegistryEntry14propertyExistsEPKcPK15IORegistryPlanej'],
    'Libkern': ['__ZN11OSMetaClassC2EPKcPKS_jPP4zoneS1_19zone_create_flags_t',
        '__ZN5OSSet9setObjectERK11OSSharedPtrIK15OSMetaClassBaseE'],
    'Private': ['__ZN12IOUserClient27copyObjectForPortNameInTaskEP4taskjR11OSSharedPtrI8OSObjectE',
        '_kern_os_zfree', '_task_id_token_port_name_to_task', '_zalloc_flags'],
}
for family, names in exports.items():
    append('config/' + family + '.exports', '\n'.join(names))

report = {'reference': str(ref), 'snapshot': str(snapshot), 'changes': changes,
          'runtime': 'UNTESTED', 'limitations': ['corpse tokens and INSPECT port redemption unsupported']}
for path, new in pending.items():
    p = src / path
    if original[path] is not None:
        backup = snapshot / path
        backup.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, backup)
    else:
        snapshot.mkdir(parents=True, exist_ok=True)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(new)
(root / 'logs/iosurface302-kernel-backport-20261023.json').write_text(json.dumps(report, indent=2) + '\n')
print(json.dumps({'files_modified': len(changes), 'snapshot': str(snapshot)}, indent=2))
