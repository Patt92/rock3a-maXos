import json,pathlib
j=json.loads(pathlib.Path('/mnt/build/ravynOS/logs/monterey-sandbox-registration-rea-evidence.json').read_text())
for r in j['records']:
 v=r.get('normalized_result',{})
 if not isinstance(v,dict):continue
 if v.get('procedure',{}).get('name')=='_hook_policy_init':
  a=v['assembly']; 
  for i,s in enumerate(a):
   if 'CALL' in s and any(x in s for x in ['0x00095','0x00096']):pass
  for i,s in enumerate(a):
   if '0x00095c' in s or '0x00095b' in s:print('\n'.join(a[max(0,i-8):i+10]))
  for x in v.get('referenced_names',[]):
   if 'filter' in x.get('value','') or 'migroutine' in x.get('value',''):
    print(x); i=next((i for i,z in enumerate(a) if z.startswith(x['source_address']+':')),None)
    if i is not None:print('\n'.join(a[max(0,i-3):i+5]))
