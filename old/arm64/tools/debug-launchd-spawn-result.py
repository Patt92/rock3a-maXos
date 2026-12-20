from pathlib import Path
import json,subprocess,socket,time
r=Path('/mnt/build/ravynOS/arm64');m=json.loads((r/'logs/arm-bigsur-launchd-15-cold-b.json').read_text());cmd=m['command'];cmd=list(cmd)
for opt in ['-d','-D','-qmp']:
 i=cmd.index(opt);del cmd[i:i+2]
cmd=[v.replace('images/arm-bigsur-launchd-15/','images/arm-launchd-noaslr-debug-01/').replace('logs/arm-bigsur-launchd-15-cold-b','logs/arm-launchd-spawn-result-gdb-01') for v in cmd]
s=socket.socket();s.bind(('127.0.0.1',0));port=s.getsockname()[1];s.close();cmd+=['-S','-gdb','tcp:127.0.0.1:'+str(port)];g=r/'logs/arm-launchd-spawn-result-gdb-01.gdb';g.write_text('''set architecture aarch64
set pagination off
set confirm off
target remote 127.0.0.1:PORT
python
class Check(gdb.Breakpoint):
 def stop(self):
  j=int(gdb.parse_and_eval('$x19'))
  try:
   mem=gdb.selected_inferior().read_memory
   label=bytes(mem(j+0x508,80)).split(bytes([0]))[0].decode()
   if not label.startswith(('com.apple.','org.ravyn.')):return False
   def n(off,size):return int.from_bytes(bytes(mem(j+off,size)),'little')
   gdb.write('JOB '+label+' pc='+str(gdb.parse_and_eval('$pc'))+' pid='+str(n(0x3b8,4))+' state='+hex(n(0x164,2))+' flags='+hex(n(0x4fd,8))+' result='+str(gdb.parse_and_eval('$x0'))+chr(10))
  except:pass
  return False
Check('*0x100018100',type=gdb.BP_HARDWARE_BREAKPOINT,internal=True)
Check('*0x100018124',type=gdb.BP_HARDWARE_BREAKPOINT,internal=True)
end
continue
'''.replace('PORT',str(port)))
child=subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
try:
 time.sleep(.2)
 try:v=subprocess.run(['/usr/sbin/gdb','-q','-nx','-batch','-x',str(g)],capture_output=True,text=True,timeout=22);out=v.stdout+v.stderr
 except subprocess.TimeoutExpired as e:out=(e.stdout or b'').decode()+(e.stderr or b'').decode()
 (r/'logs/arm-launchd-spawn-result-gdb-01.txt').write_text(out);print(out[-8500:])
finally:
 child.terminate()
 try:child.wait(timeout=3)
 except subprocess.TimeoutExpired:child.kill();child.wait()