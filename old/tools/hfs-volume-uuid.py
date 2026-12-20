#!/usr/bin/env python3
"""Read a real HFS+/HFSX volume UUID using AppleFileSystemDriver's algorithm."""
from pathlib import Path
import argparse, hashlib, json, subprocess, tempfile, uuid
root=Path(__file__).resolve().parent.parent
parser=argparse.ArgumentParser()
parser.add_argument('image',type=Path)
parser.add_argument('--format',choices=['raw','vmdk'],default='raw')
parser.add_argument('--offset',type=int,default=0,help='HFS volume offset inside raw image')
a=parser.parse_args()
if a.offset<0 or (a.format=='vmdk' and a.offset):parser.error('VMDK input must be a whole HFS volume')
if a.format=='vmdk':
    with tempfile.TemporaryDirectory(prefix='hfs-uuid-',dir=root/'build') as work:
        prefix=Path(work)/'prefix.bin'
        subprocess.run(['qemu-img','dd','-f','vmdk','if='+str(a.image),'of='+str(prefix),'bs=512','count=3'],check=True)
        header=prefix.read_bytes()[1024:1536]
else:
    with a.image.open('rb') as stream:
        stream.seek(a.offset+1024);header=stream.read(512)
if len(header)!=512 or header[:2] not in (b'H+',b'HX'):raise SystemExit('Not an HFS+/HFSX volume header')
volume_id=header[104:112]
if volume_id==bytes(8):raise SystemExit('HFS Finder volume ID is unset; refusing an ambiguous UUID')
namespace=bytes.fromhex('B3E20F39F29211D697A400306543ECAC')
digest=bytearray(hashlib.md5(namespace+volume_id).digest())
digest[6]=(digest[6]&15)|0x30;digest[8]=(digest[8]&63)|0x80
print(json.dumps(dict(image=str(a.image),offset=a.offset,format=a.format,uuid=str(uuid.UUID(bytes=bytes(digest))).upper(),finder_volume_id=volume_id.hex())))
