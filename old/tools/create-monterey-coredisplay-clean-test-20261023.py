#!/usr/bin/env python3
"""Prepare a one-variable CoreDisplay history reset experiment on a fresh COW."""
from pathlib import Path
import ast
import shutil
import subprocess

root = Path('/mnt/build/ravynOS')
win = Path('/mnt/c/Users/Whoever/Documents/ravynOS')
old = 'monterey-loginwindow-dslocal-user501-20261022-h'
name = 'monterey-coredisplay-clean-state-20261023-i'
prep = (win / 'tools' / ('prepare-' + old + '.py')).read_text()
prep = prep.replace(old, name).replace('VNC_PORT = 6002', 'VNC_PORT = 6003')
prep = prep.replace('ravynOS Monterey UID 501 dslocal creation test', 'ravynOS Monterey clean CoreDisplay history test')
start = prep.index("    'experiment': ")
end = prep.index('\n}', start)
prep = prep[:start] + "    'experiment': 'Fresh COW child of G. Preserve and remove only the inherited CoreDisplay temporary history file before normal startup. Observe the genuine WindowServer with unchanged kernel, KEXTs and userspace; then kickstart loginwindow. No account mutations or shell framebuffer opens.'" + prep[end:]
observer = r'''#!/bin/sh
/bin/sleep 60
exec >/dev/console 2>&1
/bin/echo RAVYN_COREDISPLAY_CLEAN_BEGIN
/bin/echo --framebuffer-history--
/usr/bin/od -An -t u4 /tmp/.CoreDisplayIOFBOpenInfo
/bin/echo --windowserver-job--
/bin/launchctl print system/com.apple.WindowServer
/bin/echo --processes--
/bin/ps -axo uid,pid,ppid,state,comm | /usr/bin/grep -E 'WindowServer|loginwindow|logind|opendirectoryd|Finder|Dock'
/bin/echo --framebuffer-registry--
/usr/sbin/ioreg -r -c IOFramebufferUserClient -l
/usr/sbin/ioreg -r -c IODisplayConnect -l
/usr/sbin/ioreg -r -c AppleDisplay -l
/usr/sbin/ioreg -r -d 1 -c IOResources -l
/bin/echo --loginwindow-kickstart--
/bin/launchctl kickstart system/com.apple.loginwindow
/bin/echo LOGINWINDOW_KICKSTART_EXIT=$?
/bin/sleep 45
/bin/echo --history-after-loginwindow--
/usr/bin/od -An -t u4 /tmp/.CoreDisplayIOFBOpenInfo
/bin/launchctl print system/com.apple.WindowServer
/bin/launchctl print system/com.apple.loginwindow
/bin/ps -axo uid,pid,ppid,state,comm | /usr/bin/grep -E 'WindowServer|loginwindow|logind|opendirectoryd|Finder|Dock'
/bin/echo RAVYN_COREDISPLAY_CLEAN_END
'''
install = (win / 'tools' / ('install-' + old + '.py')).read_text()
a = install.index("observer=r'''")
b = install.index("'''", a + len("observer=r'''")) + 3
install = install[:a] + "observer=r'''" + observer + "'''" + install[b:]
install = install.replace("command('mount -uw /');", "command('mount -uw /'); command('ls -ld /tmp /private/tmp /System/Volumes/Data/private/tmp'); command('od -An -t u4 /tmp/.CoreDisplayIOFBOpenInfo'); command('if test -f /tmp/.CoreDisplayIOFBOpenInfo; then mv /tmp/.CoreDisplayIOFBOpenInfo /System/Volumes/Data/cores/CoreDisplayIOFBOpenInfo.before-clean-state-i; fi'); command('test ! -e /tmp/.CoreDisplayIOFBOpenInfo');")
install = install.replace("('RAVYN_DSCL_USER501_TEST','DSCL_','CREATEHOMEDIR','KICKSTART_EXIT'", "('RAVYN_COREDISPLAY_CLEAN','LOGINWINDOW_KICKSTART_EXIT','RAVYN-ABRT-STACK','RAVYN-EXIT'")
for prefix, text in (('prepare-', prep), ('install-', install)):
    ast.parse(text)
    dest = win / 'tools' / (prefix + name + '.py')
    assert not dest.exists(), dest
    dest.write_text(text)
    shutil.copy2(dest, root / 'tools' / dest.name)
subprocess.run(['python3', str(root / 'tools' / ('prepare-' + name + '.py'))], check=True)
