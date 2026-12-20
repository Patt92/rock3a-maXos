"""Prepare reviewed Intel AMFI interfaces without changing Apple executables."""
from pathlib import Path
import difflib
import hashlib
import json
import re

r = Path('/mnt/build/ravynOS')
x = r / 'src/ravynos/Kernel/xnu'
ref = r / 'src/apple-xnu-8020.140.41-reference'
backup = r / 'build/monterey-amfi-before-20261025'
assert not backup.exists()
changes = {}
before = {}

def read(name):
    if name not in changes:
        before[name] = (x/name).read_text() if (x/name).exists() else None
        changes[name] = before[name] or ''
    return changes[name]

def edit(name, old, new):
    text = read(name)
    assert text.count(old) == 1, (name, old[:100], text.count(old))
    changes[name] = text.replace(old, new)

def new(name, text):
    assert not (x/name).exists()
    read(name)
    changes[name] = text

license = (ref/'libkern/ptrauth_utils.c').read_text().split('#include')[0]
new('libkern/libkern/ravyn_amfi.h', license + r'''
#ifndef _LIBKERN_RAVYN_AMFI_H_
#define _LIBKERN_RAVYN_AMFI_H_
#include <sys/types.h>
#include <stdbool.h>
#include <kern/cs_blobs.h>
struct _amfi;
struct _coretrust;
struct cs_blob;
/* Opaque full interfaces; only the pinned AMFI v5 prefix is consumed here. */
void amfi_interface_register(const struct _amfi *);
void coretrust_interface_register(const struct _coretrust *);
bool ravyn_amfi_registered(void);
void ravyn_amfi_entitlements_invalidate(void *);
void *ravyn_amfi_entitlements_dictionary(void *);
bool ravyn_amfi_entitlements_xml(void *, CS_GenericBlob **);
bool ravyn_amfi_entitlements_der(void *, const CS_GenericBlob **);
void csblob_os_entitlements_set(struct cs_blob *, void *);
void *csblob_os_entitlements_copy(struct cs_blob *);
void *csblob_get_storage_addr(struct cs_blob *);
int csblob_register_profile(struct cs_blob *, void *, vm_size_t);
void csvnode_invalidate_flags(struct vnode *);
bool pmap_cs_enabled(void);
void pmap_set_compilation_service_cdhash(const uint8_t [CS_CDHASH_LEN]);
bool pmap_match_compilation_service_cdhash(const uint8_t [CS_CDHASH_LEN]);
void pmap_set_local_signing_public_key(const uint8_t [97]);
uint8_t *pmap_get_local_signing_public_key(void);
void pmap_unrestrict_local_signing(const uint8_t [CS_CDHASH_LEN]);
uint64_t ptrauth_utils_sign_blob_generic(const void *, size_t, uint64_t, int);
void ptrauth_utils_auth_blob_generic(const void *, size_t, uint64_t, int, uint64_t);
#endif
''')
new('libkern/amfi_compat.c', license + r'''
#include <libkern/libkern.h>
#include <libkern/section_keywords.h>
#include <libkern/ravyn_amfi.h>
#include <libkern/OSAtomic.h>
#include <kern/lock.h>
#include <kern/assert.h>
#include <sys/codesign.h>
#include <sys/ubc_internal.h>
#include <sys/vnode_internal.h>

/* Exact first five pointer-sized fields of xnu-8020.140.41 amfi_t.  The
 * CoreEntitlements implementation and its private types remain in Apple AMFI.
 * The query slot is never invoked or reinterpreted by this bridge. */
struct ravyn_amfi_prefix {
    void (*invalidate)(void *);
    void *(*as_dictionary)(void *);
    void (*private_query)(void);
    bool (*transmuted)(void *, const CS_GenericBlob **);
    bool (*xml)(void *, CS_GenericBlob **);
};
static SECURITY_READ_ONLY_LATE(const struct _amfi *) amfi_interface = NULL;
static SECURITY_READ_ONLY_LATE(const struct _coretrust *) coretrust_interface = NULL;

static const struct ravyn_amfi_prefix *
amfi_prefix(void)
{
    return (const struct ravyn_amfi_prefix *)(const void *)amfi_interface;
}

void
amfi_interface_register(const struct _amfi *interface)
{
    if (amfi_interface || interface == NULL)
        panic("AppleMobileFileIntegrity interface already set or null");
    amfi_interface = interface;
}

void
coretrust_interface_register(const struct _coretrust *interface)
{
    if (coretrust_interface || interface == NULL)
        panic("CoreTrust interface already set or null");
    coretrust_interface = interface;
}

bool ravyn_amfi_registered(void) { return amfi_interface != NULL; }
void
ravyn_amfi_entitlements_invalidate(void *entitlements)
{
    if (amfi_interface && entitlements) amfi_prefix()->invalidate(entitlements);
}
void *
ravyn_amfi_entitlements_dictionary(void *entitlements)
{
    assert(amfi_interface != NULL);
    return amfi_prefix()->as_dictionary(entitlements);
}
bool
ravyn_amfi_entitlements_xml(void *entitlements, CS_GenericBlob **blob)
{
    *blob = NULL;
    return amfi_interface && entitlements && amfi_prefix()->xml(entitlements, blob);
}
bool
ravyn_amfi_entitlements_der(void *entitlements, const CS_GenericBlob **blob)
{
    *blob = NULL;
    return amfi_interface && entitlements && amfi_prefix()->transmuted(entitlements, blob);
}

void
csblob_os_entitlements_set(struct cs_blob *blob, void *entitlements)
{
    assert(blob->csb_entitlements == NULL);
    if (entitlements) osobject_retain(entitlements);
    blob->csb_entitlements = entitlements;
}
void *
csblob_os_entitlements_copy(struct cs_blob *blob)
{
    if (blob->csb_entitlements) osobject_retain(blob->csb_entitlements);
    return blob->csb_entitlements;
}
void *
csblob_get_storage_addr(struct cs_blob *blob)
{
    /* Darwin19 has no RO-zone alias.  Its allocated cs_blob itself is the
     * stable storage object, also used by subsequent getter callbacks. */
    return blob;
}
int
csblob_register_profile(struct cs_blob *__unused blob,
    void *__unused profile, vm_size_t __unused size)
{
    /* Exact Intel xnu-8020 behavior: AMFI validates provisioning profiles;
     * this architecture has no PMAP/PPL profile registration backend. */
    return 0;
}
void
csvnode_invalidate_flags(struct vnode *vp)
{
    struct cs_blob *blob = ubc_get_cs_blobs(vp);
    if (blob == NULL) return;
    vnode_lock(vp);
    if (vp->v_ubcinfo) vp->v_ubcinfo->ui_flags |= UI_CSBLOBINVALID;
    vnode_unlock(vp);
    /* Vnode iocount protects the list, which is reclaimed only at inactive. */
    for (; blob != NULL; blob = blob->csb_next) {
        OSBitAndAtomic(~CS_VALID, &blob->csb_flags);
        ravyn_amfi_entitlements_invalidate(blob->csb_entitlements);
    }
}

#if defined(__x86_64__)
/* Intel behavior from xnu-8020 x86_64/pmap.c and ptrauth_utils.c.  This does
 * not advertise ARM PPL, pointer authentication, or PMAP code-signing support. */
SIMPLE_LOCK_DECLARE(amfi_signing_lock, 0);
static uint8_t compilation_cdhash[CS_CDHASH_LEN];
static uint8_t local_signing_public_key[97];
static bool local_signing_public_key_set;
bool pmap_cs_enabled(void) { return false; }
void
pmap_set_compilation_service_cdhash(const uint8_t hash[CS_CDHASH_LEN])
{
    simple_lock(&amfi_signing_lock, LCK_GRP_NULL);
    memcpy(compilation_cdhash, hash, sizeof(compilation_cdhash));
    simple_unlock(&amfi_signing_lock);
}
bool
pmap_match_compilation_service_cdhash(const uint8_t hash[CS_CDHASH_LEN])
{
    bool match;
    simple_lock(&amfi_signing_lock, LCK_GRP_NULL);
    match = memcmp(compilation_cdhash, hash, sizeof(compilation_cdhash)) == 0;
    simple_unlock(&amfi_signing_lock);
    return match;
}
void
pmap_set_local_signing_public_key(const uint8_t key[97])
{
    simple_lock(&amfi_signing_lock, LCK_GRP_NULL);
    if (local_signing_public_key_set)
        panic("attempted to set the local signing public key multiple times");
    memcpy(local_signing_public_key, key, sizeof(local_signing_public_key));
    /* Publish only after the complete key has been copied. */
    local_signing_public_key_set = true;
    simple_unlock(&amfi_signing_lock);
}
uint8_t *
pmap_get_local_signing_public_key(void)
{
    uint8_t *key;
    simple_lock(&amfi_signing_lock, LCK_GRP_NULL);
    key = local_signing_public_key_set ? local_signing_public_key : NULL;
    simple_unlock(&amfi_signing_lock);
    return key;
}
void pmap_unrestrict_local_signing(const uint8_t __unused hash[CS_CDHASH_LEN]) { }
uint64_t
ptrauth_utils_sign_blob_generic(const void *__unused p, size_t __unused size,
    uint64_t __unused data, int __unused flags)
{
    return 0;
}
void
ptrauth_utils_auth_blob_generic(const void *__unused p, size_t __unused size,
    uint64_t __unused data, int __unused flags, uint64_t __unused signature) { }
#endif
''')
edit('libkern/conf/files', '# libkern\n', '# libkern\n\nlibkern/amfi_compat.c\t\t\tstandard\n')

