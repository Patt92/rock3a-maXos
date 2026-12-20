from pathlib import Path
import json,subprocess,socket,time
r=Path('/mnt/build/ravynOS/arm64');m=json.loads((r/'logs/arm-bigsur-launchd-15-cold-b.json').read_text());cmd=m['command'];cmd=list(cmd)
for opt in ['-d','-D','-qmp']:
 i=cmd.index(opt);del cmd[i:i+2]
cmd=[v.replace('images/arm-bigsur-launchd-15/','images/arm-launchd-noaslr-debug-01/').replace('logs/arm-bigsur-launchd-15-cold-b','logs/arm-launchd-activation-gdb-01') for v in cmd]
s=socket.socket();s.bind(('127.0.0.1',0));port=s.getsockname()[1];s.close();cmd+=['-S','-gdb','tcp:127.0.0.1:'+str(port)];g=r/'logs/arm-launchd-activation-gdb-01.gdb';g.write_text('''set architecture aarch64
set pagination off
set confirm off
target remote 127.0.0.1:PORT
hbreak *0x10001c51c
commands
silent
printf "ACTIVATE pc=%lx job=%lx reg=%lx\\n", $pc, $x19, $x8
x/s $x19+0x508\nx/wx $x19+0x3b8\nx/hx $x19+0x164\nx/gx $x19+0x4fd
continue
end
hbreak *0x10001c534
commands
silent
printf "DEMAND pc=%lx reason=%lx scratch=%lx\\n", $pc, $x0, $x8
continue
end
continue
'''.replace('PORT',str(port)))
child=subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
try:
 time.sleep(.2)
 try:v=subprocess.run(['/usr/sbin/gdb','-q','-nx','-batch','-x',str(g)],capture_output=True,text=True,timeout=22);out=v.stdout+v.stderr
 except subprocess.TimeoutExpired as e:out=(e.stdout or b'').decode()+(e.stderr or b'').decode()
 (r/'logs/arm-launchd-activation-gdb-01.txt').write_text(out);print(out[-8500:])
finally:
 child.terminate()
 try:child.wait(timeout=3)
 except subprocess.TimeoutExpired:child.kill();child.wait()