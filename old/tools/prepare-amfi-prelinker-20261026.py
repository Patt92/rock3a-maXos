from pathlib import Path
import difflib
import hashlib
import json
import re

r = Path('/mnt/build/ravynOS')
s = r/'src/ravynos/Developer/Default.xctoolchain/plktool'
backup = r/'build/monterey-amfi-prelinker-before-20261026'
assert not backup.exists()
names = ['plktool.c', 'plktool.h', 'kext.c', 'monterey_policy_alias.h', 'tests/monterey_policy_alias_test.c']
before = {n: (s/n).read_text() for n in names}
after = before.copy()
def edit(n, a, b):
    assert after[n].count(a) == 1, (n, a[:80], after[n].count(a))
    after[n] = after[n].replace(a, b)

digest = '9994015cfdfb231c56c54af14b5ce3a05e4269bd2a1448f21cf6c5c8ebaa3394'
assert hashlib.sha256((r/'build/monterey-amfi-audit-20261025-ak/amfi-x86_64').read_bytes()).hexdigest() == digest
edit('plktool.c', 'unsigned gMontereyEndpointSecurityV80Links = 0;', 'unsigned gMontereyEndpointSecurityV80Links = 0;\nBoolean gMontereyAMFIV80 = false;\nunsigned gMontereyAMFIV80Links = 0;')
edit('plktool.h', 'extern unsigned gMontereyEndpointSecurityV80Links;', 'extern unsigned gMontereyEndpointSecurityV80Links;\nextern Boolean gMontereyAMFIV80;\nextern unsigned gMontereyAMFIV80Links;')
edit('plktool.c', '        else\n            break;\n        --argc; ++argv;', '        else if (!strcmp(argv[1], "--monterey-amfi-v80"))\n            gMontereyAMFIV80 = true;\n        else\n            break;\n        --argc; ++argv;')
edit('plktool.c', '[--monterey-endpointsecurity-v80] kernelcache', '[--monterey-endpointsecurity-v80] [--monterey-amfi-v80] kernelcache')
block = re.search(r'    if \(gMontereyEndpointSecurityV80 && gMontereyEndpointSecurityV80Links != 1\)\n    \{.*?\n    \}', after['plktool.c'], re.S)[0]
edit('plktool.c', block, block+'\n'+block.replace('EndpointSecurity', 'AMFI'))
vector = ','.join('0x'+digest[i:i+2] for i in range(0, len(digest), 2))
function = f'''#define RAVYN_MONTEREY_AMFI_SHA256 "{digest}"
static int ravyn_monterey_amfi_identity(const unsigned char *data, size_t size)
{{
    static const unsigned char expected[32] = {{{vector}}};
    unsigned char digest[SHA256_DIGEST_LENGTH];
    return data && SHA256(data, size, digest) && !memcmp(digest, expected, 32);
}}
'''
edit('monterey_policy_alias.h', 'static uint32_t ravyn_alias_u32', function+'static uint32_t ravyn_alias_u32')
edit('kext.c', '    Boolean           montereyEndpointSecurityAliasApplied = false;', '    Boolean           montereyEndpointSecurityAliasApplied = false;\n    Boolean           montereyAMFIAliasApplied = false;')
guard = '''    if (!gMontereyAMFIV80 &&
        !strcmp(bundleIDCString, "com.apple.driver.AppleMobileFileIntegrity") &&
        ravyn_monterey_amfi_identity(CFDataGetBytePtr(kextExecutable), CFDataGetLength(kextExecutable)))
    {
        fprintf(stderr, "Pinned Monterey AMFI requires explicit --monterey-amfi-v80.\\n");
        goto finish;
    }
'''
edit('kext.c', '    if (!gMontereySandboxV80 &&', guard+'    if (!gMontereySandboxV80 &&')
a = after['kext.c'].index('    if (gMontereyEndpointSecurityV80 &&\n')
b = after['kext.c'].index('\n\n    kxldResult = kxld_link_file', a)
block = after['kext.c'][a:b]
new = block.replace('gMontereyEndpointSecurity', 'gMontereyAMFI').replace('montereyEndpointSecurityAliasApplied', 'montereyAMFIAliasApplied').replace('com.apple.iokit.EndpointSecurity', 'com.apple.driver.AppleMobileFileIntegrity').replace('ravyn_monterey_endpointsecurity_identity', 'ravyn_monterey_amfi_identity').replace('RAVYN_MONTEREY_ENDPOINTSECURITY_SHA256', 'RAVYN_MONTEREY_AMFI_SHA256').replace('MONTEREY_ENDPOINTSECURITY_V80', 'MONTEREY_AMFI_V80').replace('EndpointSecurity', 'AMFI')
edit('kext.c', block, block+'\n'+new)
edit('kext.c', '    if (montereyEndpointSecurityAliasApplied)\n        ++gMontereyEndpointSecurityV80Links;', '    if (montereyEndpointSecurityAliasApplied)\n        ++gMontereyEndpointSecurityV80Links;\n    if (montereyAMFIAliasApplied)\n        ++gMontereyAMFIV80Links;')
edit('tests/monterey_policy_alias_test.c', ' if(argc!=6)return 2;', ' if(argc!=6 && argc!=7)return 2;\n CHECK(!ravyn_monterey_amfi_identity(NULL,0));\n if(argc==7){size_t z=0;unsigned char *a=load(argv[6],&z);if(!a)return 2;CHECK(ravyn_monterey_amfi_identity(a,z));a[0]^=1;CHECK(!ravyn_monterey_amfi_identity(a,z));free(a);}')
backup.mkdir()
patch = ''
for n in names:
    p = backup/n
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(before[n])
    (s/n).write_text(after[n])
    patch += ''.join(difflib.unified_diff(before[n].splitlines(True), after[n].splitlines(True), fromfile='a/Developer/Default.xctoolchain/plktool/'+n, tofile='b/Developer/Default.xctoolchain/plktool/'+n))
(r/'patches/monterey-amfi-prelinker-20261026.patch').write_text(patch)
print('Prepared exact-donor, explicit-option AMFI v80 relocation alias; Apple executable bytes stay unchanged.')
