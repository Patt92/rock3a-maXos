from pathlib import Path
import difflib
import json
import hashlib

r = Path('/mnt/build/ravynOS')
x = r/'src/ravynos/Kernel/xnu'
backup = r/'build/secure-dt-before-20261026'
assert not backup.exists()
names = ['pexpert/gen/device_tree.c', 'pexpert/pexpert/device_tree.h', 'pexpert/i386/pe_init.c', 'config/Private.exports']
before = {n:(x/n).read_text() for n in names}
after = before.copy()
code = r'''
/* Bounded read-only Intel DT APIs required by Monterey AppleImage4.
 * The region size comes from the actual EFI boot_args, not a guessed tree walk.
 * Legacy DT entry points retain their existing ABI and behavior. */
static uintptr_t secure_dt_start, secure_dt_end;

void
DTSecureInit(void *base, unsigned int size)
{
    uintptr_t start = (uintptr_t)base;
    if (!base || size < sizeof(DeviceTreeNode) || start > UINTPTR_MAX - size)
        panic("invalid bounded EFI device tree region");
    DTInit(base);
    secure_dt_start = start;
    secure_dt_end = start + size;
}

static int
secure_dt_range(const void *pointer, size_t size)
{
    uintptr_t address = (uintptr_t)pointer;
    return secure_dt_start && address >= secure_dt_start &&
        address <= secure_dt_end && size <= secure_dt_end - address &&
        (address & 3) == 0;
}

static const DeviceTreeNodeProperty *
secure_dt_next_property(const DeviceTreeNodeProperty *property)
{
    if (!secure_dt_range(property, sizeof(*property))) return NULL;
    size_t length = ((size_t)property->length + 3) & ~(size_t)3;
    if (length > SIZE_MAX - sizeof(*property) ||
        !secure_dt_range(property, sizeof(*property) + length)) return NULL;
    if (!memchr(property->name, 0, sizeof(property->name))) return NULL;
    return (const DeviceTreeNodeProperty *)((uintptr_t)property + sizeof(*property) + length);
}

static const DeviceTreeNode *
secure_dt_children(const DeviceTreeNode *node)
{
    if (!secure_dt_range(node, sizeof(*node))) return NULL;
    const DeviceTreeNodeProperty *property = (const DeviceTreeNodeProperty *)(node + 1);
    for (unsigned int i = 0; i < node->nProperties; i++) {
        property = secure_dt_next_property(property);
        if (!property) return NULL;
    }
    return (const DeviceTreeNode *)property;
}

static const DeviceTreeNode *
secure_dt_skip(const DeviceTreeNode *node, unsigned int depth)
{
    if (depth >= 128) return NULL;
    const DeviceTreeNode *cursor = secure_dt_children(node);
    if (!cursor) return NULL;
    for (unsigned int i = 0; i < node->nChildren; i++) {
        cursor = secure_dt_skip(cursor, depth + 1);
        if (!cursor) return NULL;
    }
    return cursor;
}

int
SecureDTGetProperty(const DTEntry entry, const char *name,
    const void **value, unsigned int *size)
{
    const DeviceTreeNode *node = (const DeviceTreeNode *)entry;
    if (!name || !value || !size || !secure_dt_range(node, sizeof(*node))) return kError;
    const DeviceTreeNodeProperty *property = (const DeviceTreeNodeProperty *)(node + 1);
    for (unsigned int i = 0; i < node->nProperties; i++) {
        const DeviceTreeNodeProperty *next = secure_dt_next_property(property);
        if (!next) return kError;
        if (strcmp(property->name, name) == 0) {
            *value = property + 1;
            *size = property->length;
            return kSuccess;
        }
        property = next;
    }
    return kError;
}

int
SecureDTLookupEntry(const DTEntry start, const char *path, DTEntry *found)
{
    const DeviceTreeNode *node = start ? (const DeviceTreeNode *)start :
        (const DeviceTreeNode *)secure_dt_start;
    if (!path || !found || !secure_dt_range(node, sizeof(*node))) return kError;
    if (*path == '/') path++;
    while (*path) {
        const char *end = strchr(path, '/');
        size_t length = end ? (size_t)(end - path) : strlen(path);
        if (!length || length > kDTMaxEntryNameLength) return kError;
        const DeviceTreeNode *child = secure_dt_children(node);
        if (!child) return kError;
        const DeviceTreeNode *match = NULL;
        for (unsigned int i = 0; i < node->nChildren; i++) {
            const void *name = NULL;
            unsigned int size = 0;
            if (SecureDTGetProperty((DTEntry)child, "name", &name, &size) != kSuccess)
                return kError;
            const char *zero = memchr(name, 0, size);
            if (zero && (size_t)(zero - (const char *)name) == length &&
                memcmp(name, path, length) == 0) {
                match = child;
                break;
            }
            child = secure_dt_skip(child, 0);
            if (!child) return kError;
        }
        if (!match) return kError;
        node = match;
        path = end ? end + 1 : path + length;
    }
    *found = (DTEntry)node;
    return kSuccess;
}
'''
after[names[0]] += '\n'+code
anchor = 'extern int DTLookupEntry(const DTEntry searchPoint, const char *pathName, DTEntry *foundEntry);'
assert after[names[1]].count(anchor) == 1
after[names[1]] = after[names[1]].replace(anchor, anchor+'\nvoid DTSecureInit(void *, unsigned int);\nint SecureDTLookupEntry(const DTEntry, const char *, DTEntry *);\nint SecureDTGetProperty(const DTEntry, const char *, const void **, unsigned int *);')
anchor = 'DTInit(PE_state.deviceTreeHead);'
assert after[names[2]].count(anchor) == 1
after[names[2]] = after[names[2]].replace(anchor, 'DTSecureInit(PE_state.deviceTreeHead, args->deviceTreeLength);')
assert '_SecureDTGetProperty' not in after[names[3]]
after[names[3]] += '\n_SecureDTGetProperty\n_SecureDTLookupEntry\n'
backup.mkdir()
patch = ''
for n in names:
    p = backup/n
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(before[n])
    (x/n).write_text(after[n])
    patch += ''.join(difflib.unified_diff(before[n].splitlines(True), after[n].splitlines(True), fromfile='a/'+n, tofile='b/'+n))
(r/'patches/secure-dt-20261026.patch').write_text(patch)
(r/'logs/secure-dt-source-20261026.json').write_text(json.dumps({'status':'SOURCE PREPARED; build/native untested', 'reference':'xnu-8020.140.41 SecureDT bounded reads; separate legacy ABI retained', 'region':'Real x86 EFI boot_args.deviceTreeLength', 'limits':'Bounded sibling subtree traversal depth128; no ARM/PPL or cryptographic DT-authentication claim', 'files':{n:hashlib.sha256(after[n].encode()).hexdigest() for n in names}}, indent=2)+'\n')
print('Prepared bounded SecureDT reads using actual boot memory extent; legacy API retained.')
