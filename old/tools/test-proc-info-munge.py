from pathlib import Path
import hashlib,json,subprocess
r=Path('/mnt/build/ravynOS');s=(r/'src/ravynos/Kernel/xnu/bsd/dev/munge.c').read_text();start=s.index('void\nmunge_wwwwllww(void *args)');end=s.index('\nvoid\n',start+5);function=s[start:end]
w=r/'build/proc-info-munge-test';w.mkdir(exist_ok=True);p=w/'test.c';binary=w/'test'
main=r"""
int main(void) {
    uint32_t state=0x12345678;
    for (int n=0;n<1024;n++) {
        union { uint64_t align[12]; unsigned char bytes[96]; } storage;
        uint32_t input[10];uint64_t expected[8];
        memset(storage.bytes,0xa5,sizeof(storage.bytes));
        for(int i=0;i<10;i++){state=state*1664525u+1013904223u;input[i]=state;}
        memcpy(storage.bytes,input,sizeof(input));
        for(int i=0;i<4;i++)expected[i]=input[i];
        expected[4]=(uint64_t)input[4]|((uint64_t)input[5]<<32);
        expected[5]=(uint64_t)input[6]|((uint64_t)input[7]<<32);
        expected[6]=input[8];expected[7]=input[9];
        munge_wwwwllww(storage.bytes);
        if(memcmp(storage.bytes,expected,sizeof(expected))){printf("MUNGE_FAIL case=%d\n",n);return 1;}
        for(size_t i=64;i<sizeof(storage.bytes);i++)if(storage.bytes[i]!=0xa5){puts("MUNGE_CANARY_FAIL");return 1;}
    }
    puts("MUNGE_TEST cases=1024 failures=0");return 0;
}
"""
p.write_text('#include <stdint.h>\n#include <string.h>\n#include <stdio.h>\n'+function+'\n'+main)
command=['cc','-std=c11','-O2','-Wall','-Wextra','-Werror','-fno-strict-aliasing',str(p),'-o',str(binary)]
subprocess.run(command,check=True);result=subprocess.run([str(binary)],capture_output=True,text=True,check=True)
report={'command':command,'source_function_sha256':hashlib.sha256(function.encode()).hexdigest(),'result':result.stdout,'scope':'Host-only in-place 32-to-64 argument marshalling and trailing canary; no 32-bit guest or ARM runtime acceptance.'}
(r/'logs/monterey-procinfo-munge-test.json').write_text(json.dumps(report,indent=2)+'\n');print(result.stdout)
