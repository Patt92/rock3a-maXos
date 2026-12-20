from pathlib import Path
import difflib,hashlib,json,shutil
r=Path('/mnt/build/ravynOS');p=r/'src/ravynos/Kernel/xnu/osfmk/i386/cpuid.c'
t=p.read_text();a=t.index('    /* Opt-in OS ISA policy,');b=t.index('\n\tcpuid_determine_vendor(info_p);',a)
block=t[a:b]
assert block.count('printf(')==1
block='\n'.join(x for x in block.splitlines() if 'printf(' not in x)+'\n'
shutil.copy2(p,r/'build/cpuid-before-late-sse2-policy-20261023.c')
t=t[:a]+t[b:]
marker='\tinfo_p->cpuid_cpu_type = CPU_TYPE_X86;\n'
assert t.count(marker)==1
t=t.replace(marker,marker+'\n'+block,1)
p.write_text(t)
before=r/'build/sse2-fpu-profile-20261023-before'
patch=''
for rel in ['osfmk/i386/cpuid.c','osfmk/i386/fpu.c']:
 q=r/'src/ravynos/Kernel/xnu'/rel
 patch+=''.join(difflib.unified_diff((before/rel).read_text().splitlines(True),q.read_text().splitlines(True),fromfile='a/Kernel/xnu/'+rel,tofile='b/Kernel/xnu/'+rel))
out=r/'patches/sse2-fpu-profile-20261023.patch';out.write_text(patch)
print(json.dumps({'change':'Preserve raw CPU identity classification; no printf during lazy CPUID construction','patch_sha256':hashlib.sha256(out.read_bytes()).hexdigest()},indent=2))
