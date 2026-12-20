from pathlib import Path
import hashlib, json, shutil
r=Path('/mnt/build/ravynOS')
p=r/'src/ravynos/Kernel/Extensions/IOGraphics/IOGraphicsFamily/IOFramebuffer.cpp'
backup=r/'build/iosurface302-backport-20261023-before/IOGraphics/IOFramebuffer.cpp'
assert not backup.exists()
s=p.read_text()
before=hashlib.sha256(p.read_bytes()).hexdigest()
def sub(a,b):
    global s
    assert s.count(a)==1,(a[:90],s.count(a))
    s=s.replace(a,b)
sub('struct IOFramebufferPrivate\n{\n',
    'struct IOFramebufferPrivate\n{\n    IOInterruptEventSource *fCloseWorkES;\n    bool fClosePending;\n')
for block in [
'''#if 0
    RELEASE_EVENT_SOURCE(gIOFBSystemWorkLoop, __private->fCloseWorkES);
#endif''',
'''#if 0
        __private->fCloseWorkES = IOInterruptEventSource::interruptEventSource(this,
            OSMemberFunctionCast(IOInterruptEventSource::Action, this,
                &IOFramebuffer::closeWork));
        if (!static_cast<bool>(__private->fCloseWorkES)) return false;
        gIOFBSystemWorkLoop->addEventSource(__private->fCloseWorkES);
#endif''',
'''#if 0
    __private->fClosePending = true;
    do {
        __private->fCloseWorkES->interruptOccurred(0, 0, 0);
        FBWL(this)->sleepGate(&__private->fClosePending, THREAD_UNINT);
    } while (__private->fClosePending);
#endif''']:
    sub(block,block.replace('#if 0\n','').replace('\n#endif',''))
sub('''    //__private->fClosePending = false;
    //FBWL(this)->wakeupGate(&__private->fClosePending, kManyThreadWakeup);''',
'''    __private->fClosePending = false;
    FBWL(this)->wakeupGate(&__private->fClosePending, kManyThreadWakeup);
    IOLog("RAVYN-IOFB-CLOSE %s owner_cleared=%d\\n", thisName,
        fServerConnect == NULL);''')
backup.parent.mkdir(parents=True,exist_ok=True)
shutil.copy2(p,backup)
oldbin=r/'build/obj/IOGraphics/IOGOPFramebuffer.kext/Contents/MacOS/IOGOPFramebuffer'
shutil.copytree(oldbin.parents[2],r/'build/iosurface302-graphics-before-20261023/IOGOPFramebuffer.kext')
p.write_text(s)
print(json.dumps({'before':before,'after':hashlib.sha256(p.read_bytes()).hexdigest(),
    'userclient_trace_preserved': 'No other IOGraphics source replaced'},indent=2))
