from pathlib import Path
import subprocess,json
r=Path('/mnt/build/ravynOS/arm64');out=r/'build/pauth-control';out.mkdir(exist_ok=True)
s=(r/'tools/uart-control.S').read_text().replace('mov x20, #0x09000000','ldr x20, =0x107d001000')
start=s.index('3:  mrs x22, CurrentEL');end=s.index('    mov x0, #0x20',start)
s=s[:start]+'''3:  mrs x23, ID_AA64ISAR1_EL1
    mov x24, #60
    adr x25, hex_digits
5:  lsr x26, x23, x24
    and x26, x26, #15
    ldrb w22, [x25, x26]
6:  ldr w3, [x20, #0x18]
    tbnz w3, #5, 6b
    str w22, [x20]
    subs x24, x24, #4
    b.ge 5b
    mov w22, #10
    str w22, [x20]
'''+s[end:]
s=s.replace('RAVYN ARM64 VM UART CONTROL (not Darwin) EL=','RAVYN CPU CONTROL (not Darwin) ID_AA64ISAR1=');s+='\nhex_digits: .ascii "0123456789abcdef"\n'
(out/'control.S').write_text(s)
subprocess.run(['clang','-target','aarch64-none-elf','-mcpu=cortex-a76','-c',str(out/'control.S'),'-o',str(out/'control.o')],check=True)
subprocess.run(['ld.lld','--image-base=0','-Ttext=0x80000','-e','_start',str(out/'control.o'),'-o',str(out/'control.elf')],check=True)
rows=[]
for cpu in ['cortex-a76','max']:
 cmd=[str(r/'build/qemu-pi5-core/qemu-system-aarch64'),'-M','ravyn-pi5-core','-cpu',cpu,'-accel','tcg','-display','none','-monitor','none','-serial','stdio','-nic','none','-semihosting-config','enable=on,target=native','-device','loader,file='+str(out/'control.elf')+',cpu-num=0']
 v=subprocess.run(cmd,capture_output=True,text=True,timeout=10);row={'cpu':cpu,'command':cmd,'exit':v.returncode,'stdout':v.stdout,'stderr':v.stderr};rows.append(row);print(json.dumps(row))
(r/'logs/pauth-cpu-control.json').write_text(json.dumps(rows,indent=2))