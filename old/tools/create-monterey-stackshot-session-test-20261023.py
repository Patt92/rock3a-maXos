#!/usr/bin/env python3
from pathlib import Path
import ast,shutil,subprocess
r=Path('/mnt/build/ravynOS'); w=Path('/mnt/c/Users/Whoever/Documents/ravynOS')
old='monterey-coredisplay-clean-state-20261023-i'
name='monterey-stackshot-session-20261023-j'
prep=(w/'tools'/('prepare-'+old+'.py')).read_text().replace("SOURCE_NAME = 'monterey-loginwindow-user501-20261022-g'", "SOURCE_NAME = '"+old+"'")
prep=prep.replace("VM_NAME = '"+old+"'", "VM_NAME = '"+name+"'").replace('VNC_PORT = 6003','VNC_PORT = 6004')
prep=prep.replace('ravynOS Monterey clean CoreDisplay history test','ravynOS Monterey native stackshot session trace')
a=prep.index("    'experiment': "); b=prep.index('\n}',a)
prep=prep[:a]+"    'experiment': 'Fresh COW child of I. Reset inherited CoreDisplay temporary history as in I, keep the same kernel/KEXTs, then collect native read-only stackshots of WindowServer and loginwindow. No account writes or shell framebuffer opens.'"+prep[b:]
observer=r'''#!/bin/sh
/bin/sleep 50
exec >/dev/console 2>&1
/bin/echo RAVYN_STACKSHOT_SESSION_BEGIN
/usr/bin/od -An -t u4 /tmp/.CoreDisplayIOFBOpenInfo
_probe() {
  _label="$1"; _pid="$2"
  /bin/echo "STACKSHOT_REQUEST label=${_label} pid=${_pid}"
  /System/Volumes/Data/cores/stackshot-read "$_pid" "/System/Volumes/Data/cores/stackshot-${_label}-j.kcdata" > "/private/tmp/stackshot-${_label}-j.log" 2>&1 &
  _child=$!; _ticks=0
  while /bin/kill -0 "$_child" 2>/dev/null && [ "$_ticks" -lt 30 ]; do /bin/sleep 1; _ticks=$((_ticks+1)); done
  if /bin/kill -0 "$_child" 2>/dev/null; then /bin/kill -KILL "$_child"; /bin/echo "STACKSHOT_TIMEOUT label=${_label}"; fi
  wait "$_child"; /bin/echo "STACKSHOT_EXIT label=${_label} code=$?"
  /bin/cat "/private/tmp/stackshot-${_label}-j.log"
}
_probe observer "$$"
ws=$(/bin/launchctl print system/com.apple.WindowServer | /usr/bin/awk '/^[[:space:]]*pid = / {print $3; exit}')
[ -z "$ws" ] || _probe WindowServer "$ws"
/bin/launchctl kickstart system/com.apple.loginwindow
/bin/echo LOGINWINDOW_KICKSTART_EXIT=$?
/bin/sleep 15
lw=$(/bin/launchctl print system/com.apple.loginwindow | /usr/bin/awk '/^[[:space:]]*pid = / {print $3; exit}')
[ -z "$lw" ] || _probe loginwindow "$lw"
/bin/echo --jobs--
/bin/launchctl print system/com.apple.WindowServer
/bin/launchctl print system/com.apple.loginwindow
/bin/echo --history--
/usr/bin/od -An -t u4 /tmp/.CoreDisplayIOFBOpenInfo
/bin/echo --console-users--
/usr/sbin/ioreg -r -d 1 -c IOResources -l
/bin/echo RAVYN_STACKSHOT_SESSION_END
'''
install=(w/'tools'/('install-'+old+'.py')).read_text()
a=install.index("observer=r'''"); b=install.index("'''",a+len("observer=r'''"))+3
install=install[:a]+"observer=r'''"+observer+"'''"+install[b:]
install=install.replace('CoreDisplayIOFBOpenInfo.before-clean-state-i','CoreDisplayIOFBOpenInfo.before-stackshot-j')
upload='''probe_path=Path(r'C:\\Users\\Whoever\\Documents\\ravynOS\\build\\stackshot-read-20261023')
probe_data=probe_path.read_bytes()
assert hashlib.sha256(probe_data).hexdigest()=='41d127dee8af3c55cc6187e94fb74cd7aa8fcf6e44e062d154a529c36900eff8'
probe_b64=base64.b64encode(probe_data).decode()
commands.append(': > /tmp/ravyn-stackshot.b64')
for i in range(0,len(probe_b64),350): commands.append("printf '%s' '"+probe_b64[i:i+350]+"' >> /tmp/ravyn-stackshot.b64")
commands.extend(['base64 -D /tmp/ravyn-stackshot.b64 > /System/Volumes/Data/cores/stackshot-read','chmod 755 /System/Volumes/Data/cores/stackshot-read','shasum -a 256 /System/Volumes/Data/cores/stackshot-read','sync'])
'''
install=install.replace('for c in commands: command(c,60)',upload+'for c in commands: command(c,60)')
install=install.replace("'RAVYN_COREDISPLAY_CLEAN'", "'RAVYN_STACKSHOT_SESSION','STACKSHOT','USERSTACK','THREAD tid','SHAREDCACHE'")
for prefix,text in (('prepare-',prep),('install-',install)):
    ast.parse(text)
    dest=w/'tools'/(prefix+name+'.py'); assert not dest.exists(),dest
    dest.write_text(text); shutil.copy2(dest,r/'tools'/dest.name)
subprocess.run(['python3',str(r/'tools'/('prepare-'+name+'.py'))],check=True)
