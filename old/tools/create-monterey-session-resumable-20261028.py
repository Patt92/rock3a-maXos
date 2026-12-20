from pathlib import Path
import argparse,ast,base64,json,plistlib,shutil,subprocess
r=Path('/mnt/build/ravynOS');w=Path('/mnt/c/Users/Whoever/Documents/ravynOS')
old='monterey-iosurface-session-20261023-k'
p=argparse.ArgumentParser()
p.add_argument('--name',default='monterey-iosurface302-session-20261023-l')
p.add_argument('--cache',default='kernelcache-monterey-iosurface302-kpis-mac-v80-20261023-fat')
p.add_argument('--vnc-port',type=int,default=6006)
p.add_argument('--background-probe',action='store_true')
p.add_argument('--no-avx',action='store_true')
p.add_argument('--boot-arg',action='append',default=[])
p.add_argument('--sse2-test',action='store_true')
p.add_argument('--windowserver-safe-mode',action='store_true')
p.add_argument('--parent-profile')
p.add_argument('--loader',default='monterey-root-paniclog-BOOTX64.EFI')
p.add_argument('--native-efi-nvram',action='store_true')
options=p.parse_args()
name=options.name
cache=r/'images'/options.cache
boot=r/'build/monterey-windowserver-loginwindow-sample-20261022-f.plist'
if options.boot_arg or options.native_efi_nvram:
 config=plistlib.loads(boot.read_bytes())
 if options.boot_arg:config['boot-args']+=' '+' '.join(options.boot_arg)
 if options.native_efi_nvram:config['native-efi-nvram']=1
 boot=r/'build'/(name+'-boot.plist')
 expected=plistlib.dumps(config)
 if boot.exists(): assert boot.read_bytes()==expected
 else: boot.write_bytes(expected)
assert Path(options.loader).name==options.loader and (r/'build'/options.loader).is_file()
subprocess.run(['python3',str(r/'tools/build-efi-image.py'),'--loader',str(r/'build'/options.loader),'--cache',str(cache),'--plist',str(boot),'--name','services-'+name],check=True)
prep=(w/'tools'/('prepare-'+old+'.py')).read_text().replace(old,name)
prep=prep.replace('VNC_PORT = 6005','VNC_PORT = '+str(options.vnc_port))
if options.parent_profile:
 assert all(c.isalnum() or c in '-_' for c in options.parent_profile)
 prep=prep.replace("SOURCE_NAME = 'monterey-stackshot-session-20261023-j'","SOURCE_NAME = '"+options.parent_profile+"'")
prep=prep.replace('ravynOS Monterey genuine IOSurface session test','ravynOS Monterey IOSurface 302.15 kernel backport')
a=prep.index("    'experiment': ");b=prep.index('\n}',a)
prep=prep[:a]+"    'experiment': 'Fresh COW of preserved J, native IOSurface 302.15 with eleven actual kernel providers, task-token MAC slot 99, and restored framebuffer close-work handshake. Test real surfaces and task tokens before/after multiuser startup.'"+prep[b:]
if options.no_avx:
 masks={
  'cpuid.1.ecx':{12,28,29},
  'cpuid.7.ebx':{5,16,17,21,26,27,28,30,31},
  'cpuid.7.ecx':{1,6,9,10,11,12,14},
  'cpuid.7.edx':{2,3,8,23}}
 values={key:':'.join(''.join('0' if bit in bits else '-' for bit in range(31-start,27-start,-1)) for start in range(0,32,4)) for key,bits in masks.items()}
 addition='\n# Standard VMware virtual-CPU masks: disable AVX-dependent ISA flags.\n'
 addition+='for cpu_key, cpu_value in '+repr(values)+'.items():\n'
 addition+='    assert not re.search(r\"(?m)^\"+re.escape(cpu_key)+r\" =\",text)\n'
 addition+='    text += cpu_key+\' = \"\'+cpu_value+\'\"\\n\'\n'
 prep=prep.replace("vmx.write_text(text, encoding='utf-8')",addition+"vmx.write_text(text, encoding='utf-8')")
 prep=prep.replace("'stock_vmware': True, 'unlocker_used': False,", "'stock_vmware': True, 'unlocker_used': False, 'cpu_masks': "+repr(values)+",")
install=(w/'tools'/('install-'+old+'.py')).read_text()
install=install.replace('def read_once(log=None):','def read_once(log=None):\n if log is None: log=a.log')
install=install.replace("start=len(captured); stream.write(s.encode('ascii')+b'\\r'); drain_prompt(start,timeout)",
 "start=len(captured); stream.write(s.encode('ascii')+b'\\r'); print('serial_command='+s[:100] if not s.startswith(\"printf '%s'\") else 'serial_upload_chunk',flush=True); drain_prompt(start,timeout)")
