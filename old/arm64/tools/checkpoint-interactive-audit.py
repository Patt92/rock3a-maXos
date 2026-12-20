from pathlib import Path
import json,shutil
r=Path('/mnt/build/ravynOS');w=Path('/mnt/c/Users/Whoever/Documents/ravynOS')
text='''

## Interactive Apple ARM shell and real launchd audit gate - 2026-10-29

Genuine Big Sur 11.6 Apple Bash now accepts commands over the QEMU PL011 full-duplex serial socket: arithmetic63, external Apple echo and ls, then exit0. The diagnostic PID1 reaps it and continues ticking. Interactive02 and cold-b pass; stronger postexit-a and audit-enabled arm-interactive-audit-01 require a post-exit PID1 tick. The launcher creates a real terminal session with setsid/TIOCSCTTY; wait retries EINTR and restores its own console after the shell exits. This remains neoverse-v1 reference CPU acceptance, not Cortex-A76/Pi5 hardware or a desktop.

An isolated root now installs the original Apple launchd as real PID1. First failure was launchd's setaudit_addr assertion, errno78 ENOSYS. Enabled the real CONFIG_AUDIT in MASTER.arm64.bcm2837 and regenerated stale derived feature headers consistently; genuine audit sources build/link. Generic MASTER.arm64 remains unchanged. No audit syscall success stub. Audit kernel e2b4cdbceec88daa6520e81ff12dbeaa4f42bd2bffc3a822f83af56a0bc5e22e passes interactive regression; matching unstripped symbols preserved in images/arm-bigsur-launchd-02.

Launchd02 advances beyond that audit assertion but faults on a workqueue thread's initial PC. Stripping metadata for host inspection (not a runtime workaround) maps it to libsystem_pthread __TEXT 0x1802b45cc, matching workqueue entry. Investigation found machine_thread_function_pointers_convert_from_user compiled to no-op because the kernel uses a plain ARM64 ABI. An opt-in hardware AUTIZA conversion is being built/tested; failure poison is retained. Not yet accepted. Full launchd boot remains incomplete. X64 artifacts untouched.
'''
with (r/'NOTES.md').open('a') as f:f.write(text)
with (r/'PLAN.md').open('a') as f:f.write('\n\n## ARM active gate update - 2026-10-29\n\nInteractive original Apple Bash accepted, including post-exit diagnostic PID1 survival. Real Apple launchd passes the original audit startup gate after real CONFIG_AUDIT enablement; next gate is authenticated pthread/workqueue function-pointer syscall conversion in the plain ARM64 kernel. Preserve failure checks; test real launchd and regress the interactive shell. Full services/GUI, native Pi5 CPU compatibility, SMP and peripherals remain open. See latest NOTES.\n')
for p in [r/'NOTES.md',r/'PLAN.md',r/'arm64/docs/arm-enable-real-audit.patch']:
 d=w/p.relative_to(r);d.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(p,d)
for n in ['build-bigsur-interactive.py','build-bigsur-interactive-v2.py','build-bigsur-launchd.py','run-serial-dialogue.py','regenerate-arm-features.py']:
 p=r/'arm64/tools'/n;d=w/'arm64/tools'/n;shutil.copy2(p,d)
report={'status':'real Apple interactive shell accepted; real Apple launchd incomplete','cpu_scope':'neoverse-v1 PAuth reference; not Pi5 hardware','interactive_runs':['arm-bigsur-interactive-02','arm-bigsur-interactive-02-cold-b','arm-bigsur-interactive-02-postexit-a','arm-interactive-audit-01'],'audit_kernel_sha256':'e2b4cdbceec88daa6520e81ff12dbeaa4f42bd2bffc3a822f83af56a0bc5e22e','launchd_failure':'workqueue initial signed PC; hardware-auth conversion under development','x64_changed':False}
p=r/'arm64/logs/bigsur-interactive-acceptance.json';p.write_text(json.dumps(report,indent=2));shutil.copy2(p,w/'arm64/logs'/p.name)