/* ARM bring-up crypto provider. Real LibTomCrypt primitives through the
 * Darwin19 ABI; unsupported optional algorithms remain absent. No dummy modes.
 * This is not a FIPS module or a complete replacement for Apple corecrypto. */
#include <stddef.h>
#include <stdint.h>
#include <string.h>
#include <tomcrypt.h>
#include <libkern/crypto/register_crypto.h>
#include <libkern/crypto/aes.h>
#include <kern/debug.h>
#include <pexpert/pexpert.h>
#include <corecrypto/ccsha2.h>
extern void read_random(void *, unsigned int);
#define CHECK_CRYPTO(x) do { int result=(x); if(result!=CRYPT_OK) panic("ARM crypto backend error %d",result); } while(0)
static void wipe(void *p,size_t n) { volatile unsigned char *q=p;while(n--)*q++=0; }
/* Preserve the precise legacy digest buffer layout. Backends use a local
 * hash_state, never reinterpret the smaller kernel-owned context as one. */
#define DIGEST(name,member,word,nwords,outsz,blksz) \
static word iv_##name[nwords]; \
static void compress_##name(ccdigest_state_t state,size_t blocks,const void *data) { \
 hash_state h;CHECK_CRYPTO(name##_init(&h));memcpy(h.member.state,state,sizeof(iv_##name)); \
 if(blocks>SIZE_MAX/blksz)panic("ARM digest length overflow"); \
 CHECK_CRYPTO(name##_process(&h,data,blocks*blksz));memcpy(state,h.member.state,sizeof(iv_##name));wipe(&h,sizeof(h)); \
} \
static void final_##name(const struct ccdigest_info *di,ccdigest_ctx_t ctx,unsigned char *out) { \
 hash_state h;CHECK_CRYPTO(name##_init(&h));memcpy(h.member.state,ccdigest_state(di,ctx),sizeof(iv_##name)); \
 h.member.length=ccdigest_nbits(di,ctx);h.member.curlen=ccdigest_num(di,ctx); \
 if(h.member.curlen>=blksz)panic("ARM digest invalid pending length"); \
 memcpy(h.member.buf,ccdigest_data(di,ctx),h.member.curlen);CHECK_CRYPTO(name##_done(&h,out));wipe(&h,sizeof(h)); \
} \
static const struct ccdigest_info di_##name={.output_size=outsz,.state_size=sizeof(iv_##name),.block_size=blksz,.initial_state=iv_##name,.compress=compress_##name,.final=final_##name};
DIGEST(md5,md5,uint32_t,4,16,64)
DIGEST(sha1,sha1,uint32_t,5,20,64)
DIGEST(sha256,sha256,uint32_t,8,32,64)
DIGEST(sha384,sha512,uint64_t,8,48,128)
DIGEST(sha512,sha512,uint64_t,8,64,128)
static const struct ccdigest_info *const digests[]={&di_md5,&di_sha1,&di_sha256,&di_sha384,&di_sha512};
static void init_descriptors(void) {
 hash_state h;
#define INIT(name,member) CHECK_CRYPTO(name##_init(&h));memcpy(iv_##name,h.member.state,sizeof(iv_##name));
 INIT(md5,md5) INIT(sha1,sha1) INIT(sha256,sha256) INIT(sha384,sha512) INIT(sha512,sha512)
#undef INIT
 wipe(&h,sizeof(h));
}
static void digest_final(const struct ccdigest_info *di,ccdigest_ctx_t ctx,void *out) {di->final(di,ctx,out);}
static void digest_one(const struct ccdigest_info *di,unsigned long n,const void *data,void *out) {
 ccdigest_di_decl(di,ctx);ccdigest_init(di,ctx);ccdigest_update(di,ctx,n,data);di->final(di,ctx,out);ccdigest_di_clear(di,ctx);
}
/* Both round schedules in the backend exceed XNU's fixed AES context.
 * Keep the key in the ABI-sized context and expand into a bounded local object
 * per operation. No heap allocations, global schedules, or pointer handles. */
struct aes_key {unsigned char key[32];size_t size;};
_Static_assert(sizeof(struct aes_key)<=sizeof(aes_encrypt_ctx),"AES context bound");
static int key_init(void *v,size_t n,const void *key) {
 if(n==128||n==192||n==256)n/=8;
 if(!v||!key||(n!=16&&n!=24&&n!=32))return CRYPT_INVALID_KEYSIZE;
 struct aes_key *k=v;memset(k,0,sizeof(*k));memcpy(k->key,key,n);k->size=n;return 0;
}
static int ecb_init(const struct ccmode_ecb *mode,ccecb_ctx *ctx,size_t n,const void *key){(void)mode;return key_init(ctx,n,key);}
static int cbc_init(const struct ccmode_cbc *mode,cccbc_ctx *ctx,size_t n,const void *key){(void)mode;return key_init(ctx,n,key);}
static int aes_blocks(const void *v,void *iv,size_t blocks,const void *vin,void *vout,int decrypt,int cbc) {
 const struct aes_key *k=v;const unsigned char *in=vin;unsigned char *out=vout;
 if(!k||(!in&&blocks)||(!out&&blocks)||(cbc&&!iv)||blocks>SIZE_MAX/16)return CRYPT_INVALID_ARG;
 symmetric_key expanded;int rc=rijndael_setup(k->key,(int)k->size,0,&expanded);if(rc)return rc;
 unsigned char tmp[16],saved[16];
 while(blocks--) {
  if(decrypt) {
   memcpy(saved,in,16);rc=rijndael_ecb_decrypt(in,tmp,&expanded);if(rc)break;
   for(size_t i=0;i<16;i++)out[i]=tmp[i]^(cbc?((unsigned char*)iv)[i]:0);
   if(cbc)memcpy(iv,saved,16);
  } else {
   for(size_t i=0;i<16;i++)tmp[i]=in[i]^(cbc?((unsigned char*)iv)[i]:0);
   rc=rijndael_ecb_encrypt(tmp,out,&expanded);if(rc)break;
   if(cbc)memcpy(iv,out,16);
  }
  in+=16;out+=16;
 }
 wipe(&expanded,sizeof(expanded));wipe(tmp,sizeof(tmp));wipe(saved,sizeof(saved));return rc;
}
static int ecb_enc(const ccecb_ctx *c,size_t n,const void *i,void *o){return aes_blocks(c,NULL,n,i,o,0,0);}
static int ecb_dec(const ccecb_ctx *c,size_t n,const void *i,void *o){return aes_blocks(c,NULL,n,i,o,1,0);}
static int cbc_enc(const cccbc_ctx *c,cccbc_iv *iv,size_t n,const void *i,void *o){return aes_blocks(c,iv,n,i,o,0,1);}
static int cbc_dec(const cccbc_ctx *c,cccbc_iv *iv,size_t n,const void *i,void *o){return aes_blocks(c,iv,n,i,o,1,1);}
static const struct ccmode_ecb aes_ecb_enc={.size=sizeof(struct aes_key),.block_size=16,.init=ecb_init,.ecb=ecb_enc};
static const struct ccmode_ecb aes_ecb_dec={.size=sizeof(struct aes_key),.block_size=16,.init=ecb_init,.ecb=ecb_dec};
static const struct ccmode_cbc aes_cbc_enc={.size=sizeof(struct aes_key),.block_size=16,.init=cbc_init,.cbc=cbc_enc};
static const struct ccmode_cbc aes_cbc_dec={.size=sizeof(struct aes_key),.block_size=16,.init=cbc_init,.cbc=cbc_dec};
static int rng_generate(struct ccrng_state *s,size_t n,void *out) {
 (void)s;if(!out&&n)return CRYPT_INVALID_ARG;
 while(n){unsigned int chunk=n>0x100000?0x100000:(unsigned int)n;read_random(out,chunk);out=(unsigned char*)out+chunk;n-=chunk;}return 0;
}
static struct ccrng_state rng={.generate=rng_generate};
static struct ccrng_state *rng_get(int *error){if(error)*error=0;return &rng;}
static struct crypto_functions provider={
 .ccdigest_init_fn=ccdigest_init,.ccdigest_update_fn=ccdigest_update,.ccdigest_final_fn=digest_final,.ccdigest_fn=digest_one,
 .ccmd5_di=&di_md5,.ccsha1_di=&di_sha1,.ccsha256_di=&di_sha256,.ccsha384_di=&di_sha384,.ccsha512_di=&di_sha512,
 .cchmac_init_fn=cchmac_init,.cchmac_update_fn=cchmac_update,.cchmac_final_fn=cchmac_final,.cchmac_fn=cchmac,
 .ccaes_ecb_encrypt=&aes_ecb_enc,.ccaes_ecb_decrypt=&aes_ecb_dec,.ccaes_cbc_encrypt=&aes_cbc_enc,.ccaes_cbc_decrypt=&aes_cbc_dec,.ccrng_fn=rng_get
};
#include "bootstrap-crypto-vectors.h"
static void verify(const void *got,const void *expected,size_t n,const char *what) {
 unsigned char diff=0;const unsigned char *a=got,*b=expected;for(size_t i=0;i<n;i++)diff|=a[i]^b[i];
 if(diff)panic("ARM crypto known-answer failure: %s",what);
}
static unsigned int selftest(void) {
 unsigned char output[128],data[333],key[173];unsigned int checks=0;
 for(size_t i=0;i<sizeof(data);i++)data[i]=(unsigned char)(i*17+3);
 for(size_t i=0;i<sizeof(key);i++)key[i]=(unsigned char)(i*13+7);
 for(size_t i=0;i<5;i++) {
  const struct ccdigest_info *di=digests[i];
  digest_one(di,3,"abc",output);verify(output,kat_abc[i],di->output_size,"digest abc");checks++;
  ccdigest_di_decl(di,ctx);ccdigest_init(di,ctx);ccdigest_update(di,ctx,1,data);ccdigest_update(di,ctx,128,data+1);ccdigest_update(di,ctx,204,data+129);di->final(di,ctx,output);verify(output,kat_long[i],di->output_size,"split digest");ccdigest_di_clear(di,ctx);checks++;
  cchmac(di,sizeof(key),key,sizeof(data),data,output);verify(output,kat_hmac[i],di->output_size,"long-key HMAC");checks++;
 }
 unsigned char plain[64],iv[16],back[64];struct aes_key ctx;
 for(size_t i=0;i<64;i++)plain[i]=(unsigned char)(i*11+5);
 for(size_t i=0;i<3;i++) {
  CHECK_CRYPTO(key_init(&ctx,16+8*i,kat_key));
  CHECK_CRYPTO(ecb_enc((void*)&ctx,4,plain,output));verify(output,kat_ecb[i],64,"AES ECB");checks++;
  CHECK_CRYPTO(ecb_dec((void*)&ctx,4,output,back));verify(back,plain,64,"AES ECB decrypt");checks++;
  memcpy(iv,kat_iv,16);CHECK_CRYPTO(cbc_enc((void*)&ctx,(void*)iv,4,plain,output));verify(output,kat_cbc[i],64,"AES CBC");verify(iv,output+48,16,"AES CBC final IV");checks++;
  memcpy(iv,kat_iv,16);CHECK_CRYPTO(cbc_dec((void*)&ctx,(void*)iv,4,output,output));verify(output,plain,64,"AES CBC in-place decrypt");verify(iv,kat_cbc[i]+48,16,"AES CBC decrypt IV");checks++;
 }
 if(key_init(&ctx,15,kat_key)==0)panic("ARM crypto accepted invalid AES key");checks++;
 wipe(&ctx,sizeof(ctx));wipe(output,sizeof(output));wipe(back,sizeof(back));wipe(key,sizeof(key));return checks;
}
int ravyn_bootstrap_crypto_start(void) {
 init_descriptors();unsigned int n=selftest();
 if(register_crypto_functions(&provider)!=0)panic("ARM crypto duplicate provider registration");
 kprintf("RAVYN ARM crypto: %u known-answer checks passed; AES/MD5/SHA/HMAC registered; optional modes unavailable\n",n);return 0;
}