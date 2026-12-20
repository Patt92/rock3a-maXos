from pathlib import Path
import os,shutil,subprocess
r=Path("/mnt/build/ravynOS");kernel=r/"logs/kernel-monterey-mac-v80-operations-v2.bin"
shutil.copy2(r/"build/obj/Kernel/xnu/RELEASE_X86_64/kernel",kernel)
shutil.copy2(r/"logs/kernel-all.log",r/"logs/kernel-monterey-mac-v80-operations-v2-all.log")
shutil.copy2(r/"logs/kernel-all-command.txt",r/"logs/kernel-monterey-mac-v80-operations-v2-all-command.txt")
p=r/"logs/source-kernel-symbols.txt";shutil.copy2(p,r/"logs/source-kernel-symbols-before-mac-v80-operations-v2.txt")
env=os.environ.copy();env["LD_LIBRARY_PATH"]=str(r/"build/host/lib")+":"+str(r/"build/Toolchains/Default.xctoolchain/usr/lib")
with p.open("w") as f:subprocess.run([str(r/"build/Toolchains/Default.xctoolchain/usr/bin/nm"),"-g",str(kernel)],stdout=f,env=env,check=True)
