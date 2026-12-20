from pathlib import Path
r=Path('/mnt/build/ravynOS')
p=r/'tools/build-monterey-service-observer.py';s=p.read_text()
old="p.add_argument('--stack-probe',type=Path);";new=old+"p.add_argument('--extra',type=Path,action='append',default=[]);"
assert old in s;s=s.replace(old,new)
s=s.replace('if a.stack_probe:files.append(a.stack_probe)','if a.stack_probe:files.append(a.stack_probe)\nfiles.extend(a.extra)')
p.write_text(s);compile(s,str(p),'exec')
import plistlib
p=r/'build/monterey-actual-root-uuid.plist';m=plistlib.loads(p.read_bytes())
m['boot-args']+=' vm_map_debug_apple_protect=1'
(r/'build/monterey-actual-root-protected-slice.plist').write_bytes(plistlib.dumps(m))