install=install.replace('CoreDisplayIOFBOpenInfo.before-iosurface-k','CoreDisplayIOFBOpenInfo.before-iosurface302-l')
install=install.replace('stackshot-WindowServer-k','stackshot-WindowServer-l').replace('stackshot-WindowServer-late-k','stackshot-WindowServer-late-l').replace('stackshot-loginwindow-k','stackshot-loginwindow-l')
install=install.replace("rb' code=([0-9]+)\\r?\\n',captured)","rb' code=([0-9]+)\\n',bytes(captured[-65536:]).replace(b'\\r',b''))")
assert "code=([0-9]+)\\r?\\n',captured" not in install
setup_begin='def command(s,timeout=45):'
setup_end="stream.write(b'\\x03'); drain_prompt(0,240)"
setup_helper='setup_sequence=0\ndef command(s,timeout=45):\n global setup_sequence\n setup_sequence+=1\n marker=\'RAVYN_SETUP_ACK_\'+str(setup_sequence)\n cmd=s+" ; _rv_status=$?; printf \'\\\\n"+marker+"=%d\\\\n\' \\"$_rv_status\\""\n stream.write(cmd.encode(\'ascii\')+b\'\\r\')\n print(\'serial_upload_chunk\' if s.startswith("printf \'%s\'") else \'serial_command=\'+s[:100],flush=True)\n end=time.monotonic()+timeout\n pattern=re.compile(rb\'(?:^|\\n)\'+marker.encode()+rb\'=([0-9]+)\\n\')\n while time.monotonic()<end:\n  read_once()\n  match=pattern.search(bytes(captured[-65536:]).replace(b\'\\r\',b\'\'))\n  if match:\n   status=int(match.group(1))\n   if status: print(\'serial_command_exit=\'+str(status),flush=True)\n   return status\n  time.sleep(.02)\n raise TimeoutError(\'setup acknowledgement missing: \'+marker+\' command=\'+s[:100])\n# Named pipes exist before EFI reaches the single-user shell. Wait for that\n# shell, including a prompt followed by asynchronous kernel logging.\nboot_deadline=time.monotonic()+240\nif a.log.exists() and b\' root# \' in a.log.read_bytes():\n stream.write(b\'\\x03\\r\')\nelse:\n while b\' root# \' not in bytes(captured[-65536:]).replace(b\'\\r\',b\'\'):\n  if time.monotonic()>boot_deadline: raise TimeoutError(\'single-user shell did not appear\')\n  read_once(); time.sleep(.02)\nstream.write(b\'\\x03\\r\')\ncommand(\'set +H; echo RAVYN_SETUP_CONNECTED\',240)'
a=install.index(setup_begin);b=install.index(setup_end,a)+len(setup_end)
install=install[:a]+setup_helper+install[b:]
extra=''
probes=[('iosurface-native-probe-20261023','iosurface-native-probe'),('task-identity-native-probe-20261023','task-identity-native-probe')]
if options.sse2_test: probes.insert(0,('sse2-fpu-native-probe-20261023','sse2-fpu-native-probe'))
for binary,dest in probes:
 data=base64.b64encode((w/'build'/binary).read_bytes()).decode()
 extra+="commands.append(': > /tmp/ravyn-"+dest+".b64')\n"
 for i in range(0,len(data),350):
  extra+="commands.append(\"printf '%s' '"+data[i:i+350]+"' >> /tmp/ravyn-"+dest+".b64\")\n"
 path='/System/Volumes/Data/cores/'+dest
 extra+="commands.extend(['base64 -D /tmp/ravyn-"+dest+".b64 > "+path+"','chmod 755 "+path+"','shasum -a 256 "+path+"'])\n"
 if not options.background_probe:
  extra+="commands.append(\"echo RAVYN_SINGLEUSER_"+dest+"; "+path+"; echo PROBE_EXIT=$?\")\n"
if options.background_probe:
 extra+="commands.append('/usr/sbin/ioreg -r -c IOSurfaceRoot -l')\n"
 extra+="commands.append('/usr/sbin/sysctl hw.optional.avx1_0 hw.optional.avx2_0 hw.optional.fma hw.optional.f16c')\n"
 if options.sse2_test: extra+="commands.append('/System/Volumes/Data/cores/sse2-fpu-native-probe; echo FPU_TEST_EXIT=$?')\n"
 extra+="commands.append('/System/Volumes/Data/cores/task-identity-native-probe; echo TASK_TEST_EXIT=$?')\n"
 extra+="commands.append('/System/Volumes/Data/cores/iosurface-native-probe > /System/Volumes/Data/cores/iosurface302-probe.out 2>&1 & echo SURFACE_PROBE_PID=$!')\n"
 extra+="commands.append('/bin/sleep 2; /bin/cat /System/Volumes/Data/cores/iosurface302-probe.out')\n"
if options.windowserver_safe_mode:
 extra+="commands.extend(["+repr('cp -p /System/Library/LaunchDaemons/com.apple.WindowServer.plist /System/Volumes/Data/cores/WindowServer.before-process-safe-mode.plist')+","+repr('plutil -insert ProgramArguments.2 -string -x /System/Library/LaunchDaemons/com.apple.WindowServer.plist')+","+repr('plutil -lint /System/Library/LaunchDaemons/com.apple.WindowServer.plist')+","+repr('plutil -extract ProgramArguments json -o - /System/Library/LaunchDaemons/com.apple.WindowServer.plist')+","+repr('/usr/sbin/sysctl kern.safeboot hw.optional.avx1_0 hw.optional.avx2_0')+",'sync'])\n"
install=install.replace('for c in commands: command(c,60)',extra+'for c in commands: command(c,60)')
for prefix,t in [('prepare-',prep),('install-',install)]:
 ast.parse(t);p=w/'tools'/(prefix+name+'.py');assert not p.exists();p.write_text(t);shutil.copy2(p,r/'tools'/p.name)
queue=w/'build'/(name+'-commands.json');assert not queue.exists()
queue.write_text(json.dumps([
 {'id':'surface302_multiuser','command':'/System/Volumes/Data/cores/iosurface-native-probe; /usr/sbin/ioreg -r -c IOSurfaceRoot -l'},
 {'id':'identity302_multiuser','command':'/System/Volumes/Data/cores/task-identity-native-probe'},
 {'id':'session302_status','command':'/bin/launchctl print system/com.apple.WindowServer; /bin/launchctl print system/com.apple.loginwindow; /usr/bin/od -An -t u4 /tmp/.CoreDisplayIOFBOpenInfo'}],indent=2)+'\n')
subprocess.run(['python3',str(r/'tools'/('prepare-'+name+'.py'))],check=True)
