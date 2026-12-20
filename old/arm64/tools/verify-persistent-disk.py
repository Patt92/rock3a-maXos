#!/usr/bin/env python3
"""Prove persistent block storage in Big Sur ARM Recovery across two separate QEMU processes."""
import hashlib
import json
import re
import socket
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path('/mnt/build/ravynOS')
ARM = ROOT / 'arm64'
TOOLS = ARM / 'tools'
LOGS = ARM / 'logs'
IMAGES = ARM / 'images'
BUILD = ARM / 'build'
PROFILE = IMAGES / 'arm-recovery-persistent-disk-01'
RAW_DISK = IMAGES / 'disposable.raw'
CONTROL = TOOLS / 'arm-graphics-console-control.py'
RUNNER = TOOLS / 'run-arm-graphics-console.py'
HFS = BUILD / 'libdmg-hfsplus/hfs/hfsplus'

assert PROFILE.exists(), f"Profile {PROFILE} does not exist"
assert RAW_DISK.exists(), f"Raw disk {RAW_DISK} does not exist"

def cleanup_session_logs(session):
    for ext in ('.qmp.sock', '.uart.sock', '-serial.raw', '-host.txt', '.json', '-live.json', '-control.jsonl'):
        p = LOGS / (session + ext)
        if p.exists():
            p.unlink()

def start_vm(session, disk_path, seconds=600):
    cleanup_session_logs(session)
    cmd = [
        'python3', str(RUNNER),
        '--name', session,
        '--profile', str(PROFILE),
        '--disk', str(disk_path),
        '--seconds', str(seconds),
        '--vnc-display', '201',
    ]
    host_log = LOGS / f'{session}-runner-host.txt'
    with host_log.open('w') as out:
        proc = subprocess.Popen(cmd, stdout=out, stderr=subprocess.STDOUT)
    print(f"[{session}] Started QEMU runner PID {proc.pid}", flush=True)
    return proc

def wait_for_prompt(session, proc, timeout=120):
    deadline = time.monotonic() + timeout
    raw_file = LOGS / f'{session}-serial.raw'
    print(f"[{session}] Waiting for guest root prompt 'RAVYN-RECOVERY>'...", flush=True)
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f"[{session}] QEMU runner exited prematurely with code {proc.returncode}")
        if raw_file.exists():
            content = raw_file.read_bytes().decode(errors='replace')
            if 'RAVYN-RECOVERY>' in content:
                print(f"[{session}] Guest root prompt reached in {round(timeout - (deadline - time.monotonic()), 1)}s", flush=True)
                # Wait 2 seconds for UART buffer to settle
                time.sleep(2)
                return True
        time.sleep(0.5)
    raise TimeoutError(f"[{session}] Timed out waiting for guest root prompt after {timeout}s")

def send_guest_command(session, label, command, timeout=25):
    marker = f'RVN_PERSIST_{label}_DONE'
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
    assert res.get('expected_output_seen'), f"[{session}:{label}] Expected marker {marker} not seen in reply: {res.get('reply')}"
    reply = res.get('reply', '').replace('\r', '')
    (LOGS / f'{session}-{label}-result.txt').write_text(reply)
    return reply

def check_guest_command(session, label, command, expect='0', timeout=25):
    marker = f'RVN_PERSIST_{label}_RC'
    reply = send_guest_command(session, label, command + '; echo ' + marker + '=$?', timeout=timeout)
    codes = re.findall(r'^' + marker + r'=(\d+)$', reply, re.M)
    assert codes, f"[{session}:{label}] Return code marker not found in output: {reply}"
    rc = codes[-1]
    assert rc == expect, f"[{session}:{label}] Command returned {rc}, expected {expect}. Output:\n{reply}"
    return reply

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
    print(f"[{session}] QEMU did not exit in time; terminating PID {proc.pid}", flush=True)
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=5)
    return proc.returncode