# Opaque entitlement object lifetime and legacy dictionary compatibility.
edit('bsd/kern/kern_cs.c', '#include <libkern/section_keywords.h>', '#include <libkern/section_keywords.h>\n#include <libkern/ravyn_amfi.h>')
edit('bsd/kern/kern_cs.c', '\tosobject_retain(csblob->csb_entitlements);\n\treturn csblob->csb_entitlements;', '\tif (ravyn_amfi_registered())\n\t\treturn ravyn_amfi_entitlements_dictionary(csblob->csb_entitlements);\n\tosobject_retain(csblob->csb_entitlements);\n\treturn csblob->csb_entitlements;')
edit('bsd/kern/kern_cs.c', '\tassert(csblob->csb_entitlements == NULL);', '\tif (ravyn_amfi_registered())\n\t\tpanic("CoreEntitlements: legacy dictionary setter is unsupported");\n\tassert(csblob->csb_entitlements == NULL);')
edit('bsd/kern/ubc_subr.c', '#include <sys/codesign.h>', '#include <sys/codesign.h>\n#include <libkern/ravyn_amfi.h>')
edit('bsd/kern/ubc_subr.c', '\t\t\tosobject_release(blob->csb_entitlements);', '\t\t\travyn_amfi_entitlements_invalidate(blob->csb_entitlements);\n\t\t\tosobject_release(blob->csb_entitlements);')

