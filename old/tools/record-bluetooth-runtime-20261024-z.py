from pathlib import Path
import hashlib,json,shutil
r=Path('/mnt/build/ravynOS'); w=Path('/mnt/c/Users/Whoever/Documents/ravynOS')
p=w/'logs/monterey-bluetooth-controller-20261024-z-serial.raw'
s=p.read_text(errors='replace').replace('\r','')
ids=['controller_native_z','der_native_z','surface_native_z','identity_native_z','no_idle_sleep_native_z','security_service_state_z','secd_native_activation_z','secd_after_activation_z','secd_activated_log_read_z','checkpoint_and_halt_z']
sections={}
for name in ids:
 a=s.rfind('RAVYN_CMD_BEGIN:'+name+'\n'); b=s.find('RAVYN_CMD_END:'+name+' code=',a)
 assert a>=0 and b>a,name
 sections[name]=s[a:s.find('\n',b)+1]
report={'vm':'monterey-bluetooth-controller-20261024-z','serial_sha256_at_checkpoint':hashlib.sha256(p.read_bytes()).hexdigest(),'kernel_sha256':'ca57f32ce8cc73773918fe2213a18273003be632573fcf4ca58c8e02d0e0f6a0','cache_sha256':'3e9dda562fd680995cd1c2e988c97883d567736ebfaadd8b6c075fc12da4a232','sections':sections,'verified':'Genuine Monterey IOBluetoothFamily9 publishes IOBluetoothHCIController; bluetoothd opens its real user client and registers async notification. Missing-controller loop resolved. Genuine WindowServer155 and loginwindow306 remain first launch until intentional shutdown. IOSurface/task-token/DER native probes pass; AVX1 and AVX2 enabled. VNC gray frame and beachball, no desktop.','current_failure':'bluetoothd now fails SecItem identity-root operations and restarts. Kickstarting genuine user/0/com.apple.secd activates its endpoints; secd logs failed to open connection to AppleKeyStore, aks_get_lock_state e00002bc, and no keychain path available. No AppleKeyStore service is present. Genuine securityd remains running but its older setupWithBootstrap failure also needs investigation.','power_limit':'Parent Y panicked during idle system sleep: IOCPU.cpp606 Spurious wakeup of cpu1, not a demonstrated new normal-execution SMP failure. Queued Y sync had no completion. Z ran fsck -fy before mounting writable. Multiuser pmset succeeds with sleep/display/disk timers0; caffeinate -dims supplies real native assertions. Sleep/resume remains unsupported. Single-user pmset failed and is not counted as successful configuration.','storage_next_test':'Original Catalina AppleKeyStore closure links using exactly one existing source IOStorageFamily2.1. Original Apple bundle basenames required by plktool; bytes/plists unchanged, x86_64 slice selection only. Cache runtime not yet tested.','limitations':'No Monterey desktop/input/downloaded GUI application acceptance. No fake controller, keychain success, language completion notification or AVX mask.'}
heading='### 2026-10-24 — Genuine Bluetooth controller works; AppleKeyStore dependency is next'
note='\n\n'+heading+'''

Z verifies the real Monterey IOBluetoothFamily9 controller and its actual user client. Two real KPIs were ported: bounded OSString::withCString uses OSSharedPtr trivial_abi with the real owned-string backend, and IOService new/delete use the native OSObject allocation backend. Genuine IOReport47 and compatible original Catalina USB plumbing link alongside it. No fake HCI service. Bluetoothd now passes the missing-controller stage and reaches keychain initialization, where SecItem fails and it restarts. Genuine root secd was activated through launchctl; its logs explicitly report no AppleKeyStore connection, aks_get_lock_state e00002bc and no keychain path. The older securityd setupWithBootstrap error is separate and remains unresolved.

WindowServer155 and loginwindow306 remained on their first launch until intentional shutdown; native IOSurface, task-token and DER checks pass again, AVX1/2 both enabled. VNC still shows gray and a beachball: no Monterey desktop, input or downloaded-app acceptance. Disabling AVX was a rejected earlier diagnostic, not current policy.

Y later panicked during automatic idle system sleep at IOCPU.cpp606, Spurious wakeup of cpu1. Its queued sync did not complete; do not treat Y as cleanly shut down. Z ran genuine fsck before writable mount. Native multiuser pmset successfully sets sleep/display/disk timers0 and caffeinate supplies real forever assertions. Single-user pmset failed and is not counted. Manual sleep/resume remains unsupported. Z now logs a completed sync marker and accepted native shutdown command; verify final halt before snapshotting.

The next cache adds original genuine Catalina AppleKeyStore dependency closure while retaining exactly one source IOStorageFamily2.1 provider, avoiding the earlier duplicate-provider experiment. Prelink first failed because staging folders used bundle identifiers; source inspection proves plktool derives executable names from folder basenames. Flattening original Apple basenames fixes prelink without editing bundle metadata or executable bytes. Runtime storage/controller/keychain validation is next. Evidence: logs/monterey-bluetooth-runtime-20261024-z.json and logs/monterey-keystore-single-storage-20261024-prelink.json. Overall goal remains active.
'''
for base in (r,w):
 (base/'logs/monterey-bluetooth-runtime-20261024-z.json').write_text(json.dumps(report,indent=2)+'\n')
 q=base/'NOTES.md'; text=q.read_text(); assert heading not in text; q.write_text(text+note)
 q=base/'PLAN.md'; lines=q.read_text().splitlines()
 for i,line in enumerate(lines):
  if line.startswith('## Phase 3 '):
   lines[i]='## Phase 3 — macOS services, graphics and desktop [Catalina desktop/CotEditor verified. Monterey: DER, Intel render-port and Bluetooth controller gates fixed; genuine loginwindow connects, AVX enabled. Bluetooth reaches keychain operations; genuine secd cannot connect to absent AppleKeyStore. A single-storage-provider cache links and awaits native test. Gray frame/beachball, no Monterey desktop/input/app acceptance. Sleep/resume unsupported.]'; break
 q.write_text('\n'.join(lines)+'\n')
print('Recorded genuine Bluetooth runtime and current keychain failure')
