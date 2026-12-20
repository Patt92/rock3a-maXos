#!/usr/bin/env python3
from pathlib import Path
import json,subprocess,hashlib,hmac,shutil
r=Path(__file__).resolve().parents[2];a=r/'arm64';ltc=a/'src/libtomcrypt';out=a/'build/runtime/bootstrap-crypto';out.mkdir(parents=True,exist_ok=True)
# Independent expected answers: Python hashes/HMAC and OpenSSL AES, not the
# implementation under test. All material here is public deterministic test data.
data=bytes((i*17+3)%256 for i in range(333));key=bytes((i*13+7)%256 for i in range(173));names=['md5','sha1','sha256','sha384','sha512']
rows=lambda vals:'{'+','.join('{'+','.join(hex(b) for b in v)+'}' for v in vals)+'}'
vectors='static const unsigned char kat_abc[5][64]='+rows([hashlib.new(n,b'abc').digest() for n in names])+';\n'
vectors+='static const unsigned char kat_long[5][64]='+rows([hashlib.new(n,data).digest() for n in names])+';\n'
vectors+='static const unsigned char kat_hmac[5][64]='+rows([hmac.digest(key,data,n) for n in names])+';\n'
aeskey=bytes(range(32));iv=bytes(range(16));plain=bytes((i*11+5)%256 for i in range(64));expected={}
for mode in ['ecb','cbc']:
 vals=[]
 for bits in [128,192,256]:
  cmd=['openssl','enc','-aes-'+str(bits)+'-'+mode,'-K',aeskey[:bits//8].hex(),'-nopad']
  if mode=='cbc':cmd+=['-iv',iv.hex()]
  vals.append(subprocess.check_output(cmd,input=plain))
 vectors+='static const unsigned char kat_'+mode+'[3][64]='+rows(vals)+';\n'
vectors+='static const unsigned char kat_key[32]='+rows([aeskey])[1:-1]+';\n'
vectors+='static const unsigned char kat_iv[16]='+rows([iv])[1:-1]+';\n'
(a/'tools/bootstrap-crypto-vectors.h').write_text(vectors)
# Reuse the target/SDK API flags that compiled the real pthread component.
flags=json.loads((a/'logs/pthread-build-commands.json').read_text())[0];flags=flags[:flags.index('-c')]
flags=[f for f in flags if not f.startswith('-Dpthread_kern=') and not f.startswith('-Dcurrent_uthread=')]
flags+=['-I'+str(r/'src/ravynos/Kernel/xnu/EXTERNAL_HEADERS'),'-I'+str(ltc/'src/headers'),'-I'+str(a/'tools'),'-DLTC_NOTHING','-DLTC_RIJNDAEL','-DLTC_MD5','-DLTC_SHA1','-DLTC_SHA256','-DLTC_SHA384','-DLTC_SHA512','-DLTC_NO_FILE','-DLTC_NO_TEST','-DLTC_NO_PROTOTYPES','-DARGTYPE=4']
# Keep portable backend symbols private; XNU has its own SHA1 API.
for algorithm in ['md5','sha1','sha256','sha384','sha512','rijndael']:
 for operation in ['init','process','done','setup','ecb_encrypt','ecb_decrypt','keysize','desc']:
  symbol=algorithm+'_'+operation
  flags.append('-D'+symbol+'=ravyn_ltc_'+symbol)
sources=[ltc/'src/ciphers/aes/aes.c',ltc/'src/hashes/md5.c',ltc/'src/hashes/sha1.c',ltc/'src/hashes/sha2/sha256.c',ltc/'src/hashes/sha2/sha384.c',ltc/'src/hashes/sha2/sha512.c',a/'tools/bootstrap-crypto.c']
commands=[];objects=[]
with (a/'logs/bootstrap-crypto-build.log').open('w') as log:
 for i,src in enumerate(sources):
  obj=out/(str(i)+'-'+src.stem+'.o');cmd=flags+['-c',str(src),'-o',str(obj)];commands.append(cmd)
  ret=subprocess.run(cmd,stdout=log,stderr=subprocess.STDOUT)
  if ret.returncode:
   (a/'logs/bootstrap-crypto-commands.json').write_text(json.dumps(commands,indent=2));print('Compile failed:',src);raise SystemExit(ret.returncode)
  objects.append(str(obj))
 subprocess.run(['llvm-ar','rcs',str(out/'libbootstrap_crypto.a')]+objects,stdout=log,stderr=subprocess.STDOUT,check=True)
(a/'logs/bootstrap-crypto-commands.json').write_text(json.dumps(commands,indent=2))
manifest={'backend':'https://github.com/libtom/libtomcrypt','commit':subprocess.check_output(['git','-C',str(ltc),'rev-parse','HEAD'],text=True).strip(),'license':(ltc/'LICENSE').read_text(),'sources':[str(p) for p in sources],'known_answers':{'hash_hmac':'Python hashlib/hmac','AES':'OpenSSL enc, ECB/CBC with 128/192/256-bit keys'},'archive_sha256':hashlib.sha256((out/'libbootstrap_crypto.a').read_bytes()).hexdigest(),'registration':'pending actual kernel KAT and boot','supported':['AES ECB/CBC128/192/256','MD5','SHA1','SHA256','SHA384','SHA512','HMAC','existing seeded kernel RNG'],'unsupported':['XTS','GCM','ChaChaPoly','DES/3DES','RC4','Blowfish','CAST','RSA','external PRNG reseed component']}
(a/'logs/bootstrap-crypto-build.json').write_text(json.dumps(manifest,indent=2));print('Built portable bootstrap crypto provider; kernel KAT/registration not yet accepted')