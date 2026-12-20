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

ROOT = Path("/mnt/build/ravynOS")
ARM = ROOT / "arm64"
TOOLS = ARM / "tools"
LOGS = ARM / "logs"
IMAGES = ARM / "images"
PROFILE = IMAGES / "arm-recovery-installer-01"
RAW_DISK = IMAGES / "install-target.raw"
CONTROL = TOOLS / "arm-graphics-console-control.py"
RUNNER = TOOLS / "run-arm-graphics-console.py"
SESSION = "arm-bigsur-install-run-01"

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

def start_vm(session, disk_path, seconds=1200):
    cleanup_session_logs(session)
    cmd = [
        "python3", str(RUNNER),
        "--name", session,
        "--profile", str(PROFILE),
        "--disk", str(disk_path),
        "--seconds", str(seconds),
        "--vnc-display", "205",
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

def take_screenshot(session, filename):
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
    return path

def find_primary_button(screenshot_path, y_min=500):
    im = Image.open(screenshot_path).convert("RGB")
    width, height = im.size
    blue_pixels = []
    for y in range(y_min, height):
        for x in range(width):
            r, g, b = im.getpixel((x, y))
            # Apple accent blue: r < 60, g > 80, b > 160
            if r < 60 and g > 80 and b > 160:
                blue_pixels.append((x, y))
    if not blue_pixels:
        return None
    min_x = min(p[0] for p in blue_pixels)
    max_x = max(p[0] for p in blue_pixels)
    min_y = min(p[1] for p in blue_pixels)
    max_y = max(p[1] for p in blue_pixels)
    cx = (min_x + max_x) // 2
    cy = (min_y + max_y) // 2
    print(f"Detected button: bbox=({min_x}, {min_y}, {max_x}, {max_y}), center=({cx}, {cy}), count={len(blue_pixels)}", flush=True)
    return (cx, cy)

def click_coords(session, label, x, y):
    print(f"[{session}] Clicking at ({x}, {y}) via GUI pointer probe...", flush=True)
    cmd = f'printf "%s %s\\n" {x} {y} > /tmp/click_coords.txt && launchctl kickstart -p gui/0/org.ravynlab.pointer-click'
    send_guest_command(session, f"click_{label}", cmd, timeout=15)
    time.sleep(1)
    res = send_guest_command(session, f"click_res_{label}", "cat /tmp/click_result.txt 2>/dev/null || cat /tmp/click_stderr.txt", timeout=10)
    print(f"[{session}] Click result: {res.strip()}", flush=True)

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
    print("STARTING BIG SUR INSTALLER RUN")
    print(f"Profile: {PROFILE}")
    print(f"Target Disk: {RAW_DISK} ({RAW_DISK.stat().st_size} bytes)")
    print("=" * 70, flush=True)

    proc = start_vm(SESSION, RAW_DISK, seconds=1200)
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

        # 4. Launch the Installer UI
        print("\n--- Launching Installer UI ---", flush=True)
        out_ui = send_guest_command(SESSION, "launch_ui",
                                    "launchctl kickstart gui/0/org.ravynlab.recovery-ui",
                                    timeout=30)
        print(f"UI launch output:\n{out_ui}", flush=True)

        # 5. Poll for InstallAssistant Welcome screen
        print("\n--- Waiting for InstallAssistant window to render ---", flush=True)
        shot1 = None
        for i in range(15):
            time.sleep(15)
            shot1 = take_screenshot(SESSION, f"{SESSION}-01-welcome.png")
            btn = find_primary_button(shot1, y_min=550)
            if btn or shot1.stat().st_size > 50000:
                print(f"InstallAssistant window active! Size: {shot1.stat().st_size} bytes, Button: {btn}", flush=True)
                break
        else:
            print("Warning: Window did not detect primary button within 225s, capturing current state", flush=True)

        # 6. Click Continue on Welcome Screen
        print("\n--- Clicking Continue Button ---", flush=True)
        btn = find_primary_button(shot1, y_min=550)
        cx, cy = btn if btn else (512, 635)
        click_coords(SESSION, "continue", cx, cy)

        # 7. Wait for License Agreement screen
        print("\n--- Waiting for License Agreement Screen ---", flush=True)
        time.sleep(20)
        shot2 = take_screenshot(SESSION, f"{SESSION}-02-license.png")

        btn2 = find_primary_button(shot2, y_min=550)
        if btn2:
            print(f"Found Agree button at {btn2}", flush=True)
            click_coords(SESSION, "agree", btn2[0], btn2[1])
        else:
            print("Clicking Agree at default coords (560, 635)...", flush=True)
            click_coords(SESSION, "agree", 560, 635)

        time.sleep(10)
        shot2b = take_screenshot(SESSION, f"{SESSION}-02b-after-agree.png")

        btn2b = find_primary_button(shot2b, y_min=400)
        if btn2b and btn2b[1] < 600:
            print(f"Detected confirmation sheet button at {btn2b}, clicking...", flush=True)
            click_coords(SESSION, "agree_confirm", btn2b[0], btn2b[1])
            time.sleep(10)

        # 8. Target selection screen
        print("\n--- Target Selection Screen ---", flush=True)
        shot3 = take_screenshot(SESSION, f"{SESSION}-03-target-selection.png")

        print("Clicking target disk 'Macintosh HD' at (512, 400)...", flush=True)
        click_coords(SESSION, "select_target_disk", 512, 400)
        time.sleep(5)

        shot3b = take_screenshot(SESSION, f"{SESSION}-03b-target-selected.png")
        btn3 = find_primary_button(shot3b, y_min=550)
        if btn3:
            print(f"Found Install/Continue button at {btn3}, clicking to start install...", flush=True)
            click_coords(SESSION, "install_continue", btn3[0], btn3[1])
        else:
            print("Clicking default Continue button at (512, 635)...", flush=True)
            click_coords(SESSION, "install_continue", 512, 635)

        # 9. Monitor installation progress
        print("\n--- Monitoring Installation ---", flush=True)
        for check in range(90):
            time.sleep(30)
            shot_prog = take_screenshot(SESSION, f"{SESSION}-progress-{check+1:02d}.png")
            out_log = send_guest_command(SESSION, f"install_log_{check+1}",
                                         "tail -n 30 /var/log/install.log 2>/dev/null || cat /tmp/install.log 2>/dev/null || true",
                                         timeout=15)
            print(f"[Check {check+1}] Install log tail:\n{out_log.strip()}", flush=True)
            if "Installation Successful" in out_log or "Installed" in out_log:
                print("Installation completed!", flush=True)
                break

        shot4 = take_screenshot(SESSION, f"{SESSION}-04-install-completion.png")
        print(f"Final installer screenshot: {shot4}", flush=True)

    finally:
        quit_vm(SESSION, proc)

if __name__ == "__main__":
    sys.exit(main())
