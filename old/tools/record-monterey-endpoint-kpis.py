#!/usr/bin/env python3
"""Record focused incremental patch and verify both patch and recipe in scratch."""
from pathlib import Path
import difflib,hashlib,json,shutil,subprocess
r=Path('/mnt/build/ravynOS');src=r/'src/ravynos/Kernel/xnu';info=json.loads((r/'logs/monterey-endpoint-kpis-source.json').read_text());snap=Path(info['snapshot']);patch=[]
for rel,item in info['files'].items():
    before=(snap/rel).read_bytes();after=(src/rel).read_bytes();assert hashlib.sha256(before).hexdigest()==item['before_sha256'];item['after_sha256']=hashlib.sha256(after).hexdigest()
    patch.extend(difflib.unified_diff(before.decode().splitlines(True),after.decode().splitlines(True),'a/Kernel/xnu/'+rel,'b/Kernel/xnu/'+rel))
p=r/'patches/monterey-endpoint-kpis.patch';p.write_text(''.join(patch));info['patch']=str(p);info['patch_sha256']=hashlib.sha256(p.read_bytes()).hexdigest();(r/'logs/monterey-endpoint-kpis-source.json').write_text(json.dumps(info,indent=2)+'\n')
base=r/'build/monterey-endpoint-kpis-replay-final';base.mkdir(exist_ok=False);patch_tree=base/'patch-tree';patch_tree.mkdir()
for rel in info['files']:
    out=patch_tree/'Kernel/xnu'/rel;out.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(snap/rel,out)
check=subprocess.run(['git','apply','--check',str(p)],cwd=patch_tree,capture_output=True,text=True)
assert check.returncode==0,check.stderr
applied=subprocess.run(['git','apply',str(p)],cwd=patch_tree,capture_output=True,text=True);assert applied.returncode==0,applied.stderr
patch_match=all((patch_tree/'Kernel/xnu'/rel).read_bytes()==(src/rel).read_bytes() for rel in info['files']);assert patch_match
recipe_root=base/'recipe-tree'
for directory in ['build','logs','patches','src/ravynos/Kernel/xnu']:(recipe_root/directory).mkdir(parents=True,exist_ok=True)
for rel in info['files']:
    out=recipe_root/'src/ravynos/Kernel/xnu'/rel;out.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(snap/rel,out)
recipe=(r/'tools/prepare-monterey-endpoint-kpis.py').read_text();needle="ROOT=Path('/mnt/build/ravynOS'); SRC=ROOT/'src/ravynos/Kernel/xnu'";assert recipe.count(needle)==1
recipe=recipe.replace(needle,'ROOT=Path('+repr(str(recipe_root))+ "); SRC=ROOT/'src/ravynos/Kernel/xnu'")
run=subprocess.run(['python3','-c',recipe],capture_output=True,text=True);assert run.returncode==0,run.stderr
recipe_match=all((recipe_root/'src/ravynos/Kernel/xnu'/rel).read_bytes()==(src/rel).read_bytes() for rel in info['files']);assert recipe_match
whitespace=subprocess.run(['git','-C',str(r/'src/ravynos'),'diff','--check'],capture_output=True,text=True);assert whitespace.returncode==0,whitespace.stdout+whitespace.stderr
for name in ['prepare-monterey-endpoint-kpis.py','check-monterey-endpoint-kpis-syntax.py','test-monterey-endpoint-kpis-host.py','record-monterey-endpoint-kpis.py']:
    path=r/'tools'/name
    if path.exists():compile(path.read_text(),str(path),'exec')
expected=['_IOMallocPageableZero','_OSObject_typed_operator_delete','_OSObject_typed_operator_new','_fp_get_pipe_id','_kalloc_data','_kalloc_type_impl','_kfree_data','_kfree_type_impl','_proc_fdlist','_proc_parent_audit_token','_proc_starttime'];counts={}
for symbol in expected:
    counts[symbol]=sum(line.split(':')[0]==symbol for e in ['Private','IOKit','Libkern'] for line in (src/('config/'+e+'.exports')).read_text().splitlines())
assert all(v==1 for v in counts.values()),counts
report={'passed':True,'patch':str(p),'patch_sha256':info['patch_sha256'],'patch_apply_check_exit':check.returncode,'patch_replay_byte_identical':patch_match,'recipe_replay_byte_identical':recipe_match,'file_count':len(info['files']),'exports':counts,'git_diff_check_exit':whitespace.returncode,'scratch':str(base),'source_report':'logs/monterey-endpoint-kpis-source.json','host_report':'logs/monterey-endpoint-kpis-host.json','syntax_report':'logs/monterey-endpoint-kpis-syntax.json','no_kernel_build_or_VM_operations':True}
(r/'logs/monterey-endpoint-kpis-validation.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2))
