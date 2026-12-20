#!/usr/bin/env python3
"""Drive macOS Big Sur 11.6 ARM Recovery installer onto APFS target disk in QEMU."""
import hashlib
import json
import os
from pathlib import Path
from PIL import Image
import re
import socket
import subprocess
import sys
import time
import shutil

ROOT = Path("/mnt/build/ravynOS")
ARM = ROOT / "arm64"
TOOLS = ARM / "tools"
LOGS = ARM / "logs"
IMAGES = ARM / "images"
PROFILE = IMAGES / "arm-recovery-installer-01"
RAW_DISK = IMAGES / "install-target.raw"
CONTROL = TOOLS / "arm-graphics-console-control.py"
RUNNER = TOOLS / "run-arm-graphics-console.py"
SESSION = "arm-bigsur-install-run-02"
WINDOWS_ARTIFACTS = Path("/mnt/c/Users/Whoever/.gemini/antigravity/brain/13af5d95-bcba-4773-b38b-4416877ba545")

assert PROFILE.exists(), f"Profile {PROFILE} does not exist"
assert RAW_DISK.exists(), f"Raw disk {RAW_DISK} does not exist"

def cleanup_session_logs(session):
    for ext in (".qmp.sock", ".uart.sock", "-serial.raw", "-host.txt", ".json", "-live.json", "-control.jsonl"):
        p = LOGS / (session + ext)
        if p.exists():
            try:
                p.unlink()
            except OSError:
                pass

def start_vm(session, disk_path, seconds=3600):
    cleanup_session_logs(session)
    cmd = [
        "python3", str(RUNNER),
        "--name", session,
        "--profile", str(PROFILE),
        "--disk", str(disk_path),
        "--seconds", str(seconds),
        "--vnc-display", "206",
    ]
    host_log = LOGS / f"{session}-runner-host.txt"
    with host_log.open("w") as out:
        proc = subprocess.Popen(cmd, stdout=out, stderr=subprocess.STDOUT)
    print(f"[{session}] Started QEMU runner PID {proc.pid}", flush=True)
    return proc

def wait_for_prompt(session, proc, timeout=300):
    deadline = time.monotonic() + timeout
    raw_file = LOGS / f"{session}-serial.raw"
    print(f"[{session}] Waiting for guest root prompt 'RAVYN-RECOVERY>'...", flush=True)
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f"[{session}] QEMU runner exited prematurely with code {proc.returncode}")
        if raw_file.exists():
            content = raw_file.read_bytes().decode(errors="replace")
            if "RAVYN-RECOVERY>" in content:
                print(f"[{session}] Guest root prompt reached in {round(timeout - (deadline - time.monotonic()), 1)}s", flush=True)
                time.sleep(2)
                return True
        time.sleep(1.0)
    raise TimeoutError(f"[{session}] Timed out waiting for guest root prompt after {timeout}s")

def wait_for_aqua(session, proc, timeout=180):
    deadline = time.monotonic() + timeout
    raw_file = LOGS / f"{session}-serial.raw"
    print(f"[{session}] Waiting for guest Aqua session establishment...", flush=True)
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f"[{session}] QEMU runner exited prematurely with code {proc.returncode}")
        if raw_file.exists():
            content = raw_file.read_bytes().decode(errors="replace")
            if "Aqua session established." in content:
                print(f"[{session}] Aqua session established!", flush=True)
                time.sleep(2)
                return True
        time.sleep(1.0)
    print(f"[{session}] Warning: Aqua session established not seen in {timeout}s", flush=True)
    return False

def send_guest_command(session, label, command, timeout=30):
    marker = f"RVN_INST_{label}_DONE"
    cmd_file = LOGS / f"{session}-{label}-cmd.txt"
    cmd_file.write_text(command + "; echo " + marker + "\n")
    ctl_cmd = [
        "python3", str(CONTROL),
        "--name", session,
        "--send-file", str(cmd_file),
        "--expect", marker,
        "--reply-timeout", str(timeout),
    ]
    r = subprocess.run(ctl_cmd, capture_output=True, text=True, check=True)
    res = json.loads(r.stdout)
    reply = res.get("reply", "").replace("\r", "")
    (LOGS / f"{session}-{label}-result.txt").write_text(reply)
    return reply

