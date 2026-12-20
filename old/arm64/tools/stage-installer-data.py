#!/usr/bin/env python3
"""Stage pointer-probe, click-helper, sha256.pl, and LaunchAgent into installer Data image."""
import subprocess
import plistlib
from pathlib import Path

ROOT = Path('/mnt/build/ravynOS')
ARM = ROOT / 'arm64'
DATA_IMG = ARM / 'images/arm-recovery-installer-data-01/ramdisk-Data.img'
STAGING = ARM / 'build/recovery-installer-stage'
STAGING.mkdir(parents=True, exist_ok=True)

helper = STAGING / 'ravyn-click-helper.sh'
helper.write_text(
    '#!/bin/sh\n'
    'if [ -f /tmp/click_coords.txt ]; then\n'
    '    read x y < /tmp/click_coords.txt\n'
    '    /System/Volumes/Data/ravyn-pointer-probe click "$x" "$y" > /tmp/click_result.txt 2>&1\n'
    'else\n'
    '    /System/Volumes/Data/ravyn-pointer-probe click 512 635 > /tmp/click_result.txt 2>&1\n'
    'fi\n'
)

job = {
    'Label': 'org.ravynlab.pointer-click',
    'LimitLoadToSessionType': ['Aqua'],
    'ProcessType': 'Interactive',
    'ProgramArguments': ['/bin/sh', '/System/Volumes/Data/ravyn-click-helper.sh'],
    'RunAtLoad': False,
    'StandardOutPath': '/tmp/click_stdout.txt',
    'StandardErrorPath': '/tmp/click_stderr.txt',
}
plist = STAGING / 'org.ravynlab.pointer-click.plist'
plist.write_bytes(plistlib.dumps(job, fmt=plistlib.FMT_BINARY))

probe_bin = ARM / 'build/recovery-pointer-87/ravyn-pointer-probe'
sha256_pl = ARM / 'tools/sha256.pl'
assert probe_bin.exists(), f"Probe binary {probe_bin} missing"
assert sha256_pl.exists(), f"sha256 script {sha256_pl} missing"

table = STAGING / 'import.tsv'
table.write_text(
    f'f\t100755\t0\t0\t0\t0\t/ravyn-pointer-probe\t{probe_bin.name}\t\n'
    f'f\t100755\t0\t0\t0\t0\t/ravyn-click-helper.sh\t{helper.name}\t\n'
    f'f\t100755\t0\t0\t0\t0\t/sha256.pl\t{sha256_pl.name}\t\n'
    f'f\t100644\t0\t0\t0\t0\t/Library/LaunchAgents/org.ravynlab.pointer-click.plist\t{plist.name}\t\n'
)

# Copy files to staging dir so import-hfs can find them by basename
subprocess.run(['cp', str(probe_bin), str(STAGING / probe_bin.name)], check=True)
subprocess.run(['cp', str(sha256_pl), str(STAGING / sha256_pl.name)], check=True)

import_bin = ARM / 'build/recovery-hfs-data-02/import-hfs'
subprocess.run([str(import_bin), str(DATA_IMG), str(STAGING), str(table)], check=True)
print("Staging complete!")
