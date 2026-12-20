from pathlib import Path
import subprocess,json
r=Path('/mnt/build/ravynOS/arm64');out=r/'build'
subprocess.run(['clang','-target','aarch64-none-elf','-mcpu=cortex-a76','-c',str(r/'tools/pi5-gic-control.S'),'-o',str(out/'pi5-gic-control.o')],check=True)
subprocess.run(['ld.lld','--image-base=0','-Ttext=0x80000','-e','_start',str(out/'pi5-gic-control.o'),'-o',str(out/'pi5-gic-control.elf')],check=True)
cmd=[str(r/'build/qemu-pi5-core/qemu-system-aarch64'),'-M','ravyn-pi5-core','-accel','tcg','-display','none','-monitor','none','-serial','stdio','-nic','none','-semihosting-config','enable=on,target=native','-device','loader,file='+str(out/'pi5-gic-control.elf')+',cpu-num=0']
try:
 v=subprocess.run(cmd,capture_output=True,text=True,timeout=5);report={'command':cmd,'exit':v.returncode,'stdout':v.stdout,'stderr':v.stderr}
except subprocess.TimeoutExpired as e:
 report={'command':cmd,'exit':'timeout','stdout':str(e.stdout),'stderr':str(e.stderr)}
(r/'logs/pi5-gic-control.json').write_text(json.dumps(report,indent=2));print(json.dumps(report,indent=2));assert report['exit']==0 and 'passed (not Darwin)' in report['stdout']