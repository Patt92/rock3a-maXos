#!/usr/bin/env python3
from pathlib import Path
import ast,base64,json,plistlib,shutil,subprocess
r=Path('/mnt/build/ravynOS'); w=Path('/mnt/c/Users/Whoever/Documents/ravynOS')
old='monterey-stackshot-session-20261023-j'
name='monterey-iosurface-session-20261023-k'
cache=r/'images/kernelcache-monterey-iosurface-20261023-fat'
boot=r/'build/monterey-windowserver-loginwindow-sample-20261022-f.plist'
assert '-s' in plistlib.loads(boot.read_bytes())['boot-args'].split()
subprocess.run(['python3',str(r/'tools/build-efi-image.py'),'--loader',str(r/'build/monterey-root-paniclog-BOOTX64.EFI'),'--cache',str(cache),'--plist',str(boot),'--name','services-'+name],check=True)
prep=(w/'tools'/('prepare-'+old+'.py')).read_text()
prep=prep.replace("SOURCE_NAME = 'monterey-coredisplay-clean-state-20261023-i'", "SOURCE_NAME = '"+old+"'")
prep=prep.replace("VM_NAME = '"+old+"'", "VM_NAME = '"+name+"'").replace('VNC_PORT = 6004','VNC_PORT = 6005')
prep=prep.replace("SERVICES_SOURCE = SOURCE_VM / f'services-{SOURCE_NAME}.vmdk'", "SERVICES_SOURCE = ROOT / 'images/services-"+name+".vmdk'")
prep=prep.replace('ravynOS Monterey native stackshot session trace','ravynOS Monterey genuine IOSurface session test')
a=prep.index("    'experiment': "); b=prep.index('\n}',a)
prep=prep[:a]+"    'experiment': 'Fresh COW of J with the genuine Darwin-19 IOSurface 269.11 driver added to the same kernel/profile. Clear inherited CoreDisplay temporary history, observe IOSurfaceRoot and native WindowServer/loginwindow stacks, and provide a local root serial diagnostic shell in this disposable VM.'"+prep[b:]
install=(w/'tools'/('install-'+old+'.py')).read_text()
a=install.index("observer=r'''"); b=install.index("'''",a+len("observer=r'''"))+3
observer=r'''#!/bin/sh
/bin/sleep 50
exec >/dev/console 2>&1
/bin/echo RAVYN_IOSURFACE_SESSION_BEGIN
/usr/sbin/ioreg -r -c IOSurfaceRoot -l
/usr/sbin/ioreg -r -c IOSurfaceRootUserClient -l
/usr/bin/od -An -t u4 /tmp/.CoreDisplayIOFBOpenInfo
ws=$(/bin/launchctl print system/com.apple.WindowServer | /usr/bin/awk '/^[[:space:]]*pid = / {print $3; exit}')
[ -z "$ws" ] || /System/Volumes/Data/cores/stackshot-read "$ws" /System/Volumes/Data/cores/stackshot-WindowServer-k.kcdata
/bin/launchctl kickstart system/com.apple.loginwindow
/bin/echo LOGINWINDOW_KICKSTART_EXIT=$?
/bin/sleep 30
ws=$(/bin/launchctl print system/com.apple.WindowServer | /usr/bin/awk '/^[[:space:]]*pid = / {print $3; exit}')
[ -z "$ws" ] || /System/Volumes/Data/cores/stackshot-read "$ws" /System/Volumes/Data/cores/stackshot-WindowServer-late-k.kcdata
lw=$(/bin/launchctl print system/com.apple.loginwindow | /usr/bin/awk '/^[[:space:]]*pid = / {print $3; exit}')
[ -z "$lw" ] || /System/Volumes/Data/cores/stackshot-read "$lw" /System/Volumes/Data/cores/stackshot-loginwindow-k.kcdata
/bin/launchctl print system/com.apple.WindowServer
/bin/launchctl print system/com.apple.loginwindow
/bin/launchctl print system/com.ravynos.lab.serial-shell
/usr/sbin/ioreg -r -d 1 -c IOResources -l
/bin/echo RAVYN_IOSURFACE_SESSION_END
'''
install=install[:a]+"observer=r'''"+observer+"'''"+install[b:]
install=install.replace('CoreDisplayIOFBOpenInfo.before-stackshot-j','CoreDisplayIOFBOpenInfo.before-iosurface-k')
serial=plistlib.dumps({'Label':'com.ravynos.lab.serial-shell','ProgramArguments':['/bin/sh','-c',"/bin/stty -echo; export PS1='RAVYN_SERIAL_ROOT# '; /bin/echo RAVYN_SERIAL_ROOT_READY; exec /bin/sh -i"], 'RunAtLoad':True,'UserName':'root','StandardInPath':'/dev/console','StandardOutPath':'/dev/console','StandardErrorPath':'/dev/console','ProcessType':'Interactive'})
serial64=base64.b64encode(serial).decode()
extra="commands.append(': > /tmp/ravyn-serial-shell.b64')\n"
for i in range(0,len(serial64),350):
    extra+="commands.append(\"printf '%s' '"+serial64[i:i+350]+"' >> /tmp/ravyn-serial-shell.b64\")\n"
