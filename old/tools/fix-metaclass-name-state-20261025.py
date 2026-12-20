from pathlib import Path
import difflib,hashlib,json
r=Path('/mnt/build/ravynOS');w=Path('/mnt/c/Users/Whoever/Documents/ravynOS');root=r/'src/ravynos/Kernel/xnu';backup=r/'build/metaclass-name-state-before-20261025';assert not backup.exists();patch=[];records=[]
def edit(rel,fn):
 p=root/rel;old=p.read_text();new=fn(old);assert old!=new;d=backup/rel;d.parent.mkdir(parents=True,exist_ok=True);d.write_text(old);p.write_text(new);records.append({'file':rel,'before':hashlib.sha256(old.encode()).hexdigest(),'after':hashlib.sha256(new.encode()).hexdigest()});patch.append(''.join(difflib.unified_diff(old.splitlines(True),new.splitlines(True),fromfile='a/Kernel/xnu/'+rel,tofile='b/Kernel/xnu/'+rel)))
def header(s):
 needle='\tconst OSSymbol * getClassNameSymbol() const;';assert s.count(needle)==1
 return s.replace(needle,needle+'\n\t/* Owned symbol, including pre-registration C-string class names. */\n\tconst OSSymbol * copyClassNameSymbol() const;')
edit('libkern/libkern/c++/OSMetaClass.h',header)
def method(s):
 needle='unsigned int\nOSMetaClass::getClassSize() const';assert s.count(needle)==1
 helper='''/* className is a raw C string until postModLoad installs both the symbol
 * and reserved->kext under sAllClassesLock. Observe that transition under
 * the same lock; object/vtable bytes are never a representation tag. */
const OSSymbol *
OSMetaClass::copyClassNameSymbol() const
{
    const OSSymbol *symbol = NULL;
    IOLockLock(sAllClassesLock);
    if (className) {
        if (reserved && reserved->kext) {
            symbol = className;
            symbol->retain();
        } else {
            symbol = OSSymbol::withCString((const char *)className);
        }
    }
    IOLockUnlock(sAllClassesLock);
    return symbol;
}

'''
 return s.replace(needle,helper+needle)
edit('libkern/c++/OSMetaClass.cpp',method)
def catalogue(s):
 a=s.index('static bool gIOCatalogueWarnedRawMetaClassName;');b=s.index('\n\n/*********************************************************************',a)
 s=s[:a]+s[b:]
 old='''		bool needsRelease = false;
		/* Use our helper to avoid early C-string classNames */
		const OSSymbol *classSym = IOCatalogueMetaClassSymbol(meta, &needsRelease);
		array = classSym ? OSDynamicCast(OSArray, personalities->getObject(classSym)) : NULL;
		if (needsRelease && classSym) {
			classSym->release();
		}'''
 new='''        const OSSymbol *classSym = meta->copyClassNameSymbol();
        array = classSym ? OSDynamicCast(OSArray, personalities->getObject(classSym)) : NULL;
        if (classSym) {
            classSym->release();
        }'''
 assert s.count(old)==1
 return s.replace(old,new)
edit('iokit/Kernel/IOCatalogue.cpp',catalogue)
p=''.join(patch);report={'files':records,'patch_sha256':hashlib.sha256(p.encode()).hexdigest(),'cause':'Existing IOCatalogue helper tests first byte A-Z/a-z/_ to treat pointer as raw class-name C string. New kernel OSSymbol vtable address begins0x50; valid symbol is misread as text, preventing early driver matching. AH raw log shows bogus normalized name immediately after IOKit init.','fix':'New nonvirtual owned-symbol accessor observes existing reserved->kext registration marker under sAllClassesLock, matching postModLoad and destructor representation contract. Retain real symbols or copy actual raw names. IOCatalogue releases returned owned symbol; no class layout/vtable change, no guessed byte tag.','runtime':'UNTESTED'}
for base in (r,w):(base/'patches/metaclass-name-state-20261025.patch').write_text(p);(base/'logs/metaclass-name-state-source-20261025.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps(report,indent=2))
