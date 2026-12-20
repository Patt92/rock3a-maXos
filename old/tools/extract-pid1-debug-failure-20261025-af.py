from pathlib import Path
import json,hashlib,subprocess,time
r=Path('/mnt/build/ravynOS');w=Path('/mnt/c/Users/Whoever/Documents/ravynOS');disk=w/'vmware/monterey-actual-root-cachepath/monterey-root-monterey-diskimages-setup-20261025-af.vmdk';dev='/dev/nbd14';assert not Path('/sys/block/nbd14/pid').exists()
def run(*args):
 p=subprocess.run(list(map(str,args)),capture_output=True)
 if p.returncode:raise RuntimeError(str(args)+'\n'+p.stderr.decode(errors='replace'))
 return p.stdout
before=(disk.stat().st_size,disk.stat().st_mtime_ns);run('qemu-nbd','--read-only','--connect='+dev,disk)
try:
 for _ in range(100):
  if Path(dev+'p1').exists():break
  time.sleep(.1)
 assert Path('/sys/block/nbd14/ro').read_text().strip()=='1'
 data=run('7z','x','-so',dev+'p1','MontereyLab/System/Volumes/Data/cores/launchd-spawn-watch-af.log')
 assert data and before==(disk.stat().st_size,disk.stat().st_mtime_ns)
 for base in (r,w):(base/'logs/launchd-spawn-watch-pid1-failure-20261025-af.log').write_bytes(data)
 print(data.decode(errors='replace')[-18000:])
finally:run('qemu-nbd','--disconnect',dev)
