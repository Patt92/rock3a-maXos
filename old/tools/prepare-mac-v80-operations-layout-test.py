from pathlib import Path
r=Path("/mnt/build/ravynOS")
s=(r/"tools/test-mac-v80-syscall-layout.py").read_text().replace("mac-v80-syscall-layout-tests","mac-v80-operations-layout-tests")
s=s.replace('[38,84,113,118,157,212,259,261,312]','[38,62,63,82,83,84,97,98,113,118,157,198,201,212,259,261,312]')
s=s.replace('struct attrlist; struct proc;','struct attrlist; struct proc; struct componentname; typedef void *io_object_t;')
s=s.replace('s=["#include <stdint.h>"','s=["#include <sys/types.h>","#include <stdint.h>"')
s=s.replace('"typed_new_slots":1','"typed_new_slots":9')
(r/"tools/test-mac-v80-operations-layout.py").write_text(s)
