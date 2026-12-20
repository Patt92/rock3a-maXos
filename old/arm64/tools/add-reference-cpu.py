from pathlib import Path
r=Path('/mnt/build/ravynOS/arm64')
p=r/'tools/prepare-pi3-kernel.py';s=p.read_text();s=s.replace("p.add_argument('--ramdisk',type=Path);", "p.add_argument('--ramdisk',type=Path);p.add_argument('--reference-cpu',choices=['max']);")
s=s.replace("(out/'inputs.json').write_text", "if a.reference_cpu:\n assert pi5\n m['cpu_override']='max,sve=off,sme=off'\n m['cpu']='QEMU max reference CPU; NOT Cortex-A76 or Pi5 CPU acceptance'\n m['scope']='Same peripheral core model, extended CPU reference experiment only'\n(out/'inputs.json').write_text")
p.write_text(s)
p=r/'tools/run-pi3-probe.py';s=p.read_text().replace("if 'ramdisk_pa' in m:cmd+=", "if 'cpu_override' in m:cmd+=['-cpu',m['cpu_override']]\nif 'ramdisk_pa' in m:cmd+=");p.write_text(s)