# Preserve the old public ABI, append private parsed Mach-O platform state.
edit('bsd/sys/ubc_internal.h', '\tunsigned int    csb_platform_path:1;\n', '\tunsigned int    csb_platform_path:1;\n\tuint32_t        csb_macho_platform; /* parsed LC_BUILD_VERSION; zero if unspecified */\n')
edit('bsd/sys/ubc_internal.h', '#define UI_MAPPEDWRITE  0x00000080      /* it\'s mapped with PROT_WRITE */', '#define UI_MAPPEDWRITE  0x00000080      /* it\'s mapped with PROT_WRITE */\n#define UI_CSBLOBINVALID 0x00000100     /* signatures invalidated by a writable open */')
anchor = 'int     ubc_cs_blob_add(vnode_t, cpu_type_t, off_t, vm_address_t *, vm_size_t, struct image_params *, int, struct cs_blob **);'
edit('bsd/sys/ubc_internal.h', anchor, anchor + '\nint ubc_cs_blob_add_platform(vnode_t, cpu_type_t, off_t, vm_address_t *, vm_size_t, struct image_params *, int, struct cs_blob **, uint32_t);\nvoid ubc_cs_free_and_vnode_unlock(vnode_t);')
edit('bsd/kern/ubc_subr.c', '\tblob->csb_reconstituted = false;', '\tblob->csb_reconstituted = false;\n\tblob->csb_macho_platform = 0;')
signature = 'int\nubc_cs_blob_add(\n\tstruct vnode    *vp,\n\tcpu_type_t      cputype,\n\toff_t           base_offset,\n\tvm_address_t    *addr,\n\tvm_size_t       size,\n\tstruct image_params *imgp,\n\t__unused int    flags,\n\tstruct cs_blob  **ret_blob)\n{'
wrapper = '''int
ubc_cs_blob_add(struct vnode *vp, cpu_type_t cputype, off_t base_offset,
    vm_address_t *addr, vm_size_t size, struct image_params *imgp,
    int flags, struct cs_blob **ret_blob)
{
    return ubc_cs_blob_add_platform(vp, cputype, base_offset, addr, size,
        imgp, flags, ret_blob, 0);
}

int
ubc_cs_blob_add_platform(struct vnode *vp, cpu_type_t cputype, off_t base_offset,
    vm_address_t *addr, vm_size_t size, struct image_params *imgp,
    int flags, struct cs_blob **ret_blob, uint32_t platform)
{'''
edit('bsd/kern/ubc_subr.c', signature, wrapper)
edit('bsd/kern/ubc_subr.c', '\tblob->csb_cpu_type = cputype;', '\tblob->csb_cpu_type = cputype;\n\tblob->csb_macho_platform = platform;')
edit('bsd/kern/mach_loader.c', '\tif (ubc_cs_blob_add(vp,', '\tif (ubc_cs_blob_add_platform(vp,')
edit('bsd/kern/mach_loader.c', '\t    &blob)) {', '\t    &blob, result->ip_platform)) {')

