from pathlib import Path
import subprocess,json,hashlib
r=Path('/mnt/build/ravynOS');w=Path('/mnt/c/Users/Whoever/Documents/ravynOS')
src=r/'src/ravynos/Kernel/xnu/bsd/kern/ubc_subr.c';s=src.read_text()
def function(name):
    a=s.index('\n'+name+'(');a=s.rfind('\n\n',0,a)+2;b=s.index('\n}',a)+2
    return s[a:b]+'\n'
functions='\n'.join(function(n) for n in ('csblob_find_blob_bytes','csblob_find_blob','find_special_slot','csblob_get_der_entitlements'))
header=r/'src/ravynos/Kernel/xnu/osfmk/kern/cs_blobs.h'
pre=r'''#include <stdint.h>
#include <stddef.h>
#include <stdlib.h>
#include <stdio.h>
#include <string.h>
#include <arpa/inet.h>
#include <openssl/sha.h>
#define EBADEXEC 85
#define __DECONST(t,p) ((t)(uintptr_t)(const void *)(p))
'''+ '#include "'+str(header)+'"\n'+r'''
union cs_hash_union {SHA256_CTX sha;};
struct hasher {size_t cs_size,cs_digest_size;void (*cs_init)(union cs_hash_union *);void (*cs_update)(union cs_hash_union *,const void *,size_t);void (*cs_final)(void *,union cs_hash_union *);};
struct cs_blob {uint32_t csb_flags;uintptr_t csb_mem_kaddr;size_t csb_mem_size;const CS_CodeDirectory *csb_cd;const struct hasher *csb_hashtype;};
static void hi(union cs_hash_union *u){SHA256_Init(&u->sha);}
static void hu(union cs_hash_union *u,const void *p,size_t n){SHA256_Update(&u->sha,p,n);}
static void hf(void *out,union cs_hash_union *u){SHA256_Final(out,&u->sha);}
static const struct hasher hasher={32,32,hi,hu,hf};
static uint8_t cshash_zero[CS_HASH_MAX_SIZE]={0};
'''
test=r'''
static int failed,checks;
#define CHECK(label,condition) do{checks++;printf("DER_HOST %s %s\n",label,(condition)?"PASS":"FAIL");if(!(condition))failed++;}while(0)
int main(void){
 unsigned char memory[1024]={0};CS_SuperBlob *sb=(void *)memory;
 size_t cdo=sizeof(*sb)+2*sizeof(CS_BlobIndex),cdsize=sizeof(CS_CodeDirectory)+7*32,dero=cdo+cdsize;
 CS_CodeDirectory *cd=(void *)(memory+cdo);CS_GenericBlob *der=(void *)(memory+dero);
 sb->magic=htonl(CSMAGIC_EMBEDDED_SIGNATURE);sb->count=htonl(2);sb->length=htonl(dero+12);
 sb->index[0].type=htonl(CSSLOT_CODEDIRECTORY);sb->index[0].offset=htonl(cdo);
 sb->index[1].type=htonl(CSSLOT_DER_ENTITLEMENTS);sb->index[1].offset=htonl(dero);
 cd->magic=htonl(CSMAGIC_CODEDIRECTORY);cd->length=htonl(cdsize);cd->hashOffset=htonl(cdsize);cd->nSpecialSlots=htonl(7);
 der->magic=htonl(CSMAGIC_EMBEDDED_DER_ENTITLEMENTS);der->length=htonl(12);
 memory[dero+8]=0x31;memory[dero+9]=2;memory[dero+10]=5;
 unsigned char *hash=memory+cdo+cdsize-7*32;SHA256((void *)der,12,hash);
 struct cs_blob blob={CS_VALID,(uintptr_t)memory,dero+12,cd,&hasher};void *out=NULL;size_t length=0;int e;
 e=csblob_get_der_entitlements(&blob,&out,&length);CHECK("signed_hash_matches",e==0&&out==der&&length==12);
 memory[dero+11]^=1;e=csblob_get_der_entitlements(&blob,&out,&length);CHECK("tampered_payload_rejected",e==EBADEXEC&&out==NULL&&length==0);memory[dero+11]^=1;
 der->magic=htonl(CSMAGIC_EMBEDDED_ENTITLEMENTS);e=csblob_get_der_entitlements(&blob,&out,&length);CHECK("wrong_magic_rejected",e==EBADEXEC);der->magic=htonl(CSMAGIC_EMBEDDED_DER_ENTITLEMENTS);
 sb->index[1].type=htonl(8);e=csblob_get_der_entitlements(&blob,&out,&length);CHECK("missing_hashed_blob_rejected",e==EBADEXEC);
 memset(hash,0,32);e=csblob_get_der_entitlements(&blob,&out,&length);CHECK("absent_zero_hash_empty",e==0&&out==NULL&&length==0);
 sb->index[1].type=htonl(CSSLOT_DER_ENTITLEMENTS);e=csblob_get_der_entitlements(&blob,&out,&length);CHECK("zero_hash_with_blob_rejected",e==EBADEXEC);SHA256((void *)der,12,hash);
 cd->nSpecialSlots=htonl(6);e=csblob_get_der_entitlements(&blob,&out,&length);CHECK("blob_without_signed_slot_rejected",e==EBADEXEC);cd->nSpecialSlots=htonl(7);
 blob.csb_flags=0;e=csblob_get_der_entitlements(&blob,&out,&length);CHECK("invalid_signature_rejected",e==EBADEXEC);blob.csb_flags=CS_VALID;
 blob.csb_hashtype=NULL;e=csblob_get_der_entitlements(&blob,&out,&length);CHECK("missing_hasher_rejected",e==EBADEXEC);
 printf("DER_HOST checks=%d failures=%d\n",checks,failed);return failed?1:0;
}
'''
out=r/'build/der-validation-host-20261024.c';out.write_text(pre+functions+test)
binary=out.with_suffix('');cmd=['clang','-O1','-g','-fsanitize=address,undefined','-Wno-deprecated-declarations',str(out),'-lcrypto','-o',str(binary)]
c=subprocess.run(cmd,capture_output=True,text=True);result=subprocess.run([str(binary)],capture_output=True,text=True) if c.returncode==0 else c
report={'source_sha256':hashlib.sha256(src.read_bytes()).hexdigest(),'scope':'Exact DER getter, signature finder and special-slot lookup extracted from current kernel source; host SHA256 wrapper. Kernel execution, full signature parser/reconstitution and libxpc are separate native checks.','compile_exit':c.returncode,'compile_stderr':c.stderr,'test_exit':result.returncode,'stdout':result.stdout,'stderr':result.stderr,'command':cmd}
for base in (r,w):(base/'logs/monterey-der-validation-host-20261024.json').write_text(json.dumps(report,indent=2)+'\n')
print(result.stdout);print(result.stderr);raise SystemExit(result.returncode)
