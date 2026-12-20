from pathlib import Path
import collections,datetime,hashlib,json,re
r=Path('/mnt/build/ravynOS');log=r/'logs/monterey-lowspace-stack-boot.txt';s=log.read_text()
probe=re.findall(r'^IOPOL_TEST (\S+).*pass=(\d+)\s*$',s,re.M)
cache=[l for l in s.splitlines() if 'syscall536 pid=1' in l and 'errno=0 kr=0 installed=1' in l]
checks={
 'monterey_version':bool(re.search(r'^ProductVersion:\s*12\.7\.6\s*$',s,re.M)),
 'monterey_build':bool(re.search(r'^BuildVersion:\s*21H1320\s*$',s,re.M)),
 'native_echo_begin':bool(re.search(r'^RAVYN_MONTEREY_NATIVE_CLI_BEGIN\s*$',s,re.M)),
 'native_echo_end':bool(re.search(r'^RAVYN_MONTEREY_NATIVE_CLI_END\s*$',s,re.M)),
 'darwin19_kernel':bool(re.search(r'^Darwin localhost 19\.6\.0',s,re.M)),
 'cache_mapping_installed':bool(cache),
 'probe_nine_cases':len(probe)==9 and all(p=='1' for _,p in probe),
 'probe_summary':bool(re.search(r'^IOPOL_RESULT checks=9 failures=0\s*$',s,re.M)),
 'probe_exit_zero':bool(re.search(r'^IOPOL_PROBE_EXIT=0\s*$',s,re.M)),
 'launchd_lowspace_on':bool(re.search(r'RAVYN-IOPOL-LOWSPACE pid=1 name=launchd cmd=2 scope=0 policy=1 stored=1',s)),
 'uea_lowspace_on':bool(re.search(r'RAVYN-IOPOL-LOWSPACE .*name=UserEventAgent cmd=2 scope=0 policy=1 stored=1',s)),
 'fips_post_pass': 'all tests PASSED' in s,
 'early_endpointsecurity': 'Successfully set early boot clients' in s,
 'no_guard_fatal': 'MACH_GUARD_FATAL' not in s,
 'no_launchd_sigkill': 'unexpected SIGKILL of launchd' not in s,
}
exits=re.findall(r'RAVYN-EXIT pid=(\d+) name=(.*?) signal=(\d+) status=(\S+) reason_namespace=(\d+) reason_code=(\S+)',s)
aborts=re.findall(r'^RAVYN-ABORT .*$',s,re.M)
report={
 'timestamp_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),
 'scope':'Bounded native Monterey CLI, shared-cache mapping, and I/O-policy ABI checks. No full service/GUI or downloaded-application acceptance.',
 'checks':checks,'bounded_checks_passed':all(checks.values()),'probe_results':probe,
 'cache_mapping_records':cache,'abort_reasons':list(dict.fromkeys(aborts)),
 'signal_exit_counts':dict(collections.Counter((name+' signal='+sig) for _,name,sig,*_ in exits)),
 'safe_sigabrt_stack_frames':len(re.findall(r'^RAVYN-ABRT-FRAME',s,re.M)),
 'remaining_failures':['Spotlight mds rejects an image header (namespace 6/code 9).','UserEventAgent now passes low-space setup, then aborts on event-stream error 3.','Several additional daemons exit with SIGABRT; captured caller stacks require runtime-matched symbolization.'],
 'limits':['No responsive Monterey desktop or login window verified.','The native I/O policy probe is a project-built test, not a downloaded third-party application.','The policy stores and inherits the reference process bit with entitlement checks; this does not add APFS reserve behavior to HFS.','Earlier v1 probe failed two checks because it assumed OFF rather than launchd-inherited ON. Preserve that failure evidence.'],
 'evidence':str(log),'sha256':hashlib.sha256(log.read_bytes()).hexdigest(),
}
(r/'logs/monterey-earlyboot-runtime.json').write_text(json.dumps(report,indent=2)+'\n')
for name,status in [('services-monterey-corpse-reason','CACHE_MAPPING_SUCCESS_EARLY_BOOT_SERVICE_ABORTS'),('services-monterey-lowspace','NATIVE_MONTEREY_CLI_LOWSPACE_ACCEPTED_V1_PROBE_EXPECTATION_FAILURES'),('services-monterey-lowspace-stack','NATIVE_MONTEREY_CLI_AND_NINE_ABI_PROBE_CASES_PASS_SERVICE_ABORTS_REMAIN')]:
 p=r/'logs'/(name+'.json');m=json.loads(p.read_text());m['runtime']=status;m['runtime_evidence']=str(r/'logs/monterey-earlyboot-runtime.json') if name.endswith('stack') else str(r/'logs'/('monterey-lowspace-boot.txt' if name.endswith('lowspace') else 'monterey-corpse-reason-boot.txt'));p.write_text(json.dumps(m,indent=2)+'\n')
p=r/'logs/iopol-lowspace-probe-v2-build.json';m=json.loads(p.read_text());m['runtime']='PASS_9_CASES_UNDER_MONTEREY_12_7_6';m['runtime_evidence']=str(r/'logs/monterey-earlyboot-runtime.json');p.write_text(json.dumps(m,indent=2)+'\n')
print(json.dumps({'checks':checks,'bounded_checks_passed':report['bounded_checks_passed'],'signals':report['signal_exit_counts'],'frames':report['safe_sigabrt_stack_frames']},indent=2))
