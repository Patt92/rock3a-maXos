#!/usr/bin/env python3
"""Build Linux host HFS tools in the ARM workspace; no system install."""
from pathlib import Path
import subprocess
r=Path(__file__).resolve().parents[2]/'arm64';p=r/'src/hfsprogs'
with (r/'logs/hfsprogs-build.log').open('w') as log:
 if not (p/'Makefile.lnx').exists():
  for line in (p/'debian/patches/series').read_text().splitlines():
   if not line or line.startswith('#'):continue
   with (p/'debian/patches'/line).open() as patch:subprocess.run(['patch','-p1'],cwd=p,stdin=patch,stdout=log,stderr=subprocess.STDOUT,check=True)
 src=p/'newfs_hfs.tproj/makehfs.c';data=src.read_bytes();src.write_bytes(data.replace(b'#include <sys/sysctl.h>\n',b''))
 subprocess.run(['make','-C',str(p/'newfs_hfs.tproj'),'-f','Makefile.lnx','CC=clang','CFLAGS=-O2 -Wno-implicit-function-declaration -DDEBUG_BUILD=0 -D_FILE_OFFSET_BITS=64 -DLINUX=1 -DBSD=1 -I'+str(p/'include')],stdout=log,stderr=subprocess.STDOUT,check=True)
with (r/'logs/libdmg-hfsplus-build.log').open('w') as log:
 subprocess.run(['cmake','-S',str(r/'src/libdmg-hfsplus'),'-B',str(r/'build/libdmg-hfsplus'),'-DCMAKE_POLICY_VERSION_MINIMUM=3.5'],stdout=log,stderr=subprocess.STDOUT,check=True)
 subprocess.run(['cmake','--build',str(r/'build/libdmg-hfsplus'),'--target','hfsplus','-j4'],stdout=log,stderr=subprocess.STDOUT,check=True)
print('Built host HFS formatter and image writer')