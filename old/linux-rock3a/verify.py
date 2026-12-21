#!/usr/bin/env python3
"""Check a local unmounted diagnostic .img without touching physical storage."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import subprocess as sp
import tempfile
import zlib


def require(ok, label):
    if not ok:
        raise ValueError(label)


def run(*args):
    return sp.check_output(args)


def image_payload(blob, kind):
    magic, hcrc, _, size, _, _, dcrc, osid, arch, itype, comp = struct.unpack_from('>7I4B', blob)
    require((magic,osid,arch,itype,comp)==(0x27051956,5,*kind), 'uImage type')
    require(zlib.crc32(blob[:4]+bytes(4)+blob[8:64])==hcrc, 'uImage header CRC')
    payload = blob[64:]
    require(size==len(payload) and zlib.crc32(payload)==dcrc, 'uImage data CRC')
    return payload


def verify(img, source):
    require(img.is_file() and source.is_file(), 'only ordinary files')
    run('sfdisk','--verify',img)
    pt = json.loads(run('sfdisk','--json',img))['partitiontable']
    require(pt['label']=='gpt' and pt['sectorsize']==512 and len(pt['partitions'])==2, 'GPT layout')
    boot, root = pt['partitions']
    require((boot['start'],boot['size'],root['start'])==(32768,524288,557056), 'Armbian offsets')
    require(boot['type'].upper()=='EBD0A0A2-B9E5-4433-87C0-68B6B72699C7' and
            root['type'].upper()=='0FC63DAF-8483-4772-8E79-3D69D8477DE4','GPT types')
    with source.open('rb') as original, img.open('rb') as final:
        original.seek(34*512); final.seek(34*512)
        n = (32768-34)*512
        require(original.read(n)==final.read(n),'prepartition Rockchip region changed')
    with tempfile.TemporaryDirectory() as td:
        fat, ext = (Path(td)/p for p in ('boot','root'))
        for entry,dst in ((boot,fat),(root,ext)):
            with img.open('rb') as src, dst.open('xb') as f:
                src.seek(entry['start']*512)
                remaining = entry['size']*512
                while remaining:
                    data=src.read(min(remaining,4<<20)); require(data,'short disk image')
                    f.write(data); remaining-=len(data)
        run('fsck.fat','-n',fat); run('e2fsck','-fn',ext)
        def read(name):
            return run('mtype','-i',fat,'::/'+name)
        def cat(path):
            return run('debugfs','-R','cat '+path,ext)
        for line in read('SHA256.TXT').decode().splitlines():
            sha,name=line.split('  ')
            require(hashlib.sha256(read(name)).hexdigest()==sha,name)
        cmd=read('boot.cmd'); u=image_payload(read('boot.scr'),(2,6,0))
        require(u==struct.pack('>II',len(cmd),0)+cmd,'legacy script component')
        image_payload(read('uInitrd'),(22,3,1))
        require(read('Image')[56:60]==b'ARMd','Image header')
        require(read('Image')==cat('/boot/vmlinuz-6.18.65-current-rockchip64'),'original kernel')
        dt=read('dtb/rockchip/rk3568-rock-3a.dtb')
        require(dt==cat('/boot/dtb-6.18.65-current-rockchip64/rockchip/rk3568-rock-3a.dtb'),'kernel DTB')
        for part, location in ((ext,cmd),(fat,cat('/usr/local/sbin/r3-record'))):
            uuid=run('blkid','-p','-s','UUID','-o','value',part).strip()
            require(uuid and uuid in location,'UUID mismatch')
        require(read('R3ID.TXT').strip() in cat('/usr/local/sbin/r3-record'),'log target token')
        print('Verified GPT, boot region, FAT32/ext4, boot.scr, initrd CRC, kernel, board DTB and UUIDs')


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('image',type=Path); ap.add_argument('original',type=Path)
    args=ap.parse_args(); verify(args.image,args.original)
