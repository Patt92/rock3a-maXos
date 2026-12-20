#!/usr/bin/env python3
from pathlib import Path
import hashlib, json, plistlib, shutil, subprocess
root = Path('/mnt/build/ravynOS/arm64')
base = root / 'images/bigsur-launchd-task-access-02.hfs'
image = root / 'images/bigsur-launchd-kickstart-01.hfs'
assert base.is_file() and not image.exists()
work = root / 'build/bigsur-launchd-kickstart'
work.mkdir(parents=True, exist_ok=False)
plist_path = work / 'org.ravyn.arm64-kickstart.plist'
plist = {
  'Label': 'org.ravyn.arm64-kickstart',
  'ProgramArguments': ['/bin/sleep', '45'],
  'RunAtLoad': False,
  'StandardOutPath': '/dev/null',
  'StandardErrorPath': '/dev/null',
}
plist_path.write_bytes(plistlib.dumps(plist, fmt=plistlib.FMT_XML, sort_keys=True))
shutil.copyfile(base, image)
hfsplus = str(root / 'build/libdmg-hfsplus/hfs/hfsplus')
def hfs(*args):
  return subprocess.run([hfsplus, str(image), *args], check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True).stdout
hfs('add', str(plist_path), '/Library/LaunchDaemons/org.ravyn.arm64-kickstart.plist')
hfs('chmod', '644', '/Library/LaunchDaemons/org.ravyn.arm64-kickstart.plist')
readback = work / 'readback.plist'
hfs('extract', '/Library/LaunchDaemons/org.ravyn.arm64-kickstart.plist', str(readback))
assert plistlib.loads(readback.read_bytes()) == plist
sleep = work / 'sleep'
hfs('extract', '/bin/sleep', str(sleep))
meta = {
 'status': 'prepared isolated launchd kickstart probe root',
 'base_root': str(base),
 'base_root_sha256': hashlib.sha256(base.read_bytes()).hexdigest(),
 'root': str(image),
 'root_sha256': hashlib.sha256(image.read_bytes()).hexdigest(),
 'plist_path': '/Library/LaunchDaemons/org.ravyn.arm64-kickstart.plist',
 'plist_sha256': hashlib.sha256(readback.read_bytes()).hexdigest(),
 'plist_readback_matches': True,
 'sleep_binary_sha256': hashlib.sha256(sleep.read_bytes()).hexdigest(),
 'job': plist,
}
(root / 'logs/bigsur-launchd-kickstart-root-01.json').write_text(json.dumps(meta, indent=2) + '\n')
print(json.dumps(meta, indent=2))
