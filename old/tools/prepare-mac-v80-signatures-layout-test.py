from pathlib import Path
r=Path("/mnt/build/ravynOS");s=(r/"tools/test-mac-v80-layout.py").read_text()
s=s.replace('w=r/"build/mac-v80-layout-tests"','w=r/"build/mac-v80-signatures-layout-tests"')
s=s.replace('stub=w/"include/security"','changed={q["name"]:q for q in layout["R"] if q["slot"] in [38,84,118,157,212,259,261,312]}\nstub=w/"include/security"')
s=s.replace('s += ["typedef int "+name+"(void);" for name in types]','s += ["typedef void *kauth_cred_t; typedef void *socket_t; typedef uint64_t user_addr_t; struct fileglob; struct mount; struct label; struct vnode; struct attrlist;"]\ns += ["typedef int "+name+"(void);" for name in types]')
s=s.replace(' else:\n  code+=', ''' elif q["name"] in changed:
  code+='\\n memset(&modern,0,sizeof(modern));memset(&legacy,0xa5,sizeof(legacy));\\n'
  code+=f' memcpy(&modern.{q["name"]},&address,sizeof(address));\\n'
  code+=' memset(expected,0,sizeof(expected));assert(mac_policy_translate_v80(&modern,&legacy)==0);assert(memcmp(&legacy,expected,sizeof(legacy))==0);checks++;\\n'
 else:
  code+=''')
s=s.replace('q["name"] not in supported and values','q["name"] not in supported and q["name"] not in changed and values')
s=s.replace('"reject_slots":335-len(supported)','"typed_changed_slots":len(changed),"reject_slots":335-len(supported)-len(changed)')
s=s.replace('monterey-mac-v80-host-tests.json','monterey-mac-v80-signatures-layout-tests.json')
(r/"tools/test-mac-v80-signatures-layout.py").write_text(s)
