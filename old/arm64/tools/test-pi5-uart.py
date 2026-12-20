from pathlib import Path
import subprocess,json
r=Path('/mnt/build/ravynOS/arm64');out=r/'build';s=(r/'tools/uart-control.S').read_text().replace('mov x20, #0x09000000','ldr x20, =0x107d001000');(out/'pi5-uart-control.S').write_text(s)
subprocess.run(['clang','-target','aarch64-none-elf','-mcpu=cortex-a76','-c',str(out/'pi5-uart-control.S'),'-o',str(out/'pi5-uart-control.o')],check=True)
subprocess.run(['ld.lld','--image-base=0','-Ttext=0x80000','-e','_start',str(out/'pi5-uart-control.o'),'-o',str(out/'pi5-uart-control.elf')],check=True)
cmd=[str(r/'build/qemu-pi5-core/qemu-system-aarch64'),'-M','ravyn-pi5-core','-accel','tcg','-display','none','-monitor','none','-serial','stdio','-nic','none','-semihosting-config','enable=on,target=native','-device','loader,file='+str(out/'pi5-uart-control.elf')+',cpu-num=0']
v=subprocess.run(cmd,capture_output=True,text=True,timeout=10);(r/'logs/pi5-uart-control.json').write_text(json.dumps({'command':cmd,'exit':v.returncode,'stdout':v.stdout,'stderr':v.stderr},indent=2));print(v.stdout+v.stderr);print('exit',v.returncode);raise SystemExit(v.returncode)