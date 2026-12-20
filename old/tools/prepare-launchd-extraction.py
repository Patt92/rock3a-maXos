from pathlib import Path
r=Path('/mnt/build/ravynOS')
s=(r/'tools/extract-monterey-sandbox-driver.py').read_text()
s=s.replace("payload.030","payload.031").replace("System/Library/Extensions/Sandbox.kext/Contents/MacOS/Sandbox","sbin/launchd").replace("build/monterey-sandbox-analysis/Sandbox-monterey-fat","build/monterey-userspace-abort-analysis/launchd").replace("monterey-sandbox-driver-extraction.json","monterey-launchd-extraction.json")
(r/'tools/extract-monterey-launchd.py').write_text(s)
