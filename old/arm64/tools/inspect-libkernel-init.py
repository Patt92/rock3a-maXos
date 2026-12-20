exec(open('/mnt/build/ravynOS/arm64/tools/inspect-xpc-flags.py').read().split(' for va in [')[0]+'''
 for va,sz,name in [(0x180284870,0x110,'libkernel-init'),(0x18028a9c0,0x180,'libkernel-init-late')]:
  out=r/'build'/(name+'.bin');out.write_bytes(read(va,sz));import subprocess
  print(subprocess.check_output(['aarch64-linux-gnu-objdump','-D','-b','binary','-m','aarch64','--adjust-vma='+hex(va),str(out)],text=True))
''')