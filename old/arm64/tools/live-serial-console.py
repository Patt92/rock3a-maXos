from pathlib import Path
import json,subprocess,select,time,sys,os
r=Path('/mnt/build/ravynOS/arm64');p=r/'images/arm-interactive-function-auth-01';m=json.loads((p/'inputs.json').read_text());name=sys.argv[1] if len(sys.argv)>1 else 'arm-live-console-20261029-a';log=r/'logs'/name
cmd=[str(r/'build/qemu-pi5-core/qemu-system-aarch64'),'-machine','ravyn-pi5-core','-cpu',m['cpu_override'],'-m','8G','-smp','4','-accel','tcg','-display','none','-nic','none','-serial','stdio','-monitor','none','-no-reboot']
for n,addr,cpu in [('handoff.img',0x80000,True),('kernel-memory.bin',m['kernel_pa'],False),('boot-args.bin',m['boot_args_pa'],False),('device-tree.bin',m['dt_pa'],False),('ramdisk.img',m['ramdisk_pa'],False)]:cmd+=['-device','loader,file='+str(p/n)+',addr='+hex(addr)+',force-raw=on'+(',cpu-num=0' if cpu else '')]
print('LIVE QEMU SERIAL | Darwin ARM64 / Apple Big Sur Bash | neoverse-v1 reference (not Pi5 hardware)',flush=True)
child=subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.STDOUT);start=time.monotonic();data=bytearray();sent=False
(log.with_suffix('.json')).write_text(json.dumps({'command':cmd,'pid':child.pid,'profile':str(p),'status':'live serial capture'},indent=2))
try:
 with (r/'logs'/(name+'-serial.raw')).open('xb') as f:
  while time.monotonic()-start<(float(sys.argv[2]) if len(sys.argv)>2 else 180):
   if select.select([child.stdout],[],[],.1)[0]:
    b=os.read(child.stdout.fileno(),65536)
    if not b:break
    data.extend(b);f.write(b);f.flush();sys.stdout.buffer.write(b);sys.stdout.buffer.flush()
   if not sent and b'RAVYN-PROMPT> ' in data:
    c='printf "\\nGENUINE APPLE BASH %s | PID=%s\\n" "$BASH_VERSION" "$$"; printf "Arithmetic: 9 * 7 = %s\\n" "$((9*7))"; /bin/echo "External Apple echo: RUNNING"; /bin/ls /bin; printf "\\nInteractive guest ready on live PL011 serial.\\n"\n'
    child.stdin.write(c.encode());child.stdin.flush();sent=True
finally:
 child.terminate()
 try:child.wait(timeout=3)
 except subprocess.TimeoutExpired:child.kill();child.wait()
 print('\nBounded capture ended; this QEMU instance stopped.',flush=True)