# Reclaim invalid signature lists at the same inactive boundaries as Intel XNU.
freecode = r'''
/* Caller has the vnode lock and the inactive-path exclusive iocount. */
void
ubc_cs_free_and_vnode_unlock(vnode_t vp)
{
    struct ubc_info *uip = vp->v_ubcinfo;
    struct cs_blob *blob, *next;
    if (!(uip->ui_flags & UI_CSBLOBINVALID)) {
        vnode_unlock(vp);
        return;
    }
    uip->ui_flags &= ~UI_CSBLOBINVALID;
    blob = uip->cs_blobs;
    uip->cs_blobs = NULL;
    uip->cs_add_gen = 0;
#if CHECK_CS_VALIDATION_BITMAP
    ubc_cs_validation_bitmap_deallocate(vp);
#endif
    vnode_unlock(vp);
    for (; blob != NULL; blob = next) {
        next = blob->csb_next;
        OSAddAtomic(-1, &cs_blob_count);
        OSAddAtomic((SInt32)-blob->csb_mem_size, &cs_blob_size);
        cs_blob_free(blob);
    }
}

'''
edit('bsd/kern/ubc_subr.c', '/* check cs blob generation on vnode', freecode + '/* check cs blob generation on vnode')
for old in ['\tvp->v_lflag &= ~VL_NEEDINACTIVE;\n\tvnode_unlock(vp);\n\n\tVNOP_INACTIVE(vp, vfs_context_current());', '\t\tvp->v_lflag &= ~VL_NEEDINACTIVE;\n\t\tvnode_unlock(vp);\n\n\t\tVNOP_INACTIVE(vp, ctx);']:
    indent = '\t\t' if '\t\tVNOP_INACTIVE' in old else '\t'
    replacement = indent+'if (UBCINFOEXISTS(vp))\n'+indent+'\tubc_cs_free_and_vnode_unlock(vp);\n'+indent+'else\n'+indent+'\tvnode_unlock(vp);'
    edit('bsd/vfs/vfs_subr.c', old, old.replace(indent+'vnode_unlock(vp);', replacement))

