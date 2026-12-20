#!/usr/bin/env python3
"""Read a small virtual-address range from a vmss2core linear ELF core."""
import argparse,struct
p=argparse.ArgumentParser();p.add_argument('core');p.add_argument('address',type=lambda x:int(x,0));p.add_argument('length',type=lambda x:int(x,0));a=p.parse_args()
with open(a.core,'rb') as f:
    ident=f.read(64)
    if ident[:4]!=b'\x7fELF' or ident[4]!=2 or ident[5]!=1:raise SystemExit('Expected little-endian ELF64 core')
    phoff=struct.unpack_from('<Q',ident,32)[0];entsize,num=struct.unpack_from('<HH',ident,54)
    for i in range(num):
        f.seek(phoff+i*entsize);ph=struct.unpack('<IIQQQQQQ',f.read(56))
        if ph[0]==1 and ph[3]<=a.address and a.address+a.length<=ph[3]+ph[5]:
            f.seek(ph[2]+a.address-ph[3]);data=f.read(a.length)
            print(f'PT_LOAD vaddr=0x{ph[3]:x} paddr=0x{ph[4]:x} offset=0x{ph[2]:x}')
            print(data.hex())
            print(data.decode('utf-8','replace'))
            break
    else:raise SystemExit(f'Address 0x{a.address:x} range 0x{a.length:x} not present')
