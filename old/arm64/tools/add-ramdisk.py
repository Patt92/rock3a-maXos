from pathlib import Path
import shutil,subprocess
r=Path('/mnt/build/ravynOS');a=r/'arm64'
p=a/'tools/prepare-pi3-kernel.py';s=p.read_text().replace("p.add_argument('--name',required=True);", "p.add_argument('--name',required=True);p.add_argument('--ramdisk',type=Path);")
s=s.replace('args_pa=align(hi-base);dt_pa=args_pa+0x4000','''ramdisk_pa=align(hi-base)
ramdisk=a.ramdisk.read_bytes() if a.ramdisk else None
if ramdisk is not None:
 assert len(ramdisk)>0 and len(ramdisk)%0x4000==0
 assert ramdisk_pa+len(ramdisk)+0x10000<memsize
args_pa=ramdisk_pa+(len(ramdisk) if ramdisk is not None else 0);dt_pa=args_pa+0x4000''')
s=s.replace("cpu0=node('cpu0'", "if ramdisk is not None:mm['RAMDisk']=struct.pack('<QQ',ramdisk_pa,len(ramdisk))\ncpu0=node('cpu0'")
s=s.replace("args[108:108+len(cl)]=cl;", "cl+=b' rd=md0' if ramdisk is not None else b'';args[108:108+len(cl)]=cl;")
s=s.replace("m={'status':", "if ramdisk is not None:(out/'ramdisk.img').write_bytes(ramdisk)\nm={'status':")
s=s.replace("(out/'inputs.json').write_text", "if ramdisk is not None:m['ramdisk_pa']=ramdisk_pa;m['ramdisk_bytes']=len(ramdisk)\n(out/'inputs.json').write_text")
p.write_text(s)
p=a/'tools/run-pi3-probe.py';s=p.read_text().replace('child=subprocess.Popen(cmd',"if 'ramdisk_pa' in m:cmd+=['-device','loader,file='+str(out/'ramdisk.img')+',addr='+hex(m['ramdisk_pa'])+',force-raw=on']\nchild=subprocess.Popen(cmd");p.write_text(s)
p=r/'src/ravynos/Kernel/Extensions/hfs/core/hfs_iokit.cpp';before=a/'build/source-before/hfs_iokit-before-start-log.cpp';shutil.copy2(p,before);s=p.read_text();needle='\n\treturn true;\n}';assert s.count(needle)==1;s=s.replace(needle,'\n#ifdef RAVYN_HFS_BUILTIN\n\tkprintf("RAVYN ARM HFS: real filesystem registered and zones initialized\\n");\n#endif'+needle);p.write_text(s)
(a/'docs/arm-hfs-start-log.patch').write_text(subprocess.run(['diff','-u',str(before),str(p)],capture_output=True,text=True).stdout)
img=a/'images/empty-root.hfs';assert not img.exists()
with img.open('wb') as f:f.truncate(32*1024*1024)
subprocess.run([str(a/'src/hfsprogs/newfs_hfs.tproj/newfs_hfs'),'-v','RavynARMRoot',str(img)],check=True)