def take_screenshot(session, filename, copy_to_artifacts=True):
    path = LOGS / filename
    if path.exists():
        path.unlink()
    ppm = path.with_suffix(".ppm")
    if ppm.exists():
        ppm.unlink()
    ctl_cmd = [
        "python3", str(CONTROL),
        "--name", session,
        "--screenshot", str(path),
    ]
    subprocess.run(ctl_cmd, capture_output=True, text=True, check=True)
    print(f"[{session}] Captured screenshot: {path} ({path.stat().st_size} bytes)", flush=True)
    if copy_to_artifacts and WINDOWS_ARTIFACTS.exists():
        try:
            art_dest = WINDOWS_ARTIFACTS / filename
            shutil.copyfile(path, art_dest)
            print(f"[{session}] Copied to artifacts: {art_dest}", flush=True)
        except Exception as exc:
            print(f"[{session}] Warning copying to artifacts: {exc}", flush=True)
    return path

def click_coords(session, label, x, y):
    print(f"[{session}] Clicking at ({x}, {y}) via GUI pointer probe...", flush=True)
    send_guest_command(session, f"prep_click_{label}", "rm -f /tmp/click_result.txt /tmp/click_coords.txt /tmp/click_stderr.txt", timeout=10)
    cmd = f'printf "%s %s\\n" {x} {y} > /tmp/click_coords.txt && launchctl kickstart -p gui/0/org.ravynlab.pointer-click'
    send_guest_command(session, f"click_{label}", cmd, timeout=15)
    # Poll for /tmp/click_result.txt to appear and contain RVN_POINTER
    for attempt in range(8):
        time.sleep(1.0)
        res = send_guest_command(session, f"click_res_{label}_{attempt}", "cat /tmp/click_result.txt 2>/dev/null || cat /tmp/click_stderr.txt 2>/dev/null || true", timeout=10)
        if "RVN_POINTER" in res:
            print(f"[{session}] Click result on attempt {attempt+1}: {res.strip()}", flush=True)
            return res.strip()
    print(f"[{session}] Click result (final): {res.strip()}", flush=True)
    return res.strip()

def quit_vm(session, proc, timeout=15):
    print(f"[{session}] Sending QMP quit...", flush=True)
    try:
        ctl_cmd = ["python3", str(CONTROL), "--name", session, "--quit"]
        subprocess.run(ctl_cmd, capture_output=True, text=True, timeout=10)
    except Exception as exc:
        print(f"[{session}] QMP quit exception: {exc}", flush=True)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            print(f"[{session}] QEMU exited cleanly with code {proc.returncode}", flush=True)
            return proc.returncode
        time.sleep(0.5)
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=5)
    return proc.returncode

