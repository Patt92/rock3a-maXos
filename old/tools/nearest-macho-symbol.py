#!/usr/bin/env python3
"""Find nearby linked Mach-O symbols for a raw kernel PC."""
import argparse,re,subprocess
p=argparse.ArgumentParser();p.add_argument('binary');p.add_argument('address',type=lambda x:int(x,0));a=p.parse_args()
nm='/mnt/build/ravynOS/build/Toolchains/Default.xctoolchain/usr/bin/llvm-nm'
out=subprocess.check_output([nm,'--numeric-sort',a.binary],text=True)
symbols=[]
for line in out.splitlines():
    m=re.match(r'^([0-9a-fA-F]+)\s+(\S)\s+(.*)$',line)
    if m:
        address=int(m[1],16)
        if address<=a.address:symbols.append((address,m[2],m[3]))
for address,kind,name in symbols[-12:]:print(f'0x{address:x} {kind} {name}')
print(f'offset_from_nearest=0x{a.address-symbols[-1][0]:x}' if symbols else 'no preceding symbol')
