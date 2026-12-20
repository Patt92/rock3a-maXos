import pathlib,json,struct,hashlib
root=pathlib.Path('/mnt/build/ravynOS')
p=root/'build/monterey-sandbox-analysis/Sandbox-monterey'
b=p.read_bytes()
records=json.loads((root/'logs/monterey-donor-filter-rea-evidence-v2.json').read_text())['records']
def rec(op,addr=None,name=None):
 for r in records:
  if r['operation']!=op:continue
  if addr is not None and r.get('parameters',{}).get('address')!=addr:continue
  if name is not None and r.get('parameters',{}).get('procedure')!=name:continue
  return r
def vatofile(va):
 off=32
 for _ in range(struct.unpack_from('<I',b,16)[0]):
  cmd,size=struct.unpack_from('<II',b,off)
  if cmd==0x19:
   vm,vs,fo,fs=struct.unpack_from('<QQQQ',b,off+24)
   if vm<=va<vm+fs:return fo+va-vm
  off+=size
 raise ValueError(hex(va))
r=rec('read_bytes','0x4c150'); raw=bytes.fromhex(r['normalized_result']['bytes_hex'])
assert b[vatofile(0x4c150):vatofile(0x4c150)+1460]==raw
ids=struct.unpack('<365I',raw)
rd=rec('read_bytes','0x51cf8');desc=bytes.fromhex(rd['normalized_result']['bytes_hex'])
assert b[vatofile(0x51cf8):vatofile(0x51cf8)+32]==desc
res={
'artifact':str(p),'sha256':hashlib.sha256(b).hexdigest(),'architecture':'x86_64',
'provenance_boundary':'Exact extracted lab donor verified by SHA256; original distribution not independently authenticated here.',
'descriptor':{'address':'0x51cf8','file_offset':vatofile(0x51cf8),'size':32,'raw_hex':desc.hex(),'version':struct.unpack_from('<I',desc)[0],'padding':struct.unpack_from('<I',desc,4)[0],'unix_callback':None,'mach_callback':{'address':'0x13947','name':'_hook_proc_check_syscall_mach'},'kobj_callback':{'address':'0x13a26','name':'_hook_proc_check_migroutine_invoke'},'evidence':rd['evidence_id']},
'index_table':{'address':'0x4c150','file_offset':vatofile(0x4c150),'bytes':1460,'sha256':hashlib.sha256(raw).hexdigest(),'count':len(ids),'unique_message_ids':len(set(ids)),'duplicates':sorted({v for v in ids if ids.count(v)>1}),'strictly_increasing':all(a<b for a,b in zip(ids,ids[1:])),'minimum':min(ids),'maximum':max(ids),'evidence':r['evidence_id'],'pairs':[{'index':i,'message_id':v}for i,v in enumerate(ids)]},
'registration':{'procedure':'_hook_policy_init','evidence':rec('analyze_function',name='_hook_policy_init')['evidence_id'],'descriptor_copy':'0xa51d..0xa54c copy four qwords to RBP-0x88 before CALL at0xa54f','failure':'JNZ at0xa556 to0xad2a, then panic failed to set syscall filter callbacks (kext.c:0x161a)','index_loop':'0xa565..0xa582: category2, table[index], indices0..364; individual index registration return ignored','mach_msg_registration':'0xa3df pointer0x52be0; CALL0x93900 at0xa3e6; return not tested'},
'mask_lifetime':{'observed':[
'Profile masks allocated from syscallmask RO zone and initialized via zalloc_ro_mut in populate_syscall_mask. Profile slots0x60,0x68,0x70.',
'Sandbox create retains profile persistent reference, builds separate masks at0x20,0x28,0x30, then publishes new sandbox RO object.',
'sandbox_syscallmask_create can borrow param4 when param3NULL, or allocate/copy param3; two inputs combine bytes by AND.',
'syscallmask_apply_to_proc validates nonNULL mask with zone_require_ro, passes original pointer and percategory operation count to proc_set_syscall_filter_mask; no donor retain/copy there.',
'Profile uninit destroys3 masks via zfree_ro. Sandbox uninit destroys3 masks via zfree_ro. Objects use separate transient/persistent reference management.',
'All8 Ghidra direct references to zalloc_ro_mut and all7 to zalloc_ro_mut_atomic inspected; observed syscallmask-zone mutations occur in construction/copy/AND population; others mutate sandbox/profile metadata.'
],'inference':'Direct-call mutation sites support construct-before-publication contents, not absence of indirect writes or every transition race.',
'unknowns':['Whole-program absence of indirect mask mutation','Cross-thread task reader lifetime under replacement/credential swap/fork/exec/exit','Whether all365 IDs have live legacy handlers; donor ignores mapping failure','Full message-filter ownership for independent descriptor0x52be0']},
'evidence_file':str(root/'logs/monterey-donor-filter-rea-evidence-v2.json'),
'limitations':['Static analysis does not show native execution.','Decompiler signatures may omit register arguments; machine descriptor copy is authoritative.','REA loaded bytes may include fixups; descriptor/table independently match raw file.','Resolved callback symbols do not prove enforcement semantics.']}
(root/'logs/monterey-donor-filter-audit-v1.json').write_text(json.dumps(res,indent=2)+'\n')
lines=['# Monterey donor filter audit','',json.dumps({k:v for k,v in res.items() if k!='index_table'},indent=2),'','All365 exact ID/index pairs are in monterey-donor-filter-audit-v1.json. Array bytes exactly match raw file; no duplicate IDs. Native REA session closed. No kernel/VM changes.']
(root/'logs/monterey-donor-filter-audit-v1.md').write_text('\n'.join(lines)+'\n')
print(json.dumps({k:v for k,v in res['index_table'].items() if k!='pairs'},indent=2))
print(res['descriptor'])
