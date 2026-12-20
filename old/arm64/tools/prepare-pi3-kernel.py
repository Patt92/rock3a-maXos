#!/usr/bin/env python3
"""Prepare real Mach-O kernel, Apple DT, boot_args and EL2-to-EL1 loader.
This creates input media; it does not claim kernel boot acceptance.
"""
import argparse,hashlib,json,struct,subprocess,os,shutil,uuid
from pathlib import Path
r=Path(__file__).resolve().parents[2]
p=argparse.ArgumentParser();p.add_argument('--name',required=True);p.add_argument('--ramdisk',type=Path);p.add_argument('--reference-cpu',choices=['max','neoverse-v1']);p.add_argument('--arm64e-reference',action='store_true');p.add_argument('--extra-boot-args',default='');p.add_argument('--framebuffer',action='store_true',help='Reserve a 1024x768x32bpp RAM framebuffer for QEMU ramfb');p.add_argument('--board',choices=['pi3','pi5-core'],default='pi3');p.add_argument('--kernel',type=Path,default=r/'arm64/build/xnu/DEVELOPMENT_ARM64_BCM2837/kernel.development.bcm2837');p.add_argument("--serial-mode",type=int,choices=[0,1,2,3],default=3,help="XNU serial input/output bitmask");p.add_argument('--recovery-data',type=Path);p.add_argument('--recovery-volumes',type=Path);p.add_argument('--platform-uuid',type=uuid.UUID);p.add_argument('--link-ramdisks',action='store_true',help='Share immutable image inputs within the ARM images directory')
p.add_argument('--emulated-pointer', action='store_true', help='Describe the QEMU-only PL050 mouse')
p.add_argument('--recovery-disk', action='store_true', help='Describe the paravirtual persistent recovery disk')
p.add_argument('--recovery-hardware', type=Path,
               help='Attach the optional writable Hardware volume in an explicit Recovery profile')
p.add_argument('--recovery-environment', action='store_true',
               help='Identify an explicit Recovery boot in the chosen device tree')
a=p.parse_args()
assert a.name.replace('-','').replace('_','').isalnum()
out=r/'arm64/images'/a.name;out.mkdir(exist_ok=False)
b=a.kernel.read_bytes();magic,cpu,sub,typ,ncmd,cmdsize,flags,res=struct.unpack_from('<8I',b)
assert (magic,cpu,typ)==(0xfeedfacf,0x100000c,2)
segs=[];pc=None;off=32
for _ in range(ncmd):
 cmd,size=struct.unpack_from('<II',b,off);assert size>=8 and off+size<=len(b)
 if cmd==0x19:
  name,va,vs,fo,fs=struct.unpack_from('<16sQQQQ',b,off+8)
  if vs:segs.append(dict(name=name.rstrip(b'\0').decode(),va=va,size=vs,fileoff=fo,filesize=fs))
 elif cmd==5:
  flavor,count=struct.unpack_from('<II',b,off+8);assert (flavor,count)==(6,68)
  pc=struct.unpack_from('<Q',b,off+272)[0]
 off+=size
assert pc is not None and any(s['va']<=pc<s['va']+s['size'] for s in segs)
pi5=a.board=='pi5-core'
if a.emulated_pointer and not (pi5 and a.framebuffer):
    p.error('--emulated-pointer requires the Pi 5-core graphics reference')
if a.recovery_disk and not pi5:
    p.error('--recovery-disk requires the Pi 5-core reference')
if a.recovery_environment and not (pi5 and a.ramdisk and a.recovery_data and a.recovery_volumes):
    p.error('--recovery-environment requires all three Pi 5 Recovery images')
if a.recovery_hardware and not a.recovery_environment:
    p.error('--recovery-hardware requires an explicit Recovery environment')
