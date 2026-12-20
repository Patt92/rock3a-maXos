"""Record actual Monterey password login, desktop interaction and Chess I/O."""
from pathlib import Path
import hashlib
import json
import re
import shutil

r = Path('/mnt/build/ravynOS')
w = Path('/mnt/c/Users/Whoever/Documents/ravynOS')
data = (w / 'logs/monterey-protected-meta-20261025-ai-resume-serial.raw').read_bytes()
text = data.replace(b'\r', b'').decode(errors='replace')
credential = json.loads((w / 'build/private/monterey-lab-account-20261025-ai.json').read_text())
text = text.replace(credential['password'] + 'invalid', '<wrong-generated-password>').replace(credential['password'], '<generated-password>')
ids = ['account_real_password_check', 'account_hash_presence', 'account_hfs_token_configuration', 'account_hfs_set_password', 'account_hfs_real_password_check', 'account_hfs_wrong_password_check', 'account_hfs_od_log', 'account_sessions_list', 'account_switch_existing259', 'account_post_auth_state', 'account_gui501_agents', 'desktop_setup_persistence_state', 'desktop_chess_saved_file', 'desktop_chess_exit_check', 'desktop_chess_reopen_proof']
blocks = {}
for name in ids:
    matches = list(re.finditer(r'\nRAVYN_CMD_BEGIN:' + re.escape(name) + r'\n(.*?)\nRAVYN_CMD_END:' + re.escape(name) + r' code=(\d+)\n', text, re.S))
    assert len(matches) == 1, name
    blocks[name] = {'exit': int(matches[0][2]), 'output': matches[0][1]}
