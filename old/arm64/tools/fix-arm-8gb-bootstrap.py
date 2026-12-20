from pathlib import Path
import shutil,subprocess
r=Path('/mnt/build/ravynOS');x=r/'src/ravynos/Kernel/xnu'
def update(rel,fn,slug):
 p=x/rel;old=r/'arm64/build/source-before'/slug;assert not old.exists();shutil.copy2(p,old);p.write_text(fn(p.read_text()));d=subprocess.run(['diff','-u',str(old),str(p)],capture_output=True,text=True);(r/'arm64/docs'/(slug+'.patch')).write_text(d.stdout)
def pmap(s):
 n='#define BOOTSTRAP_TABLE_SIZE (ARM_PGBYTES * 8)';assert s.count(n)==1
 return s.replace(n,'''/* An 8 GiB / 4 KiB target needs more than the original 2 GiB allowance:
 * two roots plus two L2 tables per GiB, with room for the physmap slide. */
#if defined(ARM64_BOARD_CONFIG_BCM2837)
#define BOOTSTRAP_TABLE_SIZE (ARM_PGBYTES * 32)
#else
#define BOOTSTRAP_TABLE_SIZE (ARM_PGBYTES * 8)
#endif''')
update('osfmk/arm/pmap.h',pmap,'arm-8gb-bootstrap-reserve.h')
def check(s):
 n='if (pages_used > BOOTSTRAP_TABLE_SIZE)';assert s.count(n)==1
 return s.replace(n,'if (pages_used > BOOTSTRAP_TABLE_SIZE / ARM_PGBYTES)')
update('osfmk/arm64/arm_vm_init.c',check,'arm-bootstrap-size-units.c')
def timer(s):
 n='#if defined(BCM2837)\n\t// Setup timer interrupt routing';assert s.count(n)==1
 s=s.replace(n,'''#if defined(BCM2837)
    /* The shared bring-up configuration also supports the A76/GICv2 VM.
     * Only the A53 BCM2837 has the local timer router at 0x40000040. */
    mrs x2, MIDR_EL1
    ubfx x2, x2, #4, #12
    cmp x2, #0xd03
    b.ne Lskip_bcm2837_timer_route
\t// Setup timer interrupt routing''')
 n='\tstr\t\tw1, [x0]\n\tisb\t\tsy\n#endif';assert s.count(n)==1
 return s.replace(n,'\tstr\t\tw1, [x0]\n\tisb\t\tsy\nLskip_bcm2837_timer_route:\n#endif')
update('osfmk/arm64/start.s',timer,'arm-platform-timer-router.s')
# Debugger probes must not grow unbounded repeated-exception logs.
for name in ['debug-first-panic.py','snapshot-kernel.py']:
 p=r/'arm64/tools'/name;s=p.read_text();n="cmd=m['command'];";s=s.replace(n,n+"cmd=list(cmd);di=cmd.index('-d');del cmd[di:di+2];di=cmd.index('-D');del cmd[di:di+2];");p.write_text(s)
p=r/'arm64/logs/pi5-core-panic-01-trace.log'
if p.exists():
 n=p.stat().st_size
 with p.open('rb') as f:head=f.read(65536)
 p.with_suffix('.head.log').write_bytes(head);p.unlink();print('Kept first 64KiB of repetitive debugger trace; removed',n,'bytes')
print('Increased real bootstrap mapping reservation and fixed assertion units')