memsize=8*1024**3 if pi5 else 0x3b000000
assert not a.framebuffer or pi5, '--framebuffer is only supported by pi5-core'
fb_width,fb_height,fb_stride,fb_reserve=1024,768,4096,4*1024*1024
fb_base=memsize-fb_reserve if a.framebuffer else 0
managed_memsize=memsize-fb_reserve if a.framebuffer else memsize
base=0xfffffff000000000
lo=min(s['va'] for s in segs);hi=max(s['va']+s['size'] for s in segs)
assert hi-lo<128*1024*1024
flat=bytearray(hi-lo)
for s in segs:
 assert s['filesize']<=s['size'] and s['fileoff']+s['filesize']<=len(b)
 flat[s['va']-lo:s['va']-lo+s['filesize']]=b[s['fileoff']:s['fileoff']+s['filesize']]
align=lambda x:(x+0x3fff)&~0x3fff
ramdisk_pa=align(hi-base)
ramdisk=a.ramdisk.stat().st_size if a.ramdisk else None
if ramdisk is not None:
 assert ramdisk>0 and ramdisk%0x4000==0
 assert ramdisk_pa+ramdisk+0x10000<memsize
aux=[]
next_pa=ramdisk_pa+(ramdisk if ramdisk is not None else 0)
assert bool(a.recovery_data)==bool(a.recovery_volumes)
for tag,path in [("Data",a.recovery_data),("Volumes",a.recovery_volumes),("Hardware",a.recovery_hardware)]:
 if path:
  assert pi5 and ramdisk is not None
  size=path.stat().st_size
  assert size and size%0x4000==0 and size<2**32
  next_pa=align(next_pa)
  aux.append({"tag":tag,"filename":"ramdisk-"+tag+".img","pa":next_pa,"bytes":size,"source":path})
  next_pa+=size
assert next_pa+0x10000<managed_memsize
args_pa=next_pa;dt_pa=args_pa+0x4000
u32=lambda n:struct.pack('<I',n)
def node(name,props=None,children=()):
 props={'name':name.encode()+b'\0',**(props or {})};v=struct.pack('<II',len(props),len(children))
 for k,d in props.items():
  assert len(k)<32
  v+=k.encode().ljust(32,b'\0')+u32(len(d))+d+b'\0'*((-len(d))%4)
 return v+b''.join(children)
mm={('Kernel-'+s['name']):struct.pack('<QQ',s['va']-base,s['size']) for s in segs}
if ramdisk is not None:mm['RAMDisk']=struct.pack('<QQ',ramdisk_pa,ramdisk)
for disk in aux:mm['RAMDisk-'+disk['tag']]=struct.pack('<QQ',disk['pa'],disk['bytes'])
if a.framebuffer:mm['Framebuffer']=struct.pack('<QQ',fb_base,fb_reserve)
cpu0=node('cpu0',{'device_type':b'cpu\0','compatible':b'arm,cortex-a76\0' if pi5 else b'arm,cortex-a53\0','state':b'running\0','reg':u32(0),'cpu-id':u32(0),'cluster-id':u32(0),'clock-frequency':u32(2400000000 if pi5 else 1200000000),'bus-frequency':u32(250000000),'timebase-frequency':u32(54000000 if pi5 else 62500000)})
cpunodes=[cpu0]
if pi5:
 for i in range(1,4):
  cpunodes.append(node('cpu'+str(i),{'device_type':b'cpu\0','compatible':b'arm,cortex-a76\0','state':b'stopped\0','reg':u32(i<<8),'cpu-id':u32(i),'cluster-id':u32(0),'clock-frequency':u32(2400000000),'bus-frequency':u32(250000000),'timebase-frequency':u32(54000000)}))
platform_props={'ravyn,platform-uuid':a.platform_uuid.bytes} if a.platform_uuid else {}
chosen_props = {'debug-enabled': u32(1), 'firmware-version': b'ravynos-arm64-qemu-loader\0',
                'random-seed': os.urandom(64)}
if a.recovery_environment:
    chosen_props['osenvironment'] = b'recoveryos\0'
