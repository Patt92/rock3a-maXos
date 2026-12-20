from pathlib import Path
import shutil
r=Path("/mnt/build/ravynOS");p=r/"tools/test-proc-ident-backport.py"
shutil.copy2(r/"logs/monterey-proc-ident-host-tests.json",r/"logs/monterey-proc-ident-host-tests-attempt1.json")
t=p.read_text().replace("import hashlib,json,re,subprocess","import hashlib,json,re,subprocess,os")
t=t.replace('p=subprocess.run([str(w/"test")],text=True,capture_output=True)','env=os.environ.copy();removed_preload=bool(env.pop("LD_PRELOAD",None))\np=subprocess.run([str(w/"test")],text=True,capture_output=True,env=env)')
t=t.replace('"reference_functions_byte_equal":True,','"reference_functions_byte_equal":True,"test_child_preload_removed_for_asan":removed_preload,')
p.write_text(t)
