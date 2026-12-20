from pathlib import Path
import subprocess
r=Path('/mnt/build/ravynOS');a=r/'arm64'
p=r/'src/ravynos/Kernel/xnu/iokit/Kernel/IOPlatformExpert.cpp';s=p.read_text();start=s.index('#if defined(__arm64__) && defined(ARM64_BOARD_CONFIG_BCM2837)');head=s[:start];tail=s[start:]
block='''    unsigned int count = ml_get_cpu_count();
    if (!count) return false;
    ml_init_max_cpus(count);
    IOLog("RavynBCMPlatform: initialized %u discovered/capped CPUs\\n", count);
''';assert block in tail;tail=tail.replace(block,'')
n='''    registerService();
    return true;
}
#endif''';assert n in tail
tail=tail.replace(n,'''    registerService();
    unsigned int count = ml_get_cpu_count();
    if (!count) panic("RavynBCMPlatform: no discovered CPUs");
    kprintf("RavynBCMPlatform: finalized %u discovered/capped CPUs\\n", count);
    ml_init_max_cpus(count);
    return true;
}
#endif''').replace('IOLog(', 'kprintf(');p.write_text(head+tail)
p=a/'tools/prepare-pi3-kernel.py';s=p.read_text();n="dt=node('device-tree'";idx=s.index(n)
s=s[:idx]+'''cpunodes=[cpu0]
if pi5:
 for i in range(1,4):
  cpunodes.append(node('cpu'+str(i),{'device_type':b'cpu\\0','compatible':b'arm,cortex-a76\\0','state':b'stopped\\0','reg':u32(i<<8),'cpu-id':u32(i),'cluster-id':u32(0),'clock-frequency':u32(2400000000),'bus-frequency':u32(250000000),'timebase-frequency':u32(54000000)}))
'''+s[idx:];s=s.replace("'timebase-frequency':u32(62500000)","'timebase-frequency':u32(54000000 if pi5 else 62500000)").replace("'#size-cells':u32(0)},[cpu0])","'#size-cells':u32(0)},cpunodes)");p.write_text(s)
p=a/'tools/qemu-source/hw/arm/virt.c';s=p.read_text();n='        cpuobj = object_new(possible_cpus->cpus[n].type);';assert s.count(n)==1;s=s.replace(n,n+'''
        if (ravyn_pi5_core(vms))
            object_property_set_int(cpuobj, "cntfrq", 54000000, &error_fatal);
''');p.write_text(s)
# Update saved diffs to final code, including the CPU-discovery handoff.
for rel,old,out in [('iokit/Kernel/IOPlatformExpert.cpp','RavynBCMPlatform.cpp','RavynBCMPlatform.cpp.patch'),('pexpert/arm/pe_identify_machine.c','pi5-gic-early.c','pi5-gic-early.c.patch')]:
 d=subprocess.run(['diff','-u',str(a/'build/source-before'/old),str(r/'src/ravynos/Kernel/xnu'/rel)],capture_output=True,text=True);(a/'docs'/out).write_text(d.stdout)
(a/'docs/qemu-pi5-core.patch').write_text(subprocess.check_output(['git','-C',str(a/'tools/qemu-source'),'diff','--','hw/arm/virt.c'],text=True))
# Runner captures real CPU QOM properties and GIC timer IRQ count.
p=a/'tools/run-pi3-probe.py';s=p.read_text();n="execute('stop');regs=";assert n in s
s=s.replace(n,"execute('stop');cpus=execute('query-cpus-fast');cpu_properties=[]\n for c in cpus:\n  row={'cpu_index':c['cpu-index']}\n  for prop in ['mp-affinity','cntfrq']:\n   try:row[prop]=execute('qom-get',{'path':c['qom-path'],'property':prop})\n   except RuntimeError:row[prop]='unavailable'\n  cpu_properties.append(row)\n regs=")
s=s.replace("'qemu_exit':child.returncode,","'qemu_exit':child.returncode,'cpu_properties':cpu_properties,")
p.write_text(s)
print('Prepared final platform attachment handoff, four A76 nodes, 54MHz timer, and CPU evidence')