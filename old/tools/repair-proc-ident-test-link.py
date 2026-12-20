from pathlib import Path
import shutil
r=Path("/mnt/build/ravynOS");p=r/"tools/test-proc-ident-backport.py"
shutil.copy2(r/"logs/monterey-proc-ident-host-tests.json",r/"logs/monterey-proc-ident-host-tests-attempt2.json")
t=p.read_text().replace('"cc","-std=c11"','"cc","-static-libasan","-std=c11"')
p.write_text(t)
