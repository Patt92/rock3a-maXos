#!/usr/bin/env python3
"""Print the x86-64 vCPU register note from a vmss2core linear ELF core."""
import argparse,mmap,struct
p=argparse.ArgumentParser();p.add_argument('core');a=p.parse_args()
names=('r15','r14','r13','r12','rbp','rbx','r11','r10','r9','r8','rax','rcx','rdx','rsi','rdi','orig_rax','rip','cs','eflags','rsp','ss','fs_base','gs_base','ds','es','fs','gs')
with open(a.core,'rb') as f, mmap.mmap(f.fileno(),0,access=mmap.ACCESS_READ) as m:
    phoff=struct.unpack_from('<Q',m,32)[0];entsize,num=struct.unpack_from('<HH',m,54)
    for i in range(num):
        ph=struct.unpack_from('<IIQQQQQQ',m,phoff+i*entsize)
        if ph[0]!=4:continue
        off,size=ph[2],ph[5];end=off+size
        while off+12<=end:
            ns,ds,typ=struct.unpack_from('<III',m,off);off+=12
            noff=off;doff=(off+ns+3)&~3;off=(doff+ds+3)&~3
            if m[noff:noff+ns].rstrip(b'\0')==b'CORE' and typ==1:
                regs=struct.unpack_from('<27Q',m,doff+112)
                print('\n'.join(f'{n}=0x{v:016x}' for n,v in zip(names,regs)))
                print(f'prstatus_size={ds}')
                raise SystemExit(0)
raise SystemExit('No CORE/NT_PRSTATUS register note found')
