from pathlib import Path
import datetime,hashlib,json,re
r=Path('/mnt/build/ravynOS')
def evidence(p):
 return {'path':str(p),'sha256':hashlib.sha256(p.read_bytes()).hexdigest()}
def update(p,**fields):
 m=json.loads(p.read_text());m.update(fields);p.write_text(json.dumps(m,indent=2)+'\n')
p=r/'logs/monterey-procinfo-boot.txt';s=p.read_text()
cases=re.findall(r'^PROCINFO_TEST (\S+).*pass=(\d+)\s*$',s,re.M)
probe_checks={'twelve_cases':len(cases)==12 and all(v=='1' for _,v in cases),'summary':'PROCINFO_RESULT checks=12 failures=0' in s,'exit_zero':bool(re.search(r'^PROCINFO_PROBE_EXIT=0\s*$',s,re.M)),'sandbox_loaded':'Security policy loaded: Seatbelt sandbox policy (Sandbox)' in s,'native_ps_missing539':bool(re.search(r'RAVYN-NOSYS pid=\d+ name=ps syscall=539',s))}
report={'timestamp_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'scope':'Native syscall545 checks only; ps still fails on missing539. No service or desktop acceptance.','checks':probe_checks,'probe_cases':cases,'evidence':evidence(p),'observer':evidence(r/'logs/monterey-procinfo-observer-output.txt'),'observer_result':'ps SIGSYS539; all five launchctl print requests exceeded their individual five-second timeout; no service health confirmed.'}
out=r/'logs/monterey-procinfo-runtime.json';out.write_text(json.dumps(report,indent=2)+'\n')
assert all(probe_checks.values())
for name in ['services-monterey-procinfo','proc-info-extended-probe-build','monterey-procinfo-build']:
 p=r/'logs'/(name+'.json')
 if p.exists():update(p,runtime='NATIVE_PROCINFO_12_CASES_PASS_PS_SIGSYS539_SERVICES_UNACCEPTED',runtime_evidence=str(out))
p=r/'logs/monterey-sandbox-profile-boot.txt';s=p.read_text()
m=re.search(r'SANDBOX_PROFILE builtin=0 bytes=(\d+) header=([0-9a-f]+) opcount_byte=(\d+) catalina_expected=146',s)
assert m and int(m[3])==182
checks={'compiled_profile_400_bytes':int(m[1])==400,'operation_count_182':int(m[3])==182,'apply_rejected_einval':'SANDBOX_PROFILE_APPLY rc=-1 errno=22' in s,'child_exit71':'SANDBOX_CHILD_STATUS raw=18176 exited=1 code=71' in s,'diagnostic_complete':'SANDBOX_DIAGNOSTIC_COMPLETE' in s,'native_halt':'CPU halted' in s}
assert all(checks.values())
report={'timestamp_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'scope':'Negative compatibility diagnostic, not sandbox success. Profile bytes are unchanged.','checks':checks,'compiled_profile_header':m[2],'monterey_operations':182,'catalina_driver_required_operations':146,'evidence':evidence(p),'driver_static_evidence':str(r/'logs/catalina-sandbox-profile-rea-evidence.json'),'libsandbox_static_evidence':str(r/'logs/monterey-libsandbox-rea-evidence.json'),'conclusion':'The compiled profile operation table disagrees with the loaded driver. Driver profile_init explicitly rejects a mismatched count with EINVAL. Header rewriting alone would not implement the missing operations or table semantics.'}
out=r/'logs/monterey-sandbox-profile-runtime.json';out.write_text(json.dumps(report,indent=2)+'\n')
update(r/'logs/monterey-sandbox-profile-probe-build.json',runtime='DIAGNOSTIC_PASS_COMPATIBILITY_FAIL_182_VS_146_EINVAL',runtime_evidence=str(out))
update(r/'logs/services-monterey-sandbox.json',runtime='SANDBOX_POLICY_LOADS_MONTEREY_PROFILE_APPLY_EINVAL',runtime_evidence=str(out))
print(json.dumps({'procinfo_checks':probe_checks,'sandbox_diagnostic_checks':checks},indent=2))
