from pathlib import Path
import argparse,hashlib,json,subprocess,time
r=Path('/mnt/build/ravynOS');w=Path('/mnt/c/Users/Whoever/Documents/ravynOS')
p=argparse.ArgumentParser();p.add_argument('--archive-path',required=True);p.add_argument('--name',required=True);a=p.parse_args()
assert a.archive_path.startswith(('MontereyLab/System/','MontereyLab/usr/lib/','MontereyLab/usr/libexec/','MontereyLab/usr/sbin/')) and '..' not in a.archive_path.split('/')
assert a.name.isalnum() or all(x.isalnum() or x in '-_' for x in a.name)
disk=w/'vmware/monterey-actual-root-cachepath/monterey-root-monterey-loginwindow-user501-20261022-g.vmdk'
out=r/'build'/('monterey-'+a.name+'-analysis-20261023');out.mkdir(exist_ok=True)
dest=out/a.name;assert not dest.exists()
assert not Path('/sys/block/nbd14/pid').exists()
before=(disk.stat().st_size,disk.stat().st_mtime_ns)
def run(*args):return subprocess.run(list(map(str,args)),check=True,capture_output=True).stdout
run('qemu-nbd','--read-only','--connect=/dev/nbd14',disk)
try:
 for _ in range(100):
  if Path('/dev/nbd14p1').exists():break
  time.sleep(.1)
 assert Path('/sys/block/nbd14/ro').read_text().strip()=='1'
 data=run('7z','x','-so','/dev/nbd14p1',a.archive_path)
 assert 0<len(data)<50*1024*1024
 dest.write_bytes(data)
 assert before==(disk.stat().st_size,disk.stat().st_mtime_ns)
 report={'source_root':str(disk),'read_only':True,'archive_path':a.archive_path,'output':str(dest),'bytes':len(data),'sha256':hashlib.sha256(data).hexdigest()}
 for base in (r,w):(base/'logs'/('monterey-'+a.name+'-extraction-20261023.json')).write_text(json.dumps(report,indent=2)+'\n')
 print(json.dumps(report,indent=2))
finally:run('qemu-nbd','--disconnect','/dev/nbd14')
