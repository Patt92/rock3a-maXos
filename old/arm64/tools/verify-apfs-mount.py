#!/usr/bin/env python3
"""Mount Big Sur APFS System volume read-only and verify SystemVersion.plist."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import time

ROOT = Path('/mnt/build/ravynOS')
ARM = ROOT / 'arm64'
TOOLS = ARM / 'tools'
LOGS = ARM / 'logs'
IMAGES = ARM / 'images'
RAW_DISK = IMAGES / 'install-target.raw'
CONTROL = TOOLS / 'arm-graphics-console-control.py'
RUNNER = TOOLS / 'run-arm-graphics-console.py'

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--profile', required=True)
parser.add_argument('--name', required=True)
options = parser.parse_args()
for name in (options.profile, options.name):
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]*', name):
        parser.error("names must contain only letters, digits, underscores, or hyphens")
PROFILE = IMAGES / options.profile
SESSION = options.name
if not PROFILE.is_dir():
    parser.error(f'profile does not exist: {PROFILE}')
if not RAW_DISK.is_file():
    parser.error(f'target disk does not exist: {RAW_DISK}')
if any(LOGS.glob(f'{SESSION}-*')):
    parser.error(f'session already has evidence: {SESSION}')


def start_vm(session, seconds=600):
    cmd = [
        'python3', str(RUNNER),
        '--name', session,
        '--profile', str(PROFILE),
        '--disk', str(RAW_DISK),
        '--snapshot',
        '--seconds', str(seconds),
        '--vnc-display', '202',
    ]
    host_log = LOGS / f'{session}-runner-host.txt'
    with host_log.open('w') as out:
        proc = subprocess.Popen(cmd, stdout=out, stderr=subprocess.STDOUT)
    print(f"[{session}] Started QEMU runner PID {proc.pid}", flush=True)
    return proc

def wait_for_prompt(session, proc, timeout=180):
    deadline = time.monotonic() + timeout
    raw_file = LOGS / f'{session}-serial.raw'
    print(f"[{session}] Waiting for guest root prompt 'RAVYN-RECOVERY>'...", flush=True)
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f"[{session}] QEMU runner exited prematurely with code {proc.returncode}")
        if raw_file.exists():
            content = raw_file.read_bytes().decode(errors='replace')
            if re.search(r'^panic\(cpu ', content, re.MULTILINE):
                raise RuntimeError(f"[{session}] Kernel panicked before the Recovery shell")
            if 'RAVYN-RECOVERY>' in content:
                print(f"[{session}] Guest root prompt reached!", flush=True)
                time.sleep(2)
                return True
        time.sleep(1)
    raise TimeoutError(f"[{session}] Timed out waiting for guest root prompt after {timeout}s")

def send_guest_command(session, label, command, timeout=30):
    marker = f'RVN_APFS_{label}_DONE'
    cmd_file = LOGS / f'{session}-{label}-cmd.txt'
    cmd_file.write_text(command + '; echo ' + marker + '\n')
    ctl_cmd = [
        'python3', str(CONTROL),
        '--name', session,
        '--send-file', str(cmd_file),
        '--expect', marker,
        '--reply-timeout', str(timeout),
    ]
    r = subprocess.run(ctl_cmd, capture_output=True, text=True, check=True)
    res = json.loads(r.stdout)
    assert res.get('expected_output_seen'), f"[{session}:{label}] Expected marker {marker} not seen: {res.get('reply')}"
    reply = res.get('reply', '').replace('\r', '')
    (LOGS / f'{session}-{label}-result.txt').write_text(reply)
    return reply

def capture_screenshot(session, filename):
    out_path = LOGS / filename
    if out_path.exists():
        out_path.unlink()
    ppm = out_path.with_suffix('.ppm')
    if ppm.exists():
        ppm.unlink()
    ctl_cmd = [
        'python3', str(CONTROL),
        '--name', session,
        '--screenshot', str(out_path),
    ]
    try:
        subprocess.run(ctl_cmd, capture_output=True, text=True, timeout=10, check=True)
        print(f"[{session}] Captured screenshot to {out_path}", flush=True)
        return out_path
    except Exception as e:
        print(f"[{session}] Failed to capture screenshot: {e}", flush=True)
        return None

def quit_vm(session, proc, timeout=15):
    print(f"[{session}] Sending QMP quit...", flush=True)
    try:
        ctl_cmd = ['python3', str(CONTROL), '--name', session, '--quit']
        subprocess.run(ctl_cmd, capture_output=True, text=True, timeout=10)
    except Exception as exc:
        print(f"[{session}] QMP quit exception: {exc}", flush=True)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            print(f"[{session}] QEMU exited cleanly with code {proc.returncode}", flush=True)
            return proc.returncode
        time.sleep(0.5)
    print(f"[{session}] Terminating PID {proc.pid}", flush=True)
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
    return proc.returncode

def main():
    report = {
        'session': SESSION,
        'timestamp': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'profile': str(PROFILE),
        'disk': str(RAW_DISK),
        'snapshot_mode': True,
    }

    proc = start_vm(SESSION, seconds=600)
    try:
        wait_for_prompt(SESSION, proc, timeout=180)

        # 1. Check APFS initialization in serial log
        raw_log = (LOGS / f'{SESSION}-serial.raw').read_text(errors='replace')
        apfs_init_markers = [
            'RAVYN_APFS: Preparing native Big Sur APFS provider...',
            'RAVYN_APFS: Running IOKit and Filter static initializers...',
            'RAVYN_APFS: postModLoad returned 0x0',
            'RAVYN_APFS: Starting APFS kmod...',
            'RAVYN_APFS: apfs_module_start returned 0',
        ]
        init_status = {}
        for marker in apfs_init_markers:
            found = marker in raw_log
            init_status[marker] = found
            print(f"[INIT] {marker}: {'FOUND' if found else 'MISSING'}", flush=True)
        m = re.search(r'RAVYN_APFS: Signed (\d+) PAC fixups', raw_log)
        if m:
            print(f"[INIT] RAVYN_APFS: Signed {m.group(1)} PAC fixups: FOUND", flush=True)
            init_status['signed_pac_fixups'] = int(m.group(1))
        report['apfs_init'] = init_status

        # 2. Check disk detection in guest
        print(f"[{SESSION}] Querying disk devices in guest...", flush=True)
        out_disks = send_guest_command(SESSION, 'disks', 'ls -la /dev/disk* /dev/rdisk*')
        print(out_disks, flush=True)
        report['device_nodes'] = out_disks

        # Prepare mount point and probe APFS
        print(f"[{SESSION}] Creating mount point...", flush=True)
        send_guest_command(SESSION, 'mkdir', 'mkdir -p /Volumes/TargetSystem')

        print(f"[{SESSION}] Triggering APFS probe...", flush=True)
        out_probe = send_guest_command(SESSION, 'probe', '/System/Library/Filesystems/apfs.fs/Contents/Resources/apfs.util -p disk0s2')
        print(out_probe, flush=True)
        report['apfs_util_probe'] = out_probe

        print(f"[{SESSION}] Querying disk devices after probe...", flush=True)
        out_disks_after = send_guest_command(SESSION, 'disks2', 'ls -la /dev/disk* /dev/rdisk*')
        print(out_disks_after, flush=True)
        report['device_nodes_after'] = out_disks_after

        # Mount APFS System Volume
        print(f"[{SESSION}] Mounting APFS volume...", flush=True)
        mount_cmd = (
            '/System/Library/Filesystems/apfs.fs/Contents/Resources/mount_apfs -o ro /dev/disk1s1 /Volumes/TargetSystem || '
            '/System/Library/Filesystems/apfs.fs/Contents/Resources/mount_apfs -o ro /dev/disk0s2s1 /Volumes/TargetSystem'
        )
        out_mount = send_guest_command(SESSION, 'mount', mount_cmd)
        print(out_mount, flush=True)
        report['mount_output'] = out_mount

        # Check df and mount table
        out_df = send_guest_command(SESSION, 'df', 'df -h')
        print(out_df, flush=True)
        report['df'] = out_df

        # Read SystemVersion.plist
        print(f"[{SESSION}] Reading SystemVersion.plist...", flush=True)
        out_plist = send_guest_command(SESSION, 'sysversion',
            'cat /Volumes/TargetSystem/System/Library/CoreServices/SystemVersion.plist')
        print(out_plist, flush=True)
        report['system_version_plist'] = out_plist

        # Run broader diagnostics after attempting the mount.
        print(f"[{SESSION}] Querying diskutil list in guest...", flush=True)
        out_diskutil = send_guest_command(SESSION, 'diskutil', '/usr/sbin/diskutil list')
        print(out_diskutil, flush=True)
        report['diskutil_list'] = out_diskutil

        print(f"[{SESSION}] Querying ioreg for AppleAPFSContainer...", flush=True)
        out_ioreg = send_guest_command(SESSION, 'ioreg', 'ioreg -c AppleAPFSContainer -c AppleAPFSContainerScheme -c AppleAPFSVolumeBSDClient')
        print(out_ioreg[:500], flush=True)
        report['ioreg_apfs'] = out_ioreg

        # 8. Capture screenshot
        capture_screenshot(SESSION, f'{SESSION}-screenshot.png')

        success = (
            re.search(r'^/dev/\S+\s+.*\s/Volumes/TargetSystem$', out_df, re.MULTILINE) is not None
            and re.search(r'<key>ProductBuildVersion</key>\s*<string>20G165</string>', out_plist) is not None
        )
        report['success'] = success
        print(f"[{SESSION}] Verification completed with success={success}", flush=True)

    except Exception as exc:
        report['success'] = False
        report['error'] = str(exc)
    finally:
        report['qemu_exit'] = quit_vm(SESSION, proc)
        report_path = LOGS / f'{SESSION}-report.json'
        report_path.write_text(json.dumps(report, indent=2) + '\n')
        print(f"Wrote report to {report_path}", flush=True)
    return 0 if report.get('success') and report['qemu_exit'] == 0 else 1

if __name__ == '__main__':
    raise SystemExit(main())