# Expose converted entitlements only from the genuine registered AMFI object.
edit('bsd/kern/kern_proc.c', '#include <sys/codesign.h>', '#include <sys/codesign.h>\n#include <libkern/ravyn_amfi.h>')
edit('bsd/kern/kern_proc.c', '\t\terror = cs_entitlements_blob_get(pt, &start, &length);', '''        if (ravyn_amfi_registered()) {
            struct cs_blob *blob = csproc_get_blob(pt);
            CS_GenericBlob *xml = NULL;
            proc_unlock(pt);
            if (blob == NULL) { error = EBADEXEC; break; }
            if (ravyn_amfi_entitlements_xml(blob->csb_entitlements, &xml)) {
                length = ntohl(xml->length);
                error = csops_copy_token(xml, length, usize, uaddr);
                kfree(xml, length);
            }
            break;
        }
\t\terror = cs_entitlements_blob_get(pt, &start, &length);''')
anchor = '\t\terror = csblob_get_der_entitlements(blob, &start, &length);\n\t\tif (error == 0) {'
edit('bsd/kern/kern_proc.c', anchor, '''\t\terror = csblob_get_der_entitlements(blob, &start, &length);
        /* A malformed signed DER slot never falls back to a converted blob. */
        if (error == 0 && start == NULL) {
            const CS_GenericBlob *converted = NULL;
            if (ravyn_amfi_entitlements_der(blob->csb_entitlements, &converted)) {
                start = (void *)converted;
                length = ntohl(converted->length);
            }
        }
\t\tif (error == 0) {''')

# Exact v80 callback prototypes: never reinterpret the legacy signature.
text = (ref/'security/mac_policy.h').read_text()
typedefs = []
for slot, name in [(189, 'proc_check_get_movable_control_port'), (304, 'vnode_check_signature')]:
    typ = 'mpo_'+name+'_t'
    match = re.search(r'typedef\s+[^;{}]*?\b'+typ+r'\s*\([^;{}]*?\)\s*;', text, re.S)
    assert match, typ
    vtyp = 'mpo_'+name+'_v80_t'
    typedefs.append(match[0].replace(typ, vtyp))
    edit('security/mac_policy_v80.h', f'uintptr_t unsupported_slot_{slot};', f'{vtyp} *mpo_{name};')
    edit('security/mac_policy_v80.h', f'__builtin_offsetof(struct mac_policy_ops_v80, unsupported_slot_{slot})', f'__builtin_offsetof(struct mac_policy_ops_v80, mpo_{name})')
    edit('security/mac_policy_v80.h', f'\tif (modern->unsupported_slot_{slot} != 0) return ENOTSUP;\n', '')
edit('security/mac_policy_v80.h', 'struct mac_policy_ops_v80 {', '\n\n'.join(typedefs)+'\n\nstruct mac_policy_ops_v80 {')
edit('security/mac_vfs.c', '\tMAC_CHECK(vnode_check_signature, vp, vp->v_label, cpu_type, cs_blob,\n\t    cs_flags, signer_type, flags, &fatal_failure_desc, &fatal_failure_desc_len);', '\tMAC_CHECK_ABI(vnode_check_signature,\n\t    (vp, vp->v_label, cpu_type, cs_blob, cs_flags, signer_type, flags,\n\t     &fatal_failure_desc, &fatal_failure_desc_len),\n\t    (vp, vp->v_label, cpu_type, cs_blob, cs_flags, signer_type, flags,\n\t     cs_blob->csb_macho_platform, &fatal_failure_desc, &fatal_failure_desc_len), 1, 1);')
gate = '''
int
mac_task_check_get_movable_control_port(void)
{
    int error;
    kauth_cred_t cred = kauth_cred_proc_ref(current_proc());
    MAC_CHECK_V80(proc_check_get_movable_control_port, (cred));
    kauth_cred_unref(&cred);
    return error;
}

'''
edit('security/mac_mach.c', 'void\nmac_thread_userret(', gate + 'void\nmac_thread_userret(')
edit('security/mac_mach_internal.h', '/* tasks */', '/* tasks */\nint mac_task_check_get_movable_control_port(void);')
edit('osfmk/kern/ipc_tt.c', '\tif (task == TASK_NULL) {\n\t\treturn KERN_INVALID_ARGUMENT;\n\t}\n\n\titk_lock(task);\n\tif (task->itk_self == IP_NULL) {', '\tif (task == TASK_NULL) {\n\t\treturn KERN_INVALID_ARGUMENT;\n\t}\n#if CONFIG_MACF\n\tif (task == current_task() && which == TASK_KERNEL_PORT &&\n\t    mac_task_check_get_movable_control_port()) return KERN_DENIED;\n#endif\n\n\titk_lock(task);\n\tif (task->itk_self == IP_NULL) {')
ipc_name = 'osfmk/kern/ipc_tt.c'
ipc = read(ipc_name)
a = ipc.index('kern_return_t\nthread_get_special_port(')
b = ipc.index('kern_return_t\nthread_set_special_port(', a)
fragment = ipc[a:b]
anchor = '\tswitch (which) {\n\tcase THREAD_KERNEL_PORT:\n\t\twhichp = &thread->ith_sself;'
assert fragment.count(anchor) == 1
replacement = '#if CONFIG_MACF\n\tif (thread->task == current_task() && which == THREAD_KERNEL_PORT &&\n\t    mac_task_check_get_movable_control_port()) return KERN_DENIED;\n#endif\n' + anchor
changes[ipc_name] = ipc[:a] + fragment.replace(anchor, replacement) + ipc[b:]

