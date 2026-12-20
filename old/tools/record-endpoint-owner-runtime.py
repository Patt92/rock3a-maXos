from pathlib import Path
import json,re,shutil
r=Path("/mnt/build/ravynOS")
s=(r/"logs/monterey-endpoint-owner-observer-output.txt").read_text()
rows=[]
for line in s.splitlines():
 if line.startswith("STACKPROBE_ENDPOINT_OWNER "):
  rows.append(dict(re.findall(r"(\w+)=([^ ]+)",line)))
report={"source":"monterey-endpoint-owner-observer-output.txt","diagnostic":"read-only live task CONTROL-port memory snapshots; source-derived exact launchd21H1320 offsets","owner_states":rows,"observations":["notifyd endpoint has flags0x200, no receive_source; job fields118=0,11c=0,state164=0x5,3c8=0; no notifyd or its xpcproxy in full argv snapshot","logd endpoint has flags0x200, no receive_source; fields118=0,11c=1,state164=0xc,3c8=55; process55 exists","cfprefsd endpoint has flags0x202 and a receive_source; fields118=0,11c=0,state164=0x4,3c8=0"],"binary_analysis":{"evidence":"monterey-launchd-job-state-rea-evidence.json","callback":"0x10002599e","derived":"event0 sets state164 bit0 after disabling endpoint watches; event1 clears it; asserts call these will-spawn/spawn events"},"limitations":["live snapshots can race","raw fields are inferred from exact shipped binary, not public ABI","notifyd state matches incomplete will-spawn transition; origin and underlying cause unproven","no guest state, policy, queue limits or code modified by observer","no Monterey desktop acceptance"]}
(r/"logs/monterey-endpoint-owner-runtime.json").write_text(json.dumps(report,indent=2)+"\n")
n=r/"NOTES.md"
with n.open("a") as f:f.write("""
### 2026-10-21 — Exact service names, synchronous peek and launchd job-state evidence

Added bounded initproc-only successful mach_port_construct name/guard/flags traces with safe metadata copy and no changes to policy or return values. Current diagnostic candidate services-monterey-service-names.vmdk SHA256546849a020450865b13fcf7c42f58df20cab47524a1e5918a068f86f1599f2d4. Native constructor trace correlates the full message1023 destination to com.apple.system.notification_center, correcting the earlier inferred bootstrap-related label. Logging11600 targets com.apple.logd. Service name metadata copies succeed in the163 recorded constructors. Reports: logs/monterey-service-names-runtime.json and monterey-service-name-correlation.json. No port draining or queue-limit workaround.

Expanded native public dispatch probe to8 passing cases, including serial/workloop MACH_RCV_SYNC_PEEK0x8000 notifications with the real marker payload retained for the parent's later receive. This is the exact notification mode used by launchd's on-demand receive watcher, but not full initproc SERVICE_PORT conformance. Evidence logs/monterey-syncpeek-runtime.json. Earlier4 actual Mach-channel cases remain passing.

Native exact-binary endpoint/job observer now reads owning labels and raw fields. notification_center is owned by com.apple.notifyd, endpoint flags0x200, receive_source0, job fields118=0,11c=0,state164=0x5,3c8=0; full ps argv has neither notifyd nor its xpcproxy. logd has flags0x200/source0 and fields118=0,11c=1,state164=0xc,3c8=55, with process55 present. cfprefsd has flags0x202, a live source, state164=0x4. Exact launchd callback0x10002599e calls event0 will-spawn and sets state164 bit0 while suppressing watchers; event1 clears it. notifyd therefore matches an incomplete will-spawn transition in this snapshot, not a demonstrated generic kqueue delivery bug. The origin/cause remains unproven. Live/racy observation and source-derived layouts, not public ABI. Report logs/monterey-endpoint-owner-runtime.json; REA evidence monterey-launchd-job-state-rea-evidence.json.

Testing optional child-only ASL_DISABLE=1/OS_ACTIVITY_MODE=disable for bounded launchctl print diagnostics after the unchanged five-query baseline. These environment variables apply only to the observer's diagnostic children, never launchd or other services; no system logging-disable fix is claimed. First utility build failed because an input path incorrectly included task-read-probe-v2; partial artifacts preserved, corrected v2 image builds and passes qemu-img check. Test currently in progress, result not accepted yet.
""")
p=r/"PLAN.md";t=p.read_text();t=t.replace("The latest tested candidate is images/services-monterey-protected-slice.vmdk (SHA256eb507a7a084a53f9b2840e3912e618c06ae48ef1603425cf226274731a712a1d)","The latest tested diagnostic candidate is images/services-monterey-service-names.vmdk (SHA256546849a020450865b13fcf7c42f58df20cab47524a1e5918a068f86f1599f2d4)")
t=t.replace("Six public-source and four actual Mach-channel delivery cases pass; do not assume generic Mach/workloop failure.","Eight public-source cases (including synchronous-peek retention) and four actual Mach-channel delivery cases pass. Exact named endpoint/job snapshots show notifyd has no process or receive watcher and matches an incomplete will-spawn transition; investigate its spawn lifecycle before assuming generic Mach/workloop failure.")
t=t.replace("Investigate mds header rejection.","Preserve and extend the bounded mds protected-header regression.")
p.write_text(t)
for p in (r/"PLAN.md",r/"NOTES.md"):shutil.copy2(p,Path("/mnt/c/Users/Whoever/Documents/ravynOS")/p.name)