reference_devices = []
if a.emulated_pointer:
    reference_devices.append(node('ravyn-pl050-mouse', {
        'compatible': b'arm,pl050\0',
        'reg': struct.pack('<QQ', 0x10090d0000, 0x1000),
    }))
if a.recovery_disk:
    reference_devices.append(node('ravyn-recovery-disk', {
        'compatible': b'ravyn,recovery-disk\0',
        'reg': struct.pack('<QQ', 0x10090e0000, 0x20000),
    }))
dt=node('device-tree',{**platform_props,'model':b'Ravyn Pi5 core development\0' if pi5 else b'RavynQEMUARM64\0','compatible':b'ravyn,pi5-core\0' if pi5 else b'bcm2837\0','target-type':b'PI5CORE\0' if pi5 else b'BCM2837\0','#address-cells':u32(2),'#size-cells':u32(2)},[
 node('chosen', chosen_props, [node('memory-map', mm)]),
 node('cpus',{'#address-cells':u32(1),'#size-cells':u32(0)},cpunodes),
 node('arm-io',{'device_type':b'ravyn,pi5-core-io\0' if pi5 else b'bcm2837-io\0','ranges':struct.pack('<QQQ',0,0x1000000000 if pi5 else 0x3f000000,0x80000000 if pi5 else 0x1000000),'chip-revision':u32(1)},[node('uart10',{'compatible':b'arm,pl011\0','reg':struct.pack('<QQ',0x7d001000,0x1000)}),node('gic',{'compatible':b'arm,gic-400\0','reg':struct.pack('<QQQQ',0x7fff9000,0x1000,0x7fffa000,0x2000)})] if pi5 else [node('gpio',{'reg':struct.pack('<QQ',0x200000,0x1000)}),node('aux',{'reg':struct.pack('<QQ',0x215000,0x1000)})]),
 *reference_devices,
 node('defaults'),node('memory',{'device_type':b'memory\0','reg':struct.pack('<QQ',0,memsize)})])
assert len(dt)<=0x4000
args=bytearray(736);struct.pack_into('<HH',args,0,2,2);struct.pack_into('<QQQQ',args,8,base,0,managed_memsize,align(dt_pa+len(dt)));struct.pack_into('<Q',args,96,base+dt_pa);struct.pack_into('<I',args,104,len(dt));
if a.framebuffer:struct.pack_into('<6Q',args,40,fb_base,1,fb_stride,fb_width,fb_height,32)
cl=f"-v debug=0x14e serial={a.serial_mode} kprintf=1 cpus=1 keepsyms=1".encode("ascii");cl+=b' '+a.extra_boot_args.encode('ascii') if a.extra_boot_args else b''
if a.arm64e_reference:assert a.reference_cpu is not None
cl+=b' ravyn_arm64e=1 ravyn_user_fault=1' if a.arm64e_reference else b'';cl+=b' rd=md0' if ramdisk is not None else b'';assert len(cl)<608, "Command line exceeds boot_args capacity";args[108:108+len(cl)]=cl;struct.pack_into('<Q',args,728,memsize)
# Preserve reviewed handoff instructions, replacing only the two physical addresses.
template=(r/'arm64/images/first-kernel/handoff-near-kernel.S').read_text()
assert 'ldr x0, =0x7a3c000' in template and 'ldr x1, =0x728a488' in template
loader=template.replace('ldr x0, =0x7a3c000',f'ldr x0, ={hex(args_pa)}').replace('ldr x1, =0x728a488',f'ldr x1, ={hex(pc-base)}')
if pi5:
 loader=loader.replace('and x0, x0, #0xff','and x0, x0, #0xffffff')
 start=loader.index('    ldr x20, =0x3f215000');end=loader.index('    adr x21, message',start)
 loader=loader[:start]+'''    ldr x20, =0x107d001000
    mov w1, #0x70
    str w1, [x20, #0x2c]
    mov w1, #0x301
    str w1, [x20, #0x30]
'''+loader[end:]
 loader=loader.replace('ldr w1, [x20, #0x54]','ldr w1, [x20, #0x18]').replace('tbz w1, #5, wait_tx','tbnz w1, #5, wait_tx').replace('[x20, #0x40]','[x20]')