for klass, declaration in [
    ('OSArray', 'bool setObject(const OSSharedPtr<const OSMetaClassBase>& object);'),
    ('OSDictionary', 'bool setObject(const OSSharedPtr<const OSSymbol>& key, const OSSharedPtr<const OSMetaClassBase>& object);'),
]:
    header = f'libkern/libkern/c++/{klass}.h'
    # Add a nonvirtual overload next to the original overload; vtable is intact.
    anchor = '\tvirtual bool setObject(const OSMetaClassBase * anObject);' if klass == 'OSArray' else '\tvirtual bool setObject(\n\t\tconst OSSymbol        * aKey,\n\t\tconst OSMetaClassBase * anObject);'
    edit(header, anchor, anchor+'\n\t'+declaration)
    cpp = f'libkern/c++/{klass}.cpp'
    body = '\n#include <libkern/c++/OSSharedPtr.h>\n\nbool\n'+klass+'::'+declaration[:-1]+'\n{\n    return setObject('+('object.get()' if klass == 'OSArray' else 'key.get(), object.get()')+');\n}\n'
    body = body.replace('::bool setObject', '::setObject')
    changes[cpp] = read(cpp)+body

exports = ['_amfi_interface_register', '_coretrust_interface_register', '_csblob_get_storage_addr', '_csblob_os_entitlements_copy', '_csblob_os_entitlements_set', '_csblob_register_profile', '_csvnode_invalidate_flags', '_pmap_cs_enabled', '_pmap_get_local_signing_public_key', '_pmap_match_compilation_service_cdhash', '_pmap_set_compilation_service_cdhash', '_pmap_set_local_signing_public_key', '_pmap_unrestrict_local_signing', '_ptrauth_utils_auth_blob_generic', '_ptrauth_utils_sign_blob_generic', '__ZN12OSDictionary9setObjectERK11OSSharedPtrIK8OSSymbolERKS0_IK15OSMetaClassBaseE', '__ZN7OSArray9setObjectERK11OSSharedPtrIK15OSMetaClassBaseE']
old = read('config/Private.exports')
assert not set(exports) & set(old.splitlines())
changes['config/Private.exports'] = old + '\n/* Monterey Intel AMFI compatibility */\n' + '\n'.join(exports) + '\n'

# Validate all edits before touching any source, then preserve an exact delta.
backup.mkdir()
patch = ''
hashes = {}
for name, after in changes.items():
    prior = before[name]
    if prior is not None:
        dest = backup/name
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(prior)
    dest = x/name
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(after)
    patch += ''.join(difflib.unified_diff((prior or '').splitlines(True), after.splitlines(True), fromfile='a/'+name if prior is not None else '/dev/null', tofile='b/'+name))
    hashes[name] = {'before': hashlib.sha256(prior.encode()).hexdigest() if prior is not None else None, 'after': hashlib.sha256(after.encode()).hexdigest()}
(r/'patches/monterey-amfi-interfaces-20261025.patch').write_text(patch)
report = {'source_reference': 'xnu-8020.140.41 and pinned xnu-8792.41.9 inactive vnode signature reclamation', 'files': hashes, 'exports': exports, 'status': 'SOURCE PREPARED; build and native runtime untested', 'apple_executable_changes': False, 'avx_masking': False}
for base in [r, Path('/mnt/c/Users/Whoever/Documents/ravynOS')]:
    (base/'logs/monterey-amfi-interfaces-source-20261025.json').write_text(json.dumps(report, indent=2)+'\n')
print('Prepared', len(changes), 'files and', len(exports), 'Intel kernel entry points; build/runtime pending.')
