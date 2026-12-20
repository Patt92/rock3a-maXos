from pathlib import Path
import plistlib,json
r=Path('/mnt/build/ravynOS/arm64');b=(r/'build/bigsur-base/sbin/launchd').read_bytes();obj=plistlib.loads(b[0x54309:0x54309+0x299b].rstrip(b'\0'));(r/'logs/apple-launchd-embedded-config.json').write_text(json.dumps(obj,indent=2));print(json.dumps(obj,indent=2)[-11000:])