#!/usr/bin/env python3
"""Verify FAT32 file extents and generate sector-exact Apple dd transfer commands."""
import argparse, hashlib, json, re, struct, subprocess
from pathlib import Path
p = argparse.ArgumentParser()
p.add_argument('--image', type=Path, required=True)
p.add_argument('--partition-sector', type=int, default=2048)
p.add_argument('--file', required=True, help='mtools path, e.g. ::/MONTEREY/tools/neoaa')
p.add_argument('--source', type=Path, required=True)
p.add_argument('--destination', required=True, help='absolute guest-chroot path')
p.add_argument('--device', default='/dev/rdisk3')
p.add_argument('--commands', type=Path, required=True)
p.add_argument('--manifest', type=Path, required=True)
a = p.parse_args()
for value in (a.destination, a.device):
    if not re.fullmatch(r'/[A-Za-z0-9_./-]+', value) or '..' in value.split('/'):
        p.error('guest paths must be absolute, simple paths without traversal')
size = a.source.stat().st_size
with a.image.open('rb') as f:
    f.seek(a.partition_sector * 512)
    bpb = f.read(512)
bps = struct.unpack_from('<H', bpb, 11)[0]
spc = bpb[13]
reserved = struct.unpack_from('<H', bpb, 14)[0]
fats = bpb[16]
fat_sectors = struct.unpack_from('<I', bpb, 36)[0]
if bps != 512 or not spc or not fat_sectors:
    raise SystemExit('expected a 512-byte-sector FAT32 volume')
data_sector = a.partition_sector + reserved + fats * fat_sectors
output = subprocess.check_output(['mshowfat','-i',f'{a.image}@@{a.partition_sector * 512}',a.file], text=True)
ranges = [(int(s), int(e or s)) for s,e in re.findall(r'<(\d+)(?:-(\d+))?>', output)]
if not ranges:
    raise SystemExit(f'cannot parse FAT allocation: {output!r}')
remaining = size
extents = []
with a.image.open('rb') as f:
    digest = hashlib.sha256()
    for first,last in ranges:
        capacity = (last-first+1)*spc*bps
        length = min(remaining,capacity)
        if length <= 0:
            raise SystemExit('unexpected extra allocated FAT extent')
        offset = (data_sector+(first-2)*spc)*bps
        extents.append({'offset':offset,'bytes':length,'clusters':[first,last]})
        f.seek(offset)
        left = length
        while left:
            block=f.read(min(left,8*1024*1024))
            if not block: raise SystemExit('short raw image read')
            digest.update(block)
            left-=len(block)
        remaining-=length
if remaining: raise SystemExit('FAT extents do not cover file')
with a.source.open('rb') as f: expected=hashlib.file_digest(f,'sha256').hexdigest()
if digest.hexdigest()!=expected: raise SystemExit('raw FAT contents differ from source')
commands=[]
first_write=True
for extent in extents:
    offset=extent['offset']; length=extent['bytes']
    blocks,tail=divmod(length,512)
    if blocks:
        prefix=f'chroot /Volumes /bin/dd if={a.device} bs=512 skip={offset//512} count={blocks}'
        if first_write: prefix+=f' of={a.destination}'
        else: prefix+=f' >> /Volumes{a.destination}'
        commands.append(prefix); first_write=False
    if tail:
        tail_device=a.device.replace('/dev/rdisk','/dev/disk')
        prefix=f'chroot /Volumes /bin/dd if={tail_device} bs=1 skip={offset+blocks*512} count={tail}'
        if first_write: prefix+=f' of={a.destination}'
        else: prefix+=f' >> /Volumes{a.destination}'
        commands.append(prefix); first_write=False
commands.append(f'chroot /Volumes /sbin/md5 {a.destination}')
a.commands.write_text(json.dumps(commands,indent=2)+'\n')
with a.source.open('rb') as f: md5=hashlib.file_digest(f,'md5').hexdigest()
manifest={'source':str(a.source),'image':str(a.image),'fat_path':a.file,'bytes':size,'sha256':expected,'md5':md5,'extents':extents,'commands':commands,'raw_contents_match_source':True}
a.manifest.write_text(json.dumps(manifest,indent=2)+'\n')
print(json.dumps(manifest,indent=2))