extra+="commands.extend(['base64 -D /tmp/ravyn-serial-shell.b64 > /System/Volumes/Data/Library/LaunchDaemons/com.ravynos.lab.serial-shell.plist','chmod 644 /System/Volumes/Data/Library/LaunchDaemons/com.ravynos.lab.serial-shell.plist','plutil -lint /System/Volumes/Data/Library/LaunchDaemons/com.ravynos.lab.serial-shell.plist','sync'])\n"
install=install.replace('for c in commands: command(c,60)',extra+'for c in commands: command(c,60)')
install=install.replace('import argparse, base64, ctypes, hashlib, msvcrt, re, time','import argparse, base64, ctypes, hashlib, msvcrt, re, time, json, shlex')
install=install.replace('a=p.parse_args()',"p.add_argument('--queue',required=True,type=Path)\na=p.parse_args()")
a=install.index('end=time.monotonic()+a.capture_seconds')
b=install.index('stream.close();',a)
loop=r'''a.log.write_bytes(captured)
end=time.monotonic()+a.capture_seconds
sent=set(); active=None; announced=False
while time.monotonic()<end:
 read_once(a.log)
 if not announced and b'RAVYN_SERIAL_ROOT_READY' in captured:
  announced=True; print('serial_shell_ready',flush=True)
 if active and re.search(rb'\nRAVYN_CMD_END:'+active.encode()+rb' code=([0-9]+)\r?\n',captured):
  print('command_completed='+active,flush=True); active=None
 if announced and active is None:
  try: queue=json.loads(a.queue.read_text())
  except (FileNotFoundError,json.JSONDecodeError): queue=[]
  for item in queue:
   key=item['id']
   assert re.fullmatch('[a-zA-Z0-9_-]{1,64}',key)
   if key in sent: continue
   command_text="printf '\nRAVYN_CMD_BEGIN:"+key+"\n'; /bin/sh -c "+shlex.quote(item['command'])+"; _ravyn_rc=$?; printf '\nRAVYN_CMD_END:"+key+" code=%s\n' \"$_ravyn_rc\""
   stream.write(command_text.encode()+b'\r'); sent.add(key); active=key
   print('command_sent='+key,flush=True); break
 time.sleep(.02)
'''
install=install[:a]+loop+install[b:]
install=install.replace("'RAVYN_STACKSHOT_SESSION'","'RAVYN_IOSURFACE_SESSION','IOSurfaceRoot','RAVYN_SERIAL_ROOT'")
for prefix,text in (('prepare-',prep),('install-',install)):
    ast.parse(text)
    dest=w/'tools'/(prefix+name+'.py'); assert not dest.exists(),dest
    dest.write_text(text); shutil.copy2(dest,r/'tools'/dest.name)
queue=w/'build'/(name+'-commands.json')
assert not queue.exists()
queue.write_text(json.dumps([{'id':'serial_warmup','command':'id; /usr/bin/sw_vers; /usr/sbin/ioreg -r -c IOSurfaceRoot -l'}],indent=2)+'\n')
subprocess.run(['python3',str(r/'tools'/('prepare-'+name+'.py'))],check=True)