def main():
    print("=" * 70)
    print("STARTING BIG SUR INSTALLER RUN 02")
    print(f"Profile: {PROFILE}")
    print(f"Target Disk: {RAW_DISK} ({RAW_DISK.stat().st_size} bytes)")
    print("=" * 70, flush=True)

    proc = start_vm(SESSION, RAW_DISK, seconds=3600)
    try:
        wait_for_prompt(SESSION, proc, timeout=300)

        # 1. Inspect storage devices
        print("\n--- Inspecting Storage Devices ---", flush=True)
        out_ioreg = send_guest_command(SESSION, "ioreg_disks", "ioreg -r -l -w0 -c RavynRecoveryRAMDisk")
        print(f"I/O Kit Storage:\n{out_ioreg}", flush=True)

        out_diskutil = send_guest_command(SESSION, "diskutil_list", "diskutil list")
        print(f"diskutil list:\n{out_diskutil}", flush=True)

        # 2. Format target disk as APFS with GPT partition map
        print("\n--- Partitioning Target Disk as GPT APFS ---", flush=True)
        out_part = send_guest_command(SESSION, "partition_apfs",
                                      'diskutil partitionDisk /dev/disk0 GPT APFS "Macintosh HD" 0b',
                                      timeout=120)
        print(f"Partition result:\n{out_part}", flush=True)

        out_diskutil2 = send_guest_command(SESSION, "diskutil_list_after", "diskutil list")
        print(f"diskutil list after partitioning:\n{out_diskutil2}", flush=True)

        out_apfs = send_guest_command(SESSION, "apfs_list", "diskutil apfs list")
        print(f"diskutil apfs list:\n{out_apfs}", flush=True)

        # 3. Wait for Aqua session establishment before kickstarting UI
        print("\n--- Waiting for Aqua Session ---", flush=True)
        wait_for_aqua(SESSION, proc, timeout=180)
        time.sleep(15)

        # 4. Check initial UI state (Language Chooser)
        print("\n--- Inspecting Screen State (Language Chooser) ---", flush=True)
        take_screenshot(SESSION, f"{SESSION}-00-lang-chooser.png")

        # In Language Chooser, click right arrow at (880, 654)
        print("\n--- Dismissing Language Chooser (Clicking right arrow at 880, 654) ---", flush=True)
        click_coords(SESSION, "dismiss_lang", 880, 654)
        time.sleep(15)

        take_screenshot(SESSION, f"{SESSION}-00b-after-lang.png")

        # 5. Launch / Kickstart the Installer UI
        print("\n--- Launching Installer UI ---", flush=True)
        out_ui = send_guest_command(SESSION, "launch_ui",
                                    "launchctl kickstart gui/0/org.ravynlab.recovery-ui",
                                    timeout=30)
        print(f"UI launch output:\n{out_ui}", flush=True)

        # Wait 30s for InstallAssistant window to render
        print("\n--- Waiting for InstallAssistant window to render ---", flush=True)
        time.sleep(30)
        shot1 = take_screenshot(SESSION, f"{SESSION}-01-welcome.png")

        # 6. Click Continue on Welcome Screen (512, 634)
        print("\n--- Clicking Continue Button on Welcome Screen (512, 634) ---", flush=True)
        click_coords(SESSION, "continue", 512, 634)
        time.sleep(15)

        # 7. Wait for License Agreement screen
        print("\n--- License Agreement Screen ---", flush=True)
        shot2 = take_screenshot(SESSION, f"{SESSION}-02-license.png")

        print("Clicking Agree at (560, 635)...", flush=True)
        click_coords(SESSION, "agree", 560, 635)
        time.sleep(10)

        shot2b = take_screenshot(SESSION, f"{SESSION}-02b-after-agree.png")

        # Confirmation sheet Agree button (centered at 560, 430)
        print("Clicking confirmation sheet Agree button at (560, 430)...", flush=True)
        click_coords(SESSION, "agree_confirm", 560, 430)
        time.sleep(10)

        # 8. Target selection screen
        print("\n--- Target Selection Screen ---", flush=True)
        shot3 = take_screenshot(SESSION, f"{SESSION}-03-target-selection.png")

        print("Clicking target disk 'Macintosh HD' at (512, 380)...", flush=True)
        click_coords(SESSION, "select_target_disk", 512, 380)
        time.sleep(5)

        shot3b = take_screenshot(SESSION, f"{SESSION}-03b-target-selected.png")

        print("Clicking Install/Continue button at (512, 635)...", flush=True)
        click_coords(SESSION, "install_continue", 512, 635)
        time.sleep(15)

        # 9. Monitor installation progress
        print("\n--- Monitoring Installation Progress ---", flush=True)
        last_log_hash = ""
        for check in range(90):
            time.sleep(30)
            shot_prog = take_screenshot(SESSION, f"{SESSION}-progress-{check+1:02d}.png", copy_to_artifacts=((check % 4) == 0))
            out_log = send_guest_command(SESSION, f"install_log_{check+1}",
                                         "tail -n 25 /var/log/install.log 2>/dev/null || cat /tmp/install.log 2>/dev/null || true",
                                         timeout=15)
            log_clean = out_log.strip()
            cur_hash = hashlib.sha256(log_clean.encode()).hexdigest()
            if cur_hash != last_log_hash:
                print(f"[Check {check+1}/90, {check*0.5:.1f}m] Install log updated:\n{log_clean}", flush=True)
                last_log_hash = cur_hash
            else:
                print(f"[Check {check+1}/90, {check*0.5:.1f}m] Waiting for progress...", flush=True)

            if "Installation Successful" in out_log or "Target is now bootable" in out_log or "OSInstallComplete" in out_log or "Install phase 1 complete" in out_log:
                print("\n*** INSTALLATION COMPLETED! ***", flush=True)
                break

        time.sleep(5)
        send_guest_command(SESSION, "sync", "sync; sync", timeout=15)
        shot4 = take_screenshot(SESSION, f"{SESSION}-04-install-completion.png")
        print(f"Final installer screenshot: {shot4}", flush=True)

    finally:
        quit_vm(SESSION, proc)

if __name__ == "__main__":
    sys.exit(main())