assert 'REAL_PASSWORD_AUTH_EXIT=11' in blocks['account_real_password_check']['output']
assert 'Does Not Exist' in blocks['account_hash_presence']['output']
assert blocks['account_hfs_token_configuration']['exit'] == 0
assert 'NATIVE_PASSWORD_SET_EXIT=0' in blocks['account_hfs_set_password']['output']
assert 'REAL_PASSWORD_AUTH_EXIT=0' in blocks['account_hfs_real_password_check']['output']
assert 'WRONG_PASSWORD_AUTH_EXIT=10' in blocks['account_hfs_wrong_password_check']['output']
assert 'SecureToken is blocked in AuthenticationAuthority' in blocks['account_hfs_od_log']['output']
assert 'kCGSSessionUserIDKey=501 kCGSSessionUserNameKey=ravynlab kCGSSessionOnConsoleKey=1 kCGSessionLoginDoneKey=1' in blocks['account_post_auth_state']['output']
game_hash = '70037730dbb09fe542495f418388254c4c80fd09c3ad27fbf800343c9cdec924'
assert game_hash in blocks['desktop_chess_saved_file']['output'] and game_hash in blocks['desktop_chess_reopen_proof']['output']
assert '<string>e2e4\ne7e6\n</string>' in blocks['desktop_chess_saved_file']['output']
assert 'CHESS_PROCESS_FILTER_EXIT=1' in blocks['desktop_chess_exit_check']['output']
screens = ['resume-desktop-first', 'finder-menu', 'terminal-resize', 'terminal-avx-corrected', 'system-info', 'system-info-graphics', 'system-info-software', 'chess-open', 'chess-after-move', 'chess-save-name', 'chess-saved', 'chess-quit', 'chess-reopened']
screens = ['monterey-protected-meta-20261025-ai-' + name + '.png' for name in screens]
hashes = {name: hashlib.sha256((w / 'logs' / name).read_bytes()).hexdigest() for name in screens}
report = {
    'status': 'VERIFIED interactive Monterey Finder/Dock desktop; original Chess 3D game, GUI save, exit and restored relaunch.',
    'platform': {'vm': 'monterey-protected-meta-20261025-ai', 'vcpus': 4, 'memory_mib': 4096, 'host': 'Stock Workstation26 EFI other-64, no unlocker or VMware executable changes', 'userspace': 'macOS12.7.6 /21H1320', 'kernel': 'Modified source-built ravyn Darwin19.6.0', 'loader_sha256': '5ec4d859eb11c3b3e34d66e4491c4e0f30f4d5b4e1207d63f6ca2a86912407bd'},
    'account_failure': 'Original Setup Assistant creates UID501/home, but first-user SecureToken auto-grant fails Invalid context on this HFS root and rolls back ShadowHashData. Native dscl correct/wrong passwords both fail MethodNotSupported. Mbsystemadministration then polls missing com.apple.mbuseragent300s; UI reports account creation failed.',
    'account_configuration': {'mechanism': 'Apple-documented per-account AuthenticationAuthority ;DisabledTags;SecureToken, followed by actual dscl password set. Genuine ShadowHash authentication works; wrong password eDSAuthFailed.', 'source': 'https://support.apple.com/guide/deployment/dep24dbdcf9e/web', 'limit': 'APFS SecureToken/FileVault unlock records unsupported on this HFS root. No fake unlock record, authentication result or kernel-policy edit.'},
    'real_login': 'Observed existing session259/root/not logged in; called original one-argument CGSSessionSwitchToSessionID under real setup GUI bootstrap to show its existing login UI. Entered generated password through VNC. Genuine session259 becomes UID501, onConsole1, LoginDone1, gui/501 Aqua ASID100032. No credentials or completion flags written through the session probe.',
    'setup_cookie': 'Original mbsystemadministration logged Setting the MacBuddy Cookie at10:21; native stat confirms .AppleSetupDone timestamp10:21. No manual creation. Its presence preceded the failed password and therefore did not alone prove successful account creation.',
    'interaction': ['Finder Command-N creates window and actual pointer File menu opens.', 'Terminal launches as ravynlab with real zsh. Pointer resizing works.', 'Typed sw_vers and sysctl report12.7.6/21H1320, four CPUs, AVX1=1,AVX2=1; uname reports actual custom Darwin19.6 build.', 'VNC shifted punctuation initially lost Shift; explicit US Shift mapping corrects underscore commands and tilde path. Failed first command screenshot preserved.', 'System Information Hardware/Software/Graphics pages respond to actual clicks; software says Normal boot and Darwin19.6, display1024x768, VMware vendor15ad/device0405,3MiB active framebuffer.', 'Original Chess renders 3D scene; pointer e2e4 and genuine engine e7e6 verified in saved XML/FEN.', 'GUI Save dialog creates1398-byte user-owned .game; independent native read verifies both moves and SHA. Actual Command-Q removes Chess and engine processes. Typed open of saved path relaunches new Chess2538/engine2541 with same position/hash.'],
    'game': {'path': '/Users/ravynlab/Documents/ravynos-monterey-chess-proof.game', 'sha256': game_hash, 'bytes': 1398, 'moves': ['e2e4', 'e7e6'], 'fen': 'rnbqkbnr/pppp1ppp/4p3/8/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2'},
    'limits': ['WindowServer172 runs1 with process -daemon -x; native kernel safeboot0. Normal WindowServer path unverified.', 'SVGA3D off. 3D Chess rendering is verified; hardware acceleration/Metal is not.', 'Native OpenDirectory password check prints an unrelated launchctl Load failed5 before genuine successful auth; not misreported as error-free CLI.', 'Only this4-core desktop session accepted. Cold/native reboot desktop persistence still pending.', 'Downloaded GUI application on Monterey, automatic boot-run-state/NVRAM lifecycle, reproducible packaging and final alternative DE coexistence remain.'],
    'screenshots_sha256': hashes,
    'native_blocks': blocks,
    'live_serial_snapshot_sha256': hashlib.sha256(data).hexdigest(),
    'overall_goal': 'ACTIVE; substantial desktop milestone, not full project completion.',
}
for base in (r, w):
    dest = base / 'logs/monterey-desktop-chess-runtime-20261025-ai.json'
    assert not dest.exists()
    dest.write_text(json.dumps(report, indent=2) + '\n')
for name in screens:
    shutil.copy2(w / 'logs' / name, r / 'logs' / name)
for name in ['setup-account-input-20261025-ai.py', 'queue-lab-account-auth-20261025-ai.py', 'vnc_text.py', 'record-desktop-chess-runtime-20261025-ai.py']:
    shutil.copy2(w / 'tools' / name, r / 'tools' / name)
