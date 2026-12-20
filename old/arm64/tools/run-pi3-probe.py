#!/usr/bin/env python3
"""Bounded, isolated QEMU probe. Capturing a probe is not a Darwin boot pass."""
import argparse,json,subprocess,socket,time,re,hashlib
from pathlib import Path
r=Path(__file__).resolve().parents[2]
p=argparse.ArgumentParser();p.add_argument('--name',required=True);p.add_argument('--image-dir');p.add_argument('--input',default='near-kernel-inputs.json');p.add_argument('--handoff',default='handoff-near-kernel.img');p.add_argument('--boot-args',default='boot-args-near-kernel.bin');p.add_argument('--seconds',type=float,default=0.6);p.add_argument('--quiet-trace',action='store_true',help='Log guest errors without every exception, for longer userspace probes');p.add_argument('--qemu',type=Path,help='Alternate QEMU executable for isolated hardware experiments');p.add_argument('--vnc-display',type=int,help='Serve a local VNC display number and enable the reserved ARM framebuffer');p.add_argument('--screendump',type=Path,help='Write a QMP screenshot before stopping QEMU');a=p.parse_args();assert re.fullmatch('[a-zA-Z0-9_-]+',a.name)
logs=r/'arm64/logs';out=r/'arm64/images/first-kernel';out=Path(a.image_dir) if a.image_dir else out;m=json.loads((out/'inputs.json' if a.image_dir else logs/a.input).read_text());prefix=logs/a.name;report=prefix.with_suffix('.json');assert not report.exists();sock=logs/(a.name+'.qmp.sock');assert not sock.exists();trace=logs/(a.name+'-trace.log');uart=logs/(a.name+'-miniuart.raw');reg=logs/(a.name+'-registers.txt')
cmd=['qemu-system-aarch64','-machine','raspi3b','-m','1G','-smp','4','-accel','tcg','-display','none','-qmp','unix:'+str(sock)+',server=on,wait=off','-serial','file:'+str(logs/(a.name+'-pl011.raw')),'-serial','file:'+str(uart),'-no-reboot','-d','int,guest_errors','-D',str(trace),'-kernel',str(out/a.handoff)]
if m['machine']=='ravyn-pi5-core':
 cmd[0]=str(a.qemu if a.qemu else r/'arm64/build/qemu-pi5-core/qemu-system-aarch64')
 cmd[cmd.index('-machine')+1]='ravyn-pi5-core'
 cmd[cmd.index('-m')+1]='8G'
 si=cmd.index('-serial');del cmd[si:si+2]
 cmd+=['-nic','none']
 ki=cmd.index('-kernel');del cmd[ki:ki+2]
 cmd+=['-device','loader,file='+str(out/a.handoff)+',addr=0x80000,force-raw=on,cpu-num=0']
for file,addr in [('kernel-memory.bin',m['kernel_pa']),(a.boot_args,m['boot_args_pa']),('device-tree.bin',m['dt_pa'])]:cmd+=['-device','loader,file='+str(out/file)+',addr='+hex(addr)+',force-raw=on']
if a.vnc_display is not None:
 assert m.get('framebuffer'), '--vnc-display requires framebuffer-enabled input from prepare-pi3-kernel.py'
 di=cmd.index('-display');del cmd[di:di+2];cmd+=['-vnc',f'127.0.0.1:{a.vnc_display}'];cmd+=['-L',str(r/'arm64/tools/qemu-source/pc-bios')]
 fb=m['framebuffer']
 cmd+=['-device',f"ramfb,x-ravyn-base={hex(fb['base'])},x-ravyn-width={fb['width']},x-ravyn-height={fb['height']},x-ravyn-stride={fb['stride']}"]