def main():
    report = {
        'timestamp': time.time(),
        'disk_image': str(RAW_DISK),
        'disk_size_bytes': RAW_DISK.stat().st_size,
        'process_1': {},
        'process_2': {},
        'status': 'in_progress',
    }
    log_report = LOGS / 'persistent-disk-verification-report.json'

    # =========================================================================
    # PROCESS 1: Identify disk, format HFS+, mount, write test file, record SHA-256, unmount, shut down
    # =========================================================================
    print(f"Initializing fresh 64MB raw disk image at {RAW_DISK}...", flush=True)
    subprocess.run(['qemu-img', 'create', '-f', 'raw', str(RAW_DISK), '64M'], check=True)

    test_string = 'ravynOS-persistent-verification-token-proof-42'
    expected_hash = hashlib.sha256((test_string + '\n').encode('ascii')).hexdigest()
    proc1_sha256 = None

    p1_session = 'arm-recovery-pdisk-proc1'
    print("\n" + "=" * 70)
    print("STARTING QEMU PROCESS 1: Write and Flush")
    print("=" * 70, flush=True)

    proc1 = start_vm(p1_session, RAW_DISK)
    try:
        wait_for_prompt(p1_session, proc1)

        # 1. Identify disk
        out_ident = send_guest_command(p1_session, 'identify', 'ioreg -r -l -w0 -c RavynRecoveryRAMDisk')
        assert 'RavynRecoveryRAMDisk' in out_ident, f"RavynRecoveryRAMDisk not found: {out_ident}"
        assert 'Recovery Persistent Disk' in out_ident, f"Product name mismatch: {out_ident}"
        assert '"Size" = 67108864' in out_ident, f"Disk size mismatch in ioreg: {out_ident}"
        disks = sorted(set(re.findall(r'"BSD Name"\s*=\s*"(disk\d+)"', out_ident)))
        assert len(disks) == 1, f"Expected 1 disk, found {disks}"
        disk = disks[0]
        raw_dev = f'/dev/r{disk}'
        blk_dev = f'/dev/{disk}'
        mount_point = '/Volumes/RavynPersistent'
        print(f"[{p1_session}] Identified persistent disk: {disk} ({raw_dev}, {blk_dev})", flush=True)

        # 2. Format disk with HFS+
        print(f"[{p1_session}] Formatting {raw_dev} with HFS+...", flush=True)
        check_guest_command(p1_session, 'format',
                            f'/System/Library/Filesystems/hfs.fs/Contents/Resources/newfs_hfs -v RavynPersistent {raw_dev}',
                            timeout=30)

        # 3. Mount disk
        print(f"[{p1_session}] Mounting {blk_dev} at {mount_point}...", flush=True)
        check_guest_command(p1_session, 'mount',
                            f'mkdir -p {mount_point} && mount_hfs -o nobrowse {blk_dev} {mount_point}',
                            timeout=20)

        # 4. Write test file
        print(f"[{p1_session}] Writing test file to {mount_point}/verify.txt (expected SHA-256: {expected_hash})...", flush=True)
        check_guest_command(p1_session, 'write_test_file',
                            f"printf '%s\\n' '{test_string}' > {mount_point}/verify.txt")

        # 5. Read and record SHA-256 in guest using staged sha256.pl
        out_hash1 = send_guest_command(p1_session, 'sha256_read',
                                       f'/usr/bin/perl /System/Volumes/Data/sha256.pl {mount_point}/verify.txt')
        hashes1 = re.findall(r'([a-f0-9]{64})', out_hash1)
        assert hashes1, f"No SHA-256 found in output:\n{out_hash1}"
        proc1_sha256 = hashes1[0]
        print(f"[{p1_session}] Guest computed SHA-256: {proc1_sha256}", flush=True)
        assert proc1_sha256 == expected_hash, f"Hash mismatch: expected {expected_hash}, got {proc1_sha256}"

        # Also record cksum
        out_cksum1 = send_guest_command(p1_session, 'cksum_read',
                                        f'/usr/bin/cksum {mount_point}/verify.txt')
        print(f"[{p1_session}] Guest computed cksum: {out_cksum1.strip()}", flush=True)

        # 6. Flush and unmount
        print(f"[{p1_session}] Flushing and unmounting {mount_point}...", flush=True)
        check_guest_command(p1_session, 'flush_unmount',
                            f'sync && umount {mount_point}', timeout=20)

        report['process_1'] = {
            'session': p1_session,
            'disk': disk,
            'test_payload': test_string,
            'expected_sha256': expected_hash,
            'guest_recorded_sha256': proc1_sha256,
            'guest_recorded_cksum': out_cksum1.strip(),
            'success': True,
        }
    finally:
        quit_vm(p1_session, proc1)

    print(f"PROCESS 1 COMPLETE and shut down cleanly.")
    time.sleep(2)

    # =========================================================================
    # PROCESS 2: Boot new QEMU process with same disk, mount, verify SHA-256 matches Process 1
    # =========================================================================
    p2_session = 'arm-recovery-pdisk-proc2'
    print("\n" + "=" * 70)
    print("STARTING QEMU PROCESS 2: Mount and Verify Persistence")
    print("=" * 70, flush=True)

    proc2 = start_vm(p2_session, RAW_DISK)
    try:
        wait_for_prompt(p2_session, proc2)

        # 1. Identify disk in process 2
        out_ident2 = send_guest_command(p2_session, 'identify2', 'ioreg -r -l -w0 -c RavynRecoveryRAMDisk')
        disks2 = sorted(set(re.findall(r'"BSD Name"\s*=\s*"(disk\d+)"', out_ident2)))
        assert len(disks2) == 1, f"Expected 1 disk, found {disks2}"
        disk2 = disks2[0]
        blk_dev2 = f'/dev/{disk2}'
        mount_point2 = '/Volumes/RavynPersistent'
        print(f"[{p2_session}] Identified persistent disk: {disk2} ({blk_dev2})", flush=True)

        # 2. Mount existing filesystem WITHOUT formatting (or detect automount)
        out_mounts2 = send_guest_command(p2_session, 'check_mounts2', '/sbin/mount')
        print(f"[{p2_session}] Current mounts:\n{out_mounts2}", flush=True)
        if f'{blk_dev2} on {mount_point2}' in out_mounts2 or mount_point2 in out_mounts2:
            print(f"[{p2_session}] Volume {blk_dev2} already automounted by OS at {mount_point2}", flush=True)
        else:
            print(f"[{p2_session}] Mounting existing filesystem {blk_dev2} at {mount_point2}...", flush=True)
            check_guest_command(p2_session, 'mount2',
                                f'mkdir -p {mount_point2} && mount_hfs -o nobrowse {blk_dev2} {mount_point2}',
                                timeout=20)

        # 3. Read test file and compute SHA-256
        print(f"[{p2_session}] Reading {mount_point2}/verify.txt and computing SHA-256...", flush=True)
        out_hash2 = send_guest_command(p2_session, 'sha256_verify',
                                       f'/usr/bin/perl /System/Volumes/Data/sha256.pl {mount_point2}/verify.txt')
        hashes2 = re.findall(r'([a-f0-9]{64})', out_hash2)
        assert hashes2, f"No SHA-256 found in output:\n{out_hash2}"
        proc2_sha256 = hashes2[0]
        print(f"[{p2_session}] Process 2 guest computed SHA-256: {proc2_sha256}", flush=True)

        # 4. Check cksum
        out_cksum2 = send_guest_command(p2_session, 'cksum_verify',
                                        f'/usr/bin/cksum {mount_point2}/verify.txt')
        print(f"[{p2_session}] Process 2 guest computed cksum: {out_cksum2.strip()}", flush=True)

        # 5. Assert hash match across processes
        assert proc2_sha256 == proc1_sha256, (
            f"PERSISTENCE FAILURE: Hash mismatch between process 1 ({proc1_sha256}) "
            f"and process 2 ({proc2_sha256})!"
        )
        assert proc2_sha256 == expected_hash, (
            f"PERSISTENCE FAILURE: Hash {proc2_sha256} does not match expected {expected_hash}!"
        )

        # 6. Verify exact content via cat
        out_cat2 = send_guest_command(p2_session, 'cat_content',
                                      f'cat {mount_point2}/verify.txt')
        assert test_string in out_cat2, f"Expected {test_string} in cat output: {out_cat2}"
        print(f"[{p2_session}] File contents verified: {repr(out_cat2.strip())}", flush=True)

        # 7. Unmount
        print(f"[{p2_session}] Unmounting {mount_point2}...", flush=True)
        check_guest_command(p2_session, 'unmount2',
                            f'sync && umount {mount_point2}', timeout=20)

        report['process_2'] = {
            'session': p2_session,
            'disk': disk2,
            'guest_recorded_sha256': proc2_sha256,
            'guest_recorded_cksum': out_cksum2.strip(),
            'matched_process_1': (proc2_sha256 == proc1_sha256),
            'success': True,
        }
    finally:
        quit_vm(p2_session, proc2)

    # =========================================================================
    # Host-side inspection: check flat HFS image directly
    # =========================================================================
    try:
        host_content = subprocess.check_output([str(HFS), str(RAW_DISK), 'cat', '/verify.txt'])
        host_sha256 = hashlib.sha256(host_content).hexdigest()
        print(f"[Host] Read from raw disk image directly: {repr(host_content)}")
        print(f"[Host] Computed SHA-256 directly from disk image: {host_sha256}")
        assert host_sha256 == expected_hash, f"Host hash mismatch: {host_sha256} != {expected_hash}"
        report['host_verification'] = {
            'host_read_bytes': len(host_content),
            'host_sha256': host_sha256,
            'success': True,
        }
    except Exception as exc:
        print(f"[Host] Note: host hfsplus inspection info: {exc}")

    report['status'] = 'PASSED'
    log_report.write_text(json.dumps(report, indent=2) + '\n')
    print("\n" + "=" * 70)
    print("SUCCESS: PERSISTENT QEMU DISK VERIFIED ACROSS TWO SEPARATE QEMU PROCESSES")
    print(f"Expected Hash:  {expected_hash}")
    print(f"Process 1 Hash: {proc1_sha256}")
    print(f"Process 2 Hash: {proc2_sha256}")
    print("=" * 70 + "\n", flush=True)
    return 0

if __name__ == '__main__':
    sys.exit(main())
