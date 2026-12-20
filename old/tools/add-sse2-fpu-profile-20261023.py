from pathlib import Path
import difflib,hashlib,json,shutil
r=Path('/mnt/build/ravynOS');s=r/'src/ravynos/Kernel/xnu'
backup=r/'build/sse2-fpu-profile-20261023-before';assert not backup.exists()
def change(rel,fn):
 p=s/rel;t=p.read_text();u=fn(t);assert u!=t
 b=backup/rel;b.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(p,b);p.write_text(u)
 return ''.join(difflib.unified_diff(t.splitlines(True),u.splitlines(True),fromfile='a/Kernel/xnu/'+rel,tofile='b/Kernel/xnu/'+rel))
def cpuid(t):
 marker='\tcpuid_set_generic_info(info_p);\n'
 assert t.count(marker)==1
 return t.replace(marker,marker+'''
    /* Opt-in OS ISA policy, extending XNU's existing _fpu boot selector.
     * Select the actual FXSAVE/SSE2 context path, generic dyld subtype and
     * commpage capabilities together. Never merely falsify a sysctl value.
     * Apply on every refresh, including any post-CR4 CPUID reevaluation. */
    char fpu_profile[20] = {0};
    if (PE_parse_boot_argn("_fpu", fpu_profile, sizeof(fpu_profile)) &&
        !strncmp(fpu_profile, "sse2", sizeof("sse2"))) {
        info_p->cpuid_features &= ~(CPUID_FEATURE_XSAVE | CPUID_FEATURE_OSXSAVE |
            CPUID_FEATURE_AVX1_0 | CPUID_FEATURE_FMA | CPUID_FEATURE_F16C);
        info_p->cpuid_leaf7_features &= ~(CPUID_LEAF7_FEATURE_AVX2 |
            CPUID_LEAF7_FEATURE_MPX | CPUID_LEAF7_FEATURE_AVX512F |
            CPUID_LEAF7_FEATURE_AVX512DQ | CPUID_LEAF7_FEATURE_AVX512IFMA |
            CPUID_LEAF7_FEATURE_AVX512CD | CPUID_LEAF7_FEATURE_AVX512BW |
            CPUID_LEAF7_FEATURE_AVX512VL | CPUID_LEAF7_FEATURE_AVX512VBMI |
            CPUID_LEAF7_FEATURE_VAES | CPUID_LEAF7_FEATURE_VPCLMULQDQ |
            CPUID_LEAF7_FEATURE_AVX512VNNI | CPUID_LEAF7_FEATURE_AVX512BITALG |
            CPUID_LEAF7_FEATURE_AVX512VPCDQ);
        info_p->cpuid_leaf7_extfeatures &= ~(CPUID_LEAF7_EXTFEATURE_AVX5124VNNIW |
            CPUID_LEAF7_EXTFEATURE_AVX5124FMAPS);
        printf("RAVYN-FPU-PROFILE sse2: FXSAVE, AVX disabled, generic x86_64 subtype\\n");
    }
''',1)
patch=change('osfmk/i386/cpuid.c',cpuid)
def fpu(t):
 marker='''\t}

\tif (cpu_number() == master_cpu) {
\t\tkprintf("fpu_state: %s, state_size: %d\\n",'''
 assert t.count(marker)==1
 return t.replace(marker,'''\t} else {
        /* FXSAVE mode must not leave an inherited OSXSAVE enable behind.
         * With CR4.OSXSAVE clear, AVX faults and user CPUID reports OSXSAVE=0. */
        set_cr4(get_cr4() & ~CR4_OSXSAVE);
\t}

\tif (cpu_number() == master_cpu) {
\t\tkprintf("fpu_state: %s, state_size: %d\\n",''',1)
patch+=change('osfmk/i386/fpu.c',fpu)
out=r/'patches/sse2-fpu-profile-20261023.patch';out.write_text(patch)
report={'boot_arg':'_fpu=sse2','default_unchanged':True,'source_backup':str(backup),
 'patch_sha256':hashlib.sha256(out.read_bytes()).hexdigest(),'runtime':'UNTESTED'}
(r/'logs/sse2-fpu-profile-20261023-source.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps(report,indent=2))
