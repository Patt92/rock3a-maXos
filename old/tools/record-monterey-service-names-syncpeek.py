from pathlib import Path
import json,re,hashlib,datetime
r=Path('/mnt/build/ravynOS');sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
boot=r/'logs/monterey-service-names-boot.txt';s=boot.read_text();cor=json.loads((r/'logs/monterey-service-name-correlation.json').read_text())
records=re.findall(r'RAVYN-PORT-CONSTRUCT index=(\d+) port=(0x\w+) flags=(0x\w+) guard=(0x\w+) qlimit=(\d+) metadata_error=(-?\d+) domain=(\d+) service=([^\n]*)',s)
assert records and max(int(x[0]) for x in records)<=512
assert all(x[5]=='0' for x in records)
assert {m['construction']['service'] for row in cor['rows'] for m in row.get('matching_init_receivers',[]) if m['construction']}=={'com.apple.logd','com.apple.system.notification_center'}
report={'timestamp_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'scope':'Bounded nonmutating initproc constructor-name trace and live port-object correlation. No service health or full ServicePort ABI acceptance.','trace_records':len(records),'max_trace_index':max(int(x[0]) for x in records),'metadata_copy_errors':sum(x[5]!='0' for x in records),'service_correlation':cor,'evidence':{str(p):sha(p) for p in [boot,r/'logs/monterey-service-names-observer-output.txt',r/'logs/kernel-monterey-service-names.bin',r/'images/services-monterey-service-names.vmdk']},'correction':'Earlier message1023 bootstrap-related inference is superseded: exact destination is com.apple.system.notification_center. Logging registrations target com.apple.logd.','remaining':'notifyd missing from real executable and full argv process snapshots. No xpcproxy argument matched com.apple.notifyd. Need trace endpoint watch/activation state.'}
out=r/'logs/monterey-service-names-runtime.json';out.write_text(json.dumps(report,indent=2)+'\n')
for name in ['services-monterey-service-names','monterey-service-name-trace-source']:
 p=r/'logs'/(name+'.json');m=json.loads(p.read_text());m['runtime']='TRACE_AND_NAMED_PORT_CORRELATION_SUCCESS_SERVICES_STILL_BLOCKED';m['runtime_evidence']=str(out);p.write_text(json.dumps(m,indent=2)+'\n')
p=r/'logs/monterey-logging-block-runtime.json';m=json.loads(p.read_text());m['correction_evidence']=str(out);m['superseded_inference']='message1023 was called bootstrap-related before named destination tracing; actual destination notification center.';m['verified']=[x.replace('bootstrap-related calls to a full launchd-owned destination','notification-center calls to a full launchd-owned destination') for x in m['verified']];p.write_text(json.dumps(m,indent=2)+'\n')
p=r/'logs/monterey-syncpeek-boot.txt';s=p.read_text()
cases=re.findall(r'^DISPATCH_TEST workloop=(\d+) mode=(\d+) pass=(\d+) status=(\d+) parent_timeout=(\d+)\s*$',s,re.M)
checks={'all8_cases':len(cases)==8 and all(x[2:]==('1','0','0') for x in cases),'summary':'DISPATCH_RESULT cases=8 failures=0' in s,'exit_zero':bool(re.search(r'^DISPATCH_PEEK_PROBE_EXIT=0\s*$',s,re.M)),'both_peek_messages_still_queued':len(re.findall(r'^DISPATCH_PEEK_DRAIN workloop=[01] kr=0 marker=0x21aabbcc13572468\s*$',s,re.M))==2,'native_halt':'CPU halted' in s}
assert all(checks.values()),checks
report={'scope':'Eight real native serial/workloop source cases including on-demand-service-style SYNC_PEEK notification and later retained-payload receive; no full launchd acceptance.','checks':checks,'cases':cases,'capture':str(p),'sha256':sha(p),'limits':['Normal process source tests do not exercise initproc-only SERVICE_PORT labels or exact launchd endpoint activation state.','No generic SYNC_PEEK delivery failure reproduced.']}
out=r/'logs/monterey-syncpeek-runtime.json';out.write_text(json.dumps(report,indent=2)+'\n')
for name in ['dispatch-mach-probe-build','monterey-syncpeek-utils-build']:
 p=r/'logs'/(name+'.json');m=json.loads(p.read_text());m['runtime']='PASS8_NATIVE_CASES_INCLUDING2_NONCONSUMING_SYNC_PEEK_CASES_AND_HALT';m['runtime_evidence']=str(out);p.write_text(json.dumps(m,indent=2)+'\n')
print(json.dumps({'constructors':len(records),'syncpeek_checks':checks},indent=2))
