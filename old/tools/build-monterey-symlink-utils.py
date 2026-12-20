#!/usr/bin/env python3
"""Build revised helpers and a symlink-xattr regression disk without replacing old media."""
from pathlib import Path
import hashlib,json,os,shutil,struct,subprocess
ROOT=Path('/mnt/build/ravynOS');WORK=ROOT/'build/yaa-materialize-symlink-darwin19'
WORK.mkdir(exist_ok=True)
vmdk=Path('/mnt/c/Users/Whoever/Documents/ravynOS/vmware/monterey-root-builder/monterey-symlink-utils.vmdk')
raw=WORK/'utilities.raw'
if raw.exists() or vmdk.exists():raise SystemExit('refusing to overwrite existing revision media')
base=json.loads((ROOT/'build/yaa-materialize-darwin19/build-manifest.json').read_text())['command']
env=os.environ.copy();env['LD_LIBRARY_PATH']=str(ROOT/'build/host/lib')+':'+str(ROOT/'build/Toolchains/Default.xctoolchain/usr/lib')
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
builds=[]
for name in ('yaa-materialize','yaa-materialize-data'):
    source=ROOT/'tools'/(name+'.c');binary=WORK/name
    cmd=base[:-3]+[str(source),'-o',str(binary)]
    subprocess.run(cmd,env=env,check=True)
    builds.append({'command':cmd,'source_sha256':sha(source),'binary_sha256':sha(binary),'binary_bytes':binary.stat().st_size})
    shutil.copy2(source,WORK/source.name)
probe=WORK/'symlink-xattr-check.c'
probe.write_text('''#include <sys/xattr.h>
#include <stdio.h>
#include <string.h>
#include <errno.h>
int main(int argc,char **argv) {
 if(argc!=3)return 2;
 const char *name="org.ravynos.symlink-test";char buf[64];
 const unsigned char expected[]={0x6c,0x69,0x6e,0x6b,0,0x61,0x74,0x74,0x72};
 ssize_t n=getxattr(argv[1],name,buf,sizeof(buf),0,XATTR_NOFOLLOW);
 if(n!=(ssize_t)sizeof(expected)||memcmp(buf,expected,sizeof(expected)))return 3;
 errno=0;n=getxattr(argv[2],name,buf,sizeof(buf),0,0);
 if(n!=-1||errno!=ENOATTR)return 4;
 puts("SYMLINK_XATTR_ONLY_LINK_PASS");return 0;
}
''')
subprocess.run(base[:-3]+[str(probe),'-o',str(WORK/'symlink-xattr-check')],env=env,check=True)
def number(key,value,width=4):return key.encode()+str(width).encode()+value.to_bytes(width,'little')
def string(key,value):
    data=value.encode();return key.encode()+b'P'+struct.pack('<H',len(data))+data
def record(typ,path,data=b'',target=None,xattr=None):
    header=number('TYP',ord(typ),1)+string('PAT',path)+number('UID',0,1)+number('GID',20,1)+number('MOD',0o777 if typ=='L' else 0o755,2)+number('FLG',0)+b'MTMT'+struct.pack('<qI',1710000000,0)
    body=b''
    if target is not None:header+=string('LNK',target)
    if typ=='F':header+=b'DATA'+struct.pack('<H',len(data));body+=data
    if xattr is not None:
        item=b'org.ravynos.symlink-test\0'+xattr;packed=struct.pack('<I',len(item)+4)+item
        header+=b'XATA'+struct.pack('<H',len(packed));body+=packed
    return b'YAA1'+struct.pack('<H',len(header)+6)+header+body
(WORK/'symlink-fixture.yaa').write_bytes(record('D','')+record('F','target',b'target contents\n')+record('L','link',target='target',xattr=b'link\0attr'))
for name in ('fixture.yaa','prefix-fixture.yaa','fixture-expected.json','run-data.sh'):
    shutil.copy2(ROOT/'build/yaa-materialize-data-darwin19'/name,WORK/name)
runroot=(ROOT/'build/yaa-materialize-darwin19/run-root.sh').read_text().replace('TOOL=/private/var/tmp/yaa-materialize','TOOL=/Volumes/.ravyn-lab/data-utils/yaa-materialize')
(WORK/'run-root.sh').write_text(runroot)
(WORK/'build-manifest.json').write_text(json.dumps({'builds':builds,'probe_sha256':sha(WORK/'symlink-xattr-check'),'fixture_sha256':sha(WORK/'symlink-fixture.yaa')},indent=2)+'\n')
with raw.open('xb') as stream:stream.truncate(16*1024*1024)
subprocess.run(['mkfs.fat','-F','16','-n','RAVYNFIX',str(raw)],check=True)
for path in sorted(WORK.iterdir()):
    if path.is_file() and path!=raw:subprocess.run(['mcopy','-i',str(raw),str(path),'::/'+path.name],check=True)
subprocess.run(['qemu-img','convert','-f','raw','-O','vmdk','-o','subformat=monolithicSparse',str(raw),str(vmdk)],check=True)
subprocess.run(['qemu-img','check',str(vmdk)],check=True)
print(json.dumps({'builds':builds,'vmdk':str(vmdk),'vmdk_sha256':sha(vmdk)},indent=2))
