from pathlib import Path
import re,json
r=Path('/mnt/build/ravynOS');s=(r/'logs/monterey-service-names-observer-output.txt').read_text();boot=(r/'logs/monterey-service-names-boot.txt').read_text()
names={int(a,16):{'flags':b,'guard':c,'qlimit':int(d),'domain':int(e),'service':f} for a,b,c,d,e,f in re.findall(r'RAVYN-PORT-CONSTRUCT .*port=(0x\w+) flags=(0x\w+) guard=(0x\w+) qlimit=(\d+) metadata_error=0 domain=(\d+) service=([^\n]*)',boot)}
tasks={};pid=None
for line in s.splitlines():
 m=re.search(r'STACKPROBE_BEGIN pid=(\d+)',line)
 if m:pid=int(m[1]);tasks[pid]={'entries':{},'queues':{},'messages':[]}
 m=re.search(r'STACKPROBE_IPC_ENTRY name=(0x\w+) type=(0x\w+) object_id=(0x\w+)',line)
 if m:tasks[pid]['entries'][int(m[1],16)]={'type':int(m[2],16),'id':int(m[3],16)}
 m=re.search(r'STACKPROBE_QUEUE name=(0x\w+).*qlimit=(\d+) messages=(\d+) seqno=(\d+)',line)
 if m:tasks[pid]['queues'][int(m[1],16)]={'limit':int(m[2]),'messages':int(m[3]),'sequence':int(m[4])}
 m=re.search(r'STACKPROBE_MACHMSG .*options=(0x\w+).*remote=(0x\w+).* id=(\d+)',line)
 if m:tasks[pid]['messages'].append({'options':m[1],'remote_name':int(m[2],16),'message_id':int(m[3])})
rows=[]
for pid,t in tasks.items():
 for msg in t['messages']:
  ent=t['entries'].get(msg['remote_name']);msg=dict(msg,pid=pid,remote_name=hex(msg['remote_name']))
  if ent and ent['id']:
   matches=[]
   for name,x in tasks[1]['entries'].items():
    if x['id']==ent['id'] and x['type']&0x20000:matches.append({'init_receive_name':hex(name),'queue':tasks[1]['queues'].get(name),'construction':names.get(name)})
   msg['matching_init_receivers']=matches
  rows.append(msg)
out={'scope':'Live sequential IPC identifier correlation plus exact successful initproc constructor trace; port name reuse/races remain possible.','rows':rows}
(r/'logs/monterey-service-name-correlation.json').write_text(json.dumps(out,indent=2)+'\n');print(json.dumps(out,indent=2))
