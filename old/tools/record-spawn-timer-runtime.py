from pathlib import Path
import json,re,shutil
r=Path("/mnt/build/ravynOS")
s=(r/"logs/monterey-spawn-timer-boot.txt").read_text()
m=re.search(r"TIMER_RESULT cases=(\d+) failures=(\d+)",s);assert m
tests=re.findall(r"TIMER_TEST loop=(\d+) mode=(\d+) pass=(\d+) status=(\d+) parent_timeout=(\d+)",s)
assert len(tests)==6 and all(row[2:] == ("1","0","0") for row in tests)
o=(r/"logs/monterey-spawn-timer-observer-output.txt").read_text()
rows=[dict(re.findall(r"(\w+)=([^ ]+)",line)) for line in o.splitlines() if line.startswith("STACKPROBE_JOB_LAUNCH ")]
j={"boot_log":"monterey-spawn-timer-boot.txt","observer_log":"monterey-spawn-timer-observer-output.txt","timer_cases":int(m[1]),"timer_failures":int(m[2]),"timer_exit0":"TIMER_PROBE_EXIT=0" in s,"timer_scope":"genuine Monterey libdispatch async-after, strict monotonic source and strict wall-clock source; serial and workloop; 200ms deadline observed about200-218ms; native sleeps plus bounded parent poll","job_launch":rows,"observer_complete":"RAVYN_SERVICE_OBSERVER_END" in o,"finding":"notifyd has spawn state1, nonzero throttle timer, attempts2 and reason15, not an unattempted launch; original will-spawn observation is refined to respawn throttling","limitations":["live/racy snapshots; inferred exact-binary layout","does not prove all initproc timer modes","why first two notifyd attempts failed is not established","hard stop after observer, no native halt acceptance; serial helper still collecting got expected broken pipe from host stop; not a guest crash"],"image_check":"qemu-img check exit0"}
(r/"logs/monterey-spawn-timer-runtime.json").write_text(json.dumps(j,indent=2)+"\n")
for name in ("dispatch-timer-probe-build.json","monterey-spawn-timer-utils-build.json"):
 p=r/"logs"/name;j=json.loads(p.read_text());j["runtime"]="monterey-spawn-timer-runtime.json";p.write_text(json.dumps(j,indent=2)+"\n")
with (r/"NOTES.md").open("a") as f:f.write("""
### 2026-10-21 — Spawn attempts and respawn throttle narrowed; native timers pass

Exact launchd spawn path shows WILL_SPAWN event before actual posix_spawnp; the earlier state0x5 observation alone did not prove a kernel-spawn stall. Added bounded read-only job fields in observer v9; previous v8 source/binary/report preserved. Native snapshot shows notifyd state1a0=1 (spawn scheduled), a nonzero throttle2d8, attempts398=2 and reason3cc=15. logd state1a0=4, no throttle, attempts1, process exists. cfprefsd state0/no throttle/attempts0. This refines the current condition to notifyd respawn throttling after actual attempts, not an unattempted launch or a generic workloop defect. Underlying errors from first attempts remain unknown.

New actual Monterey libdispatch timer probe passes6 cases: dispatch_after, strict monotonic timer source and strict wall-clock timer source, each on serial and workloop queues. Requested200ms callbacks appear about200-218ms after begin; cancellation passes, all child/parent statuses0 and probe0. Mach timebase1/1 and wall/absolute clock values are logged. Bounded independent sleeps/polls and child alarms; not full initproc-only conformance. Source tools/dispatch-timer-probe.c, builder and provenance logs/dispatch-timer-probe-build.json; binary SHA2567d794c3954207d4098ea6cac7e66791a22ec978e379e8d40a067b488328d9b77. Report logs/monterey-spawn-timer-runtime.json.

Observer completed and utility recovery passes qemu-img check. Stopped only exact experimental VM after saving VMX/NVRAM/VMware log. Serial collector was still collecting its85s observation interval and received expected BrokenPipeError109 from that explicit host stop; this is not guest panic evidence or native-halt acceptance. New log-reading observer v10 is now booting: bounded read-only launchd private pending log list plus tail of its existing native log file. No policy/code patch, forced spawn, service state write, queue drain or system logging disable. REA source evidence logs/monterey-launchd-spawn-path-rea-evidence.json.
""")
p=r/"PLAN.md";t=p.read_text().replace("investigate its spawn lifecycle before assuming generic Mach/workloop failure.","new raw launch-state fields show two spawn attempts followed by a respawn throttle timer, and six independent native timers pass. Recover launchd's original spawn errors before assuming generic Mach/workloop failure.");p.write_text(t)
for p in (r/"PLAN.md",r/"NOTES.md"):shutil.copy2(p,Path("/mnt/c/Users/Whoever/Documents/ravynOS")/p.name)
print("Recorded6timer passes and actual notifyd attempt/throttle state")
