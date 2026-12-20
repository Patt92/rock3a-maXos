from pathlib import Path
import shutil
r=Path("/mnt/build/ravynOS")
s=r/"tools/monterey-service-observer.c"
shutil.copy2(s,r/"build/monterey-service-observer-before-logdiag.c")
t=s.read_text().replace('static void run(', 'static int diagnostic_no_activity;\nstatic void run(',1)
t=t.replace('if(child==0) { setpgid(0,0);','if(child==0) { setpgid(0,0); if(diagnostic_no_activity) { setenv("ASL_DISABLE","1",1); setenv("OS_ACTIVITY_MODE","disable",1); }',1)
t=t.replace('    puts("RAVYN_SERVICE_OBSERVER_END");', '''#ifdef SERVICE_LOGGING_DIAGNOSTIC
    puts("OBSERVER_CHILD_ONLY_LOGGING_DIAGNOSTIC ASL_DISABLE=1 OS_ACTIVITY_MODE=disable system_logging_unchanged=1");
    diagnostic_no_activity=1;
    run("/bin/launchctl","print","system/com.apple.notifyd");
    run("/bin/launchctl","print","system/com.apple.logd");
    run("/bin/launchctl","print","system");
#endif
    puts("RAVYN_SERVICE_OBSERVER_END");''')
s.write_text(t)
p=r/"tools/build-monterey-service-observer.py"
shutil.copy2(p,r/"build/build-monterey-service-observer-before-logdiag.py")
t=p.read_text().replace("p.add_argument('--query-stacks',action='store_true');","p.add_argument('--query-stacks',action='store_true');p.add_argument('--logging-diagnostic',action='store_true');")
t=t.replace("if a.query_stacks:","if a.logging_diagnostic:cmd.insert(1,'-DSERVICE_LOGGING_DIAGNOSTIC=1')\nif a.query_stacks:",1)
p.write_text(t)