if 'cpu_override' in m:cmd+=['-cpu',m['cpu_override']]
if 'ramdisk_pa' in m:cmd+=['-device','loader,file='+str(out/'ramdisk.img')+',addr='+hex(m['ramdisk_pa'])+',force-raw=on']
if a.quiet_trace:cmd[cmd.index('-d')+1]='guest_errors'
child=subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True);s=None;events=[];started=time.monotonic()
try:
 while not sock.exists() and child.poll() is None and time.monotonic()-started<15:time.sleep(.005)
 if child.poll() is not None:raise RuntimeError('QEMU exited before QMP')
 s=socket.socket(socket.AF_UNIX);s.settimeout(15)
 while True:
  try:s.connect(str(sock));break
  except (ConnectionRefusedError,FileNotFoundError):
   if child.poll() is not None or time.monotonic()-started>15:raise
   time.sleep(.005)
 f=s.makefile('rwb',buffering=0);banner=json.loads(f.readline())
 def execute(name,args=None):
  q={'execute':name}
  if args:q['arguments']=args
  f.write(json.dumps(q).encode()+b'\n')
  while True:
   d=json.loads(f.readline())
   if 'event' in d:events.append(d);continue
   if 'error' in d:raise RuntimeError(d)
   return d['return']
 execute('qmp_capabilities')
 end=time.monotonic()+a.seconds
 while time.monotonic()<end:
  if trace.exists() and trace.stat().st_size>1048576:break
  time.sleep(.005)
 if a.screendump:
  a.screendump.parent.mkdir(parents=True,exist_ok=True)
  if a.screendump.exists():raise FileExistsError(a.screendump)
  execute('screendump',{'filename':str(a.screendump)})
 execute('stop');cpus=execute('query-cpus-fast');cpu_properties=[]
 for c in cpus:
  row={'cpu_index':c['cpu-index']}
  for prop in ['mp-affinity','cntfrq']:
   try:row[prop]=execute('qom-get',{'path':c['qom-path'],'property':prop})
   except RuntimeError:row[prop]='unavailable'
  cpu_properties.append(row)
 regs=execute('human-monitor-command',{'command-line':'info registers'});reg.write_text(regs)
 state={}
 current=r/'arm64/build/xnu/DEVELOPMENT_ARM64_BCM2837/kernel.development.bcm2837'
 if current.exists() and hashlib.sha256(current.read_bytes()).hexdigest()==m['kernel_sha256']:
  nm=subprocess.check_output(['/usr/bin/llvm-nm','-n',str(current)+'.unstripped'],text=True)
  symbols={l.split()[-1]:int(l.split()[0],16) for l in nm.splitlines() if len(l.split())==3}
  for symbol in ['_mem_size','_gPhysSize','_max_mem','_page_size','_page_shift','_ravyn_gic_timer_irqs']:
   if symbol not in symbols:continue
   pa=symbols[symbol]-0xfffffff000000000
   state[symbol]=execute('human-monitor-command',{'command-line':('xp /1wx ' if symbol=='_page_shift' else 'xp /1gx ')+hex(pa)})
 tree=execute('human-monitor-command',{'command-line':'info mtree'})
 (logs/(a.name+'-memory-tree.txt')).write_text(tree)
 execute('quit')
finally:
 if s:s.close()
 if child.poll() is None:
  try:child.wait(timeout=3)
  except subprocess.TimeoutExpired:child.terminate()
 stdout,stderr=child.communicate(timeout=5);(logs/(a.name+'-host.txt')).write_text(stdout+stderr)
record={'status':'PROBE CAPTURED; inspect kernel evidence, not a boot acceptance','screendump':str(a.screendump) if a.screendump else None,'pid':child.pid,'qemu_exit':child.returncode,'cpu_properties':cpu_properties,'kernel_state':state,'command':cmd,'inputs':m,'elapsed_seconds':time.monotonic()-started,'trace_bytes':trace.stat().st_size if trace.exists() else 0,'events':events,'uart':uart.read_text(errors='replace') if uart.exists() else ''};report.write_text(json.dumps(record,indent=2)+'\n');print('UART:',record['uart'][:4000]);print(reg.read_text()[:2200]);print('trace bytes',record['trace_bytes'])
