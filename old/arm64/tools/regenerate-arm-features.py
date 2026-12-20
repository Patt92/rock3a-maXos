from pathlib import Path
import re,json
r=Path('/mnt/build/ravynOS');a=r/'arm64';obj=(a/'build/xnu').resolve();backup=a/'build/config-feature-backup';backup.mkdir(exist_ok=True);records=[]
for meta in list(obj.rglob('meta_features.h')):
 for name in re.findall(r'#include\s+[<"]([^>"]+)[>"]',meta.read_text()):
  assert '/' not in name and name.endswith('.h'),name
  p=meta.parent/name
  if p.exists():
   assert p.resolve().is_relative_to(obj)
   dst=backup/p.relative_to(obj);dst.parent.mkdir(parents=True,exist_ok=True);dst.write_bytes(p.read_bytes());records.append(str(p));p.unlink()
 dst=backup/meta.relative_to(obj);dst.parent.mkdir(parents=True,exist_ok=True);dst.write_bytes(meta.read_bytes());meta.unlink()
(a/'logs/audit-feature-clean-regeneration.json').write_text(json.dumps(records,indent=2));(r/'src/ravynos/Kernel/xnu/config/MASTER.arm64.bcm2837').touch();print('Cleaned generated feature metadata in ARM object tree:',len(records))