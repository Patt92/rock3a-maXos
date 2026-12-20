from pathlib import Path
import json,subprocess,socket,time
r=Path('/mnt/build/ravynOS/arm64');m=json.loads((r/'logs/arm-bigsur-launchd-15-cold-b.json').read_text());cmd=m['command'];cmd=list(cmd)
for opt in ['-d','-D','-qmp']:
 i=cmd.index(opt);del cmd[i:i+2]
cmd=[v.replace('images/arm-bigsur-launchd-15/','images/arm-launchd-noaslr-debug-01/').replace('logs/arm-bigsur-launchd-15-cold-b','logs/arm-launchd-parser-gdb-02') for v in cmd]
s=socket.socket();s.bind(('127.0.0.1',0));port=s.getsockname()[1];s.close();cmd+=['-S','-gdb','tcp:127.0.0.1:'+str(port)];g=r/'logs/arm-launchd-parser-gdb-02.gdb';g.write_text('''set architecture aarch64
set pagination off
set confirm off
target remote 127.0.0.1:PORT
python
class Ret(gdb.Breakpoint):
 def __init__(self, addr, n):
  super().__init__('*'+hex(addr), internal=True, temporary=True);self.n=n
 def stop(self):
  v=int(gdb.parse_and_eval('$x0'));gdb.write('PARSE_RETURN '+str(self.n)+' object='+hex(v)+'\\n')
  if v:
   try:gdb.write(str(gdb.execute('x/4gx '+hex(v),to_string=True)))
   except:pass
  return False
class Entry(gdb.Breakpoint):
 n=0
 def stop(self):
  self.n+=1;p=int(gdb.parse_and_eval('$x0'));sz=int(gdb.parse_and_eval('$x1'));lr=int(gdb.parse_and_eval('$x30'))&((1<<47)-1)
  gdb.write('PARSE_ENTRY '+str(self.n)+' size='+str(sz)+' lr='+hex(lr)+' data='+hex(p)+'\\n')
  try:gdb.write(gdb.execute('x/16bx '+hex(p),to_string=True))
  except:pass
  Ret(lr,self.n)
  return False
Entry('*0x180018c80',internal=True)
end
continue
'''.replace('PORT',str(port)))
child=subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
try:
 time.sleep(.2)
 try:v=subprocess.run(['/usr/sbin/gdb','-q','-nx','-batch','-x',str(g)],capture_output=True,text=True,timeout=22);out=v.stdout+v.stderr
 except subprocess.TimeoutExpired as e:out=(e.stdout or b'').decode()+(e.stderr or b'').decode()
 (r/'logs/arm-launchd-parser-gdb-02.txt').write_text(out);print(out[-8500:])
finally:
 child.terminate()
 try:child.wait(timeout=3)
 except subprocess.TimeoutExpired:child.kill();child.wait()