from pathlib import Path
r=Path("/mnt/build/ravynOS")
s=(r/"tools/test-mac-v80-operations-layout.py").read_text().replace("mac-v80-operations-layout-tests","mac-v80-telemetry-layout-tests")
s=s.replace('[38,62,63,82,83,84,97,98,113,118,157,198,201,212,259,261,312]','[38,62,63,82,83,84,97,98,113,118,157,198,200,201,212,259,261,312]')
s=s.replace('struct componentname;','struct componentname; struct thread;').replace('"typed_new_slots":9','"typed_new_slots":10')
a=s.index("code+='\\n memset(&modern,0,sizeof(modern));\\n'",s.index('values=struct.unpack_from'));z=s.index('source=w/"test.c"',a)
s=s[:a]+'''code+='\\n static const uint64_t cells[335]={'+",".join(str(v)+"ULL" for v in values)+'};\\n'
code+=' memcpy(&modern,cells,sizeof(modern));memset(expected,0,sizeof(expected));\\n'
for q in layout["R"]:
 if q["name"] in supported and values[q["slot"]]:
  code+=f' memcpy(expected+{byname[q["name"]]["slot"]*8},&cells[{q["slot"]}],8);\\n'
code+=' assert(mac_policy_translate_v80(&modern,&legacy)==0);assert(memcmp(&legacy,expected,sizeof(legacy))==0);checks++;\\n printf("MAC_V80_LAYOUT_RESULT checks=%lu failures=0\\\\n",checks);return 0;}\\n'
''' +s[z:]
s=s.replace('"exact_donor_rejected":True','"exact_donor_table_translates":True,"actual_driver_loaded":False')
(r/"tools/test-mac-v80-telemetry-layout.py").write_text(s)
