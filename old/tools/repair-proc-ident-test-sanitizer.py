from pathlib import Path
r=Path("/mnt/build/ravynOS");p=r/"tools/test-proc-ident-backport.py"
t=p.read_text().replace('"cc","-static-libasan","-std=c11"','"cc","-std=c11"').replace("-fsanitize=address,undefined","-fsanitize=undefined")
t=t.replace('"test_child_preload_removed_for_asan":removed_preload,','"test_child_preload_removed":removed_preload,"sanitizer":"UBSan; ASan runtime order incompatible and static runtime absent",')
p.write_text(t)
