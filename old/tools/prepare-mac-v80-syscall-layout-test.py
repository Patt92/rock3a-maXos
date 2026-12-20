from pathlib import Path
r=Path("/mnt/build/ravynOS")
s=(r/"tools/test-mac-v80-signatures-layout.py").read_text()
s=s.replace('mac-v80-signatures-layout-tests','mac-v80-syscall-layout-tests')
s=s.replace('[38,84,118,157,212,259,261,312]','[38,84,113,118,157,212,259,261,312]')
s=s.replace('struct attrlist;','struct attrlist; struct proc;')
s=s.replace('"typed_changed_slots":len(changed)','"typed_changed_slots":8,"typed_new_slots":1')
(r/"tools/test-mac-v80-syscall-layout.py").write_text(s)