note = '''

### 2026-10-25 — Real Monterey desktop, password authentication and 3D Chess persistence verified

AI reaches genuine Finder/Dock desktop as ravynlab501 after actual password login. Four CPUs/4GiB, AVX1/2 both1. Terminal accepts typed uname/sw_vers/sysctl, shows custom Darwin19.6 and Monterey12.7.6/21H1320. Finder Command-N/menu clicks and Terminal pointer resizing work. System Information Hardware/Software/Graphics pages respond; software says Normal boot, display1024x768 with VMware15ad:0405 and3MiB active framebuffer. Initial VNC underscore became hyphen; corrected explicit Shift mapping passes actual underscore commands and tilde path. Failed input evidence retained.

Account failure had a precise cause: first-user SecureToken auto-grant tried APFS unlock records on HFS, got Invalid context and rolled back ShadowHashData. Correct and wrong passwords both initially failed MethodNotSupported; setup waited300s for mbuseragent and reported failure. Apple-documented per-account AuthenticationAuthority ;DisabledTags;SecureToken followed by real password set fixes this HFS account: correct native auth0, wrong password eDSAuthFailed10. APFS FileVault/SecureToken remains unsupported; no fake record, policy relaxation or fabricated authentication. Official reference https://support.apple.com/guide/deployment/dep24dbdcf9e/web .

Original setup had already created background login session259, whose automatic authentication failed before password repair. Read-only genuine session query confirms root/not logged in. Native helper requests existing-session switch using original CGSSessionSwitchToSessionID under setup GUI bootstrap; actual login UI appears, generated password typed, genuine session changes to UID501/onConsole1/LoginDone1 and gui/501 Aqua ASID100032. No credential/session-completion flags set by helper. Original mbsystemadministration itself wrote the MacBuddy cookie10:21; stat confirms original .AppleSetupDone timestamp. Its prior existence was not proof of valid password/login. Setup Assistant remains in the background248 session at this checkpoint; no manual setup-completion marker was created.

Original Chess renders its3D board. Mouse e2e4 accepted; real sjeng engine replies e7e6. Genuine Save dialog writes user-owned Documents/ravynos-monterey-chess-proof.game,1398-byte XML with exact two moves and matching FEN. SHA25670037730dbb09fe542495f418388254c4c80fd09c3ad27fbf800343c9cdec924. Command-Q removes Chess/engine; typed open of saved tilde path starts new Chess2538/engine2541 and restores same position/hash. This is functional application/rendering/storage evidence, not merely a desktop screenshot. Optional390MB speech download was cancelled normally. Hardware acceleration/Metal not claimed; SVGA3D off, WindowServer172 remains runs1 with process -daemon -x and kernel safeboot0. SIP remains disabled in this development baseline.

Evidence logs/monterey-desktop-chess-runtime-20261025-ai.json and referenced original screenshots/serial blocks. OpenDirectory debug logging restored to default. Local generated credentials and active queue containing them must be excluded from deliverables. Downloaded Monterey GUI app, cold/native reboot desktop persistence, automatic boot-state/NVRAM lifecycle, Windows/Linux packaging and last-priority alternative DE remain. Overall goal ACTIVE.
'''
for base in (r, w):
    path = base / 'NOTES.md'
    previous = path.read_text()
    assert '### 2026-10-25 — Real Monterey desktop, password authentication' not in previous
    path.write_text(previous + note)
    path = base / 'PLAN.md'
    previous = path.read_text()
    old = next(line for line in previous.splitlines() if line.startswith('## Phase 3 '))
    new = '## Phase 3 — macOS services, graphics and desktop [Catalina desktop/CotEditor verified. Monterey four-core Finder/Dock desktop, genuine password login, Terminal kernel/AVX commands, System Information and Chess3D move/save/quit/restored relaunch VERIFIED. Downloaded Monterey GUI app and cold desktop repeat pending. WindowServer process -x, HFS without APFS SecureToken/FileVault, and unsupported sleep/resume remain limitations. AVX1/2 enabled.]'
    path.write_text(previous.replace(old, new))
print('Recorded genuine Monterey desktop, HFS account authentication and complete Chess save/exit/reopen evidence; goal remains active.')
