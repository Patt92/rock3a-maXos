#!/usr/bin/env python3
"""Preserve the compiled window/trace candidate without changing a VM boot disk."""
from pathlib import Path
import hashlib,json,shutil,subprocess
root=Path('/mnt/build/ravynOS');kernel=root/'build/obj/Kernel/xnu/RELEASE_X86_64/kernel'
out=root/'logs/kernel-monterey-shared-window.bin'
if out.exists():raise SystemExit('refusing to overwrite the compiled candidate checkpoint')
console=(root/'logs/monterey-shared-window-build-console.log').read_text()
if 'Kernel all exit 0' not in console:raise SystemExit('successful build not captured')
data=kernel.read_bytes();needle=b'shared_region: syscall536 pid=%d files=%u mappings=%u'
if needle not in data:raise SystemExit('new diagnostics missing from compiled kernel')
nm=subprocess.check_output([str(root/'build/Toolchains/Default.xctoolchain/usr/bin/llvm-nm'),str(kernel)],text=True)
symbols=['_shared_region_map_and_slide_2_np','_vm_shared_region_map_file_batch','_vm_shared_region_slide_mapping_dynamic']
if not all(name in nm for name in symbols):raise SystemExit('required mapped-cache symbols missing')
shutil.copy2(kernel,out)
sha=lambda path:hashlib.sha256(path.read_bytes()).hexdigest()
source=json.loads((root/'logs/monterey-shared-window-source.json').read_text())
number=lambda value:int(value.removesuffix('ULL'),16)
windows={label:{'base':hex(number(values['SHARED_REGION_BASE_X86_64'])),'size':hex(number(values['SHARED_REGION_SIZE_X86_64'])),'end':hex(number(values['SHARED_REGION_BASE_X86_64'])+number(values['SHARED_REGION_SIZE_X86_64']))} for label,values in (('old',source['old']),('new',source['new']))}
report={'build_exit_code':0,'command':'python3 /mnt/build/ravynOS/tools/build-kernel.py all','kernel':str(out),'kernel_sha256':sha(out),'kernel_bytes':out.stat().st_size,'source_record':source,'symbols_verified':symbols,'new_diagnostics_present':True,'windows':windows,'runtime_tested':False,'limits':['No VM boot has used this candidate yet.','Matching reference constants changes the upper endpoint too; Catalina cache bounds/ASLR and backward boot require explicit regression.','Syscall chroot rejection remains intact; test Monterey as the actual root.']}
(root/'logs/monterey-shared-window-build.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps({key:report[key] for key in ('build_exit_code','kernel','kernel_sha256','kernel_bytes','windows','runtime_tested')},indent=2))
