from pathlib import Path
import difflib,shutil,hashlib
r=Path('/mnt/build/ravynOS');w=Path('/mnt/c/Users/Whoever/Documents/ravynOS');root=r/'src/ravynos/Kernel/xnu'
names=['libkern/c++/OSString.cpp','libkern/libkern/c++/OSString.h','iokit/Kernel/IOService.cpp','iokit/IOKit/IOService.h']
before=r/'build/monterey-bluetooth-kpis-before-20261024';assert not before.exists()
for name in names:
 p=before/name;p.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(root/name,p)
pending={n:(root/n).read_text() for n in names}
def edit(name,old,new):
 s=pending[name];assert s.count(old)==1,(name,s.count(old),old[:70]);pending[name]=s.replace(old,new)
edit(names[1],'\tstatic OSStringPtr withCString(const char * cString);','\tstatic OSStringPtr withCString(const char * cString);\n\tstatic OSSharedPtr<OSString> withCString(const char *cString, size_t maxLength);')
edit(names[1],'#include <libkern/c++/OSObject.h>','#include <libkern/c++/OSObject.h>\n#include <libkern/c++/OSSharedPtr.h>')
edit(names[0],'#include <libkern/c++/OSString.h>','#include <libkern/c++/OSString.h>\n#include <libkern/c++/OSSharedPtr.h>')
edit(names[0],'OSString *\nOSString::withCStringNoCopy(','''/* Monterey's bounded factory clamps at an earlier NUL. The legacy explicit-
 * length initializer instead rejects early NUL, so bound before calling it.
 * OSSharedPtr is trivial_abi: the owning result remains in RAX on x86_64. */
OSSharedPtr<OSString>
OSString::withCString(const char *cString, size_t maxLength)
{
\tif (cString == NULL || maxLength >= kMaxStringLength) {
\t\treturn nullptr;
\t}
\treturn OSSharedPtr<OSString>(withStringOfLength(cString,
\t           strnlen(cString, maxLength)), OSNoRetain);
}

OSString *
OSString::withCStringNoCopy(''')
edit(names[3],'\tOSDeclareDefaultStructorsWithDispatch(IOService);','''\tOSDeclareDefaultStructorsWithDispatch(IOService);
public:
\tstatic void *operator new(size_t size);
\tstatic void operator delete(void *memory, size_t size);''')
edit(names[2],'OSDefineMetaClassAndStructors(IOService, IORegistryEntry)', '''OSDefineMetaClassAndStructors(IOService, IORegistryEntry)

/* Class-specific ABI added by Monterey. Use this kernel's native zeroed,
 * tagged OSObject allocation and matching sized deallocation. */
void *
IOService::operator new(size_t size)
{
\treturn OSObject::operator new(size);
}

void
IOService::operator delete(void *memory, size_t size)
{
\tOSObject::operator delete(memory, size);
}''')
patch=''
for n in names:
 (root/n).write_text(pending[n]);patch+=''.join(difflib.unified_diff((before/n).read_text().splitlines(True),pending[n].splitlines(True),fromfile='a/Kernel/xnu/'+n,tofile='b/Kernel/xnu/'+n))
for base in (r,w):(base/'patches/monterey-bluetooth-kpis-20261024.patch').write_text(patch)
p=r/'tools/prelink-monterey-iosurface302-kpis-20261023.py';s=p.read_text()
assert "'com.apple.kpi.iokit':['" in s and "'com.apple.kpi.libkern':['" in s
s=s.replace("'com.apple.kpi.iokit':['", "'com.apple.kpi.iokit':['__ZN9IOServicenwEm','__ZN9IOServicedlEPvm','")
s=s.replace("'com.apple.kpi.libkern':['", "'com.apple.kpi.libkern':['__ZN8OSString11withCStringEPKcm','")
p.write_text(s);shutil.copy2(p,w/'tools'/p.name)
print('patch_sha256='+hashlib.sha256(patch.encode()).hexdigest())