if a.reference_cpu:
 loader=loader.replace('    mov x1, #0x80000000','    mov x1, #0x80000000\n    orr x1, x1, #(3 << 40) /* HCR.API/APK: permit EL1 PAuth instructions and keys */')
(out/'kernel.arm64.macho').write_bytes(b);(out/'kernel-memory.bin').write_bytes(flat);(out/'boot-args.bin').write_bytes(args);(out/'device-tree.bin').write_bytes(dt);(out/'handoff.S').write_text(loader)
subprocess.run(['/usr/bin/clang','-target','aarch64-none-elf','-mcpu=cortex-a53','-c',str(out/'handoff.S'),'-o',str(out/'handoff.o')],check=True)
subprocess.run(['/usr/bin/ld.lld','--image-base=0','-Ttext=0x80000','-e','_start',str(out/'handoff.o'),'-o',str(out/'handoff.elf')],check=True)
subprocess.run(['/usr/bin/llvm-objcopy','-O','binary',str(out/'handoff.elf'),str(out/'handoff.img')],check=True)
def stage_ramdisk(source, destination):
 if a.link_ramdisks:
  source=source.resolve(strict=True)
  if not source.is_relative_to(r/'arm64/images'):
   p.error('--link-ramdisks requires a preserved source under arm64/images')
  os.link(source,destination)
 else:
  shutil.copyfile(source,destination)
if ramdisk is not None:stage_ramdisk(a.ramdisk,out/'ramdisk.img')
for disk in aux:stage_ramdisk(disk['source'],out/disk['filename'])
def digest(path):
 with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
m={'status':'prepared real kernel; not boot acceptance','machine':'ravyn-pi5-core' if pi5 else 'raspi3b','cpu':'cortex-a76' if pi5 else 'cortex-a53','ram_bytes':memsize,'darwin_managed_ram_bytes':managed_memsize,'kernel_sha256':hashlib.sha256(b).hexdigest(),'kernel_pa':lo-base,'entry_pa':pc-base,'boot_args_pa':args_pa,'dt_pa':dt_pa,'top_of_kernel_data':align(dt_pa+len(dt)),'segments':segs,'files':{f.name:digest(f) for f in out.iterdir() if f.is_file()}}
if ramdisk is not None:m['ramdisk_pa']=ramdisk_pa;m['ramdisk_bytes']=ramdisk
if a.emulated_pointer:m['emulated_pointer']='pl050'
if a.recovery_disk:m['recovery_disk']=True
if a.framebuffer:m['framebuffer']={'base':fb_base,'reserved_bytes':fb_reserve,'width':fb_width,'height':fb_height,'stride':fb_stride,'depth':32,'pixel_format':'x8r8g8b8'}
if a.platform_uuid:m['platform_uuid']=str(a.platform_uuid)
if aux:m['aux_ramdisks']=[{k:v for k,v in disk.items() if k!='source'} for disk in aux]
if a.recovery_environment:
    m['os_environment'] = 'recoveryos'
if a.reference_cpu:
 assert pi5
 m['cpu_override']='max,sve=off,sme=off' if a.reference_cpu=='max' else a.reference_cpu
 m['cpu']='QEMU '+a.reference_cpu+' reference CPU; NOT Cortex-A76 or Pi5 CPU acceptance'
 m['scope']='Same peripheral core model, extended CPU reference experiment only'
 m['arm64e_optin']=a.arm64e_reference
(out/'inputs.json').write_text(json.dumps(m,indent=2)+'\n');print(json.dumps(m,indent=2))