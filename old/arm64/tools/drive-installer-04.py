#!/usr/bin/env python3
"""Drive macOS Big Sur 11.6 ARM Recovery installer onto APFS target disk in QEMU with closed-loop hardware mouse.
Run 04:
- Fixes bash background syntax for caffeinate & pmset.
- Keeps display awake for 24h.
- Clicks Language Chooser arrow at (880, 654).
- Waits for Springboard and InstallAssistant to launch.
- Waits deterministically for the 800x628 Welcome IOSurface creation.
- Drives Welcome Continue -> License Agree -> Confirmation Sheet Agree -> Target Selection -> Install.
- Periodically saves milestone screenshots to arm64/logs and Windows artifacts.
"""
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
SESSION = "arm-bigsur-install-run-04"
WINDOWS_ARTIFACTS = Path("/mnt/c/Users/Whoever/.gemini/antigravity/brain/13af5d95-bcba-4773-b38b-4416877ba545")

assert PROFILE.exists(), f"Profile {PROFILE} does not exist"
assert RAW_DISK.exists(), f"Raw disk {RAW_DISK} does not exist"

class QMPClient:
    def __init__(self, sock_path):
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.settimeout(15)
        self.sock.connect(str(sock_path))
        self.file = self.sock.makefile("rwb", buffering=0)
        self.file.readline()
        self.execute("qmp_capabilities")

    def execute(self, cmd, args=None):
        req = {"execute": cmd}
        if args:
            req["arguments"] = args
        self.file.write(json.dumps(req).encode() + b"\n")
        while True:
            line = self.file.readline()
            if not line:
                raise RuntimeError("QMP socket closed")
            res = json.loads(line)
            if "error" in res:
                raise RuntimeError(res)
            if "return" in res:
                return res["return"]

    def screendump(self, ppm_path, png_path=None):
        if ppm_path.exists():
            ppm_path.unlink()
        self.execute("screendump", {"filename": str(ppm_path)})
        im = Image.open(ppm_path)
        if png_path:
            im.save(png_path)
        return im

    def send_rel(self, dx, dy):
        events = []
        if dx != 0:
            events.append({"type": "rel", "data": {"axis": "x", "value": int(dx)}})
        if dy != 0:
            events.append({"type": "rel", "data": {"axis": "y", "value": int(dy)}})
        if events:
            self.execute("input-send-event", {"events": events})

    def click(self, button="left", delay=0.5):
        self.execute("input-send-event", {"events": [{"type": "btn", "data": {"button": button, "down": True}}]})
        time.sleep(delay)
        self.execute("input-send-event", {"events": [{"type": "btn", "data": {"button": button, "down": False}}]})

    def quit(self):
        try:
            self.execute("quit")
        except Exception:
            pass
        self.sock.close()

def cleanup_session_logs(session):
    for ext in (".qmp.sock", ".uart.sock", "-serial.raw", "-host.txt", ".json", "-live.json", "-control.jsonl"):
        p = LOGS / (session + ext)
        if p.exists():
            try:
                p.unlink()
            except OSError:
                pass

def start_vm(session, disk_path, seconds=28800):
    cleanup_session_logs(session)
    cmd = [
        "python3", str(RUNNER),
        "--name", session,
        "--profile", str(PROFILE),
        "--disk", str(disk_path),
        "--seconds", str(seconds),
        "--vnc-display", "208",
    ]
    host_log = LOGS / f"{session}-runner-host.txt"
    with host_log.open("w") as out:
        proc = subprocess.Popen(cmd, stdout=out, stderr=subprocess.STDOUT)
    print(f"[{session}] Started QEMU runner PID {proc.pid}", flush=True)
    return proc

def send_guest_command(session, label, command, timeout=30):
    marker = f"RVN_INST_{label}_DONE"
    cmd_file = LOGS / f"{session}-{label}-cmd.txt"
    cmd = command.strip()
    if cmd.endswith("&"):
        line = f"{cmd} echo {marker}\n"
    else:
        line = f"{cmd}; echo {marker}\n"
    cmd_file.write_text(line)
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

def take_screenshot(qmp, session, filename, copy_to_artifacts=True):
    png_path = LOGS / filename
    ppm_path = png_path.with_suffix(".ppm")
    qmp.screendump(ppm_path, png_path)
    print(f"[{session}] Captured screenshot: {png_path} ({png_path.stat().st_size} bytes)", flush=True)
    if copy_to_artifacts and WINDOWS_ARTIFACTS.exists():
        try:
            art_dest = WINDOWS_ARTIFACTS / filename
            shutil.copyfile(png_path, art_dest)
            print(f"[{session}] Copied to artifacts: {art_dest}", flush=True)
        except Exception as exc:
            print(f"[{session}] Warning copying to artifacts: {exc}", flush=True)
    return png_path

def wait_for_serial_pattern(raw_path, proc, pattern, timeout=600):
    start = time.monotonic()
    regex = re.compile(pattern.encode("utf-8", errors="replace"))
    print(f"Waiting up to {timeout}s for serial pattern '{pattern}'...", flush=True)
    last_size = 0
    while time.monotonic() - start < timeout:
        if proc.poll() is not None:
            raise RuntimeError(f"QEMU process died with code {proc.returncode} while waiting for {pattern}")
        if raw_path.exists():
            size = raw_path.stat().st_size
            if size > last_size:
                with raw_path.open("rb") as f:
                    f.seek(max(0, last_size - 512))
                    chunk = f.read()
                    if regex.search(chunk):
                        elapsed = time.monotonic() - start
                        print(f"Pattern '{pattern}' found after {elapsed:.1f}s!", flush=True)
                        return True
                last_size = size
        time.sleep(2)
    raise TimeoutError(f"Pattern '{pattern}' not seen within {timeout}s")

def move_mouse_to(qmp, raw_path, target_x, target_y, tolerance=15, max_steps=20):
    pattern = re.compile(rb"IOHIDSystem: posting NX type=5 location=(-?\d+),(-?\d+)")
    content = raw_path.read_bytes() if raw_path.exists() else b""
    matches = list(pattern.finditer(content))
    if matches:
        current = tuple(int(v) for v in matches[-1].groups())
    else:
        print(f"[{SESSION}] No previous pointer location found; clamping to (0,0)...", flush=True)
        qmp.send_rel(-2000, -2000)
        time.sleep(0.5)
        current = (0, 0)

    print(f"[{SESSION}] Moving pointer from {current} to ({target_x}, {target_y})...", flush=True)

    for step in range(max_steps):
        dx = target_x - current[0]
        dy = target_y - current[1]
        if abs(dx) <= tolerance and abs(dy) <= tolerance:
            print(f"[{SESSION}] Reached target ({target_x}, {target_y}) at {current} on step {step+1}", flush=True)
            return current

        mag = max(abs(dx), abs(dy))
        gain = 1.85 if mag > 160 else 3.4 if mag > 50 else 4.5 if mag > 16 else 2.8
        move_x = max(-100, min(100, round(dx / gain)))
        move_y = max(-100, min(100, round(dy / gain)))

        prev_len = raw_path.stat().st_size
        qmp.send_rel(move_x, move_y)

        ack = False
        for _ in range(30):
            time.sleep(0.1)
            if raw_path.stat().st_size > prev_len:
                new_bytes = raw_path.read_bytes()[prev_len:]
                m = pattern.findall(new_bytes)
                if m:
                    current = tuple(int(v) for v in m[-1])
                    ack = True
                    break
        if not ack:
            print(f"[{SESSION}] Step {step+1}: no NX event seen in serial raw for move ({move_x}, {move_y})", flush=True)
            current = (current[0] + move_x, current[1] + move_y)

    print(f"[{SESSION}] Pointer finished at {current} (target was {target_x}, {target_y})", flush=True)
    return current

def click_coords(qmp, raw_path, label, x, y, delay_after=5):
    print(f"\n[{SESSION}] Clicking {label} at target ({x}, {y})...", flush=True)
    pos = move_mouse_to(qmp, raw_path, x, y)
    time.sleep(0.3)
    qmp.click("left", delay=0.5)
    print(f"[{SESSION}] Physical hardware click sent at {pos}", flush=True)
    if delay_after > 0:
        time.sleep(delay_after)

def quit_vm(qmp, proc):
    print("\n--- Shutting down QEMU ---", flush=True)
    if qmp:
        try:
            qmp.quit()
        except Exception:
            pass
    if proc and proc.poll() is None:
        try:
            proc.terminate()
            proc.wait(timeout=15)
        except Exception:
            proc.kill()
    print("QEMU shutdown complete.", flush=True)

def main():
    proc = start_vm(SESSION, RAW_DISK, seconds=28800)
    qmp_sock = LOGS / f"{SESSION}.qmp.sock"
    raw_path = LOGS / f"{SESSION}-serial.raw"

    print("Waiting for QMP socket...", flush=True)
    for _ in range(60):
        if qmp_sock.exists():
            break
        time.sleep(1)
    assert qmp_sock.exists(), "QMP socket not found"

    qmp = QMPClient(qmp_sock)
    print("QMP connected successfully.", flush=True)

    try:
        # 1. Wait for guest to boot to root shell
        print("\n--- Waiting for Recovery root shell prompt ---", flush=True)
        wait_for_serial_pattern(raw_path, proc, "RAVYN-RECOVERY>", timeout=600)
        print("Root prompt reached!", flush=True)

        # 2. Prevent display sleep (24h) and configure power management
        print("\n--- Disabling display and system sleep ---", flush=True)
        send_guest_command(SESSION, "caffeinate", "/usr/bin/caffeinate -d -u -t 86400 &", timeout=15)
        send_guest_command(SESSION, "pmset", "/usr/bin/pmset -a displaysleep 0 disksleep 0 sleep 0", timeout=15)

        # 3. Check diskutil
        print("\n--- Checking disk partitions ---", flush=True)
        out_diskutil = send_guest_command(SESSION, "diskutil_list", "diskutil list", timeout=30)
        print(f"diskutil list:\n{out_diskutil}", flush=True)

        # 4. Wait for Aqua and Language Chooser UI
        print("\n--- Waiting for Language Chooser UI ---", flush=True)
        wait_for_serial_pattern(raw_path, proc, "hide progress UI called", timeout=480)
        wait_for_serial_pattern(raw_path, proc, "No primary language hint found", timeout=120)

        print("Waiting 15 seconds for Language Chooser window to settle...", flush=True)
        time.sleep(15)
        shot0 = take_screenshot(qmp, SESSION, f"{SESSION}-00-lang-chooser.png")

        # 5. Dismiss Language Chooser (Click right arrow button at 880, 654)
        print("\n--- Dismissing Language Chooser (Clicking forward arrow at 880, 654) ---", flush=True)
        click_coords(qmp, raw_path, "lang_chooser_arrow", 880, 654, delay_after=8)
        shot0b = take_screenshot(qmp, SESSION, f"{SESSION}-00b-after-lang-arrow.png")

        # 6. Kickstart InstallAssistant via recovery-ui LaunchAgent
        print("\n--- Kickstarting InstallAssistant UI ---", flush=True)
        send_guest_command(SESSION, "launch_ui", "launchctl kickstart gui/0/org.ravynlab.recovery-ui", timeout=20)

        # 7. Wait for InstallAssistant to spawn
        print("\n--- Waiting for InstallAssistant to initialize ---", flush=True)
        wait_for_serial_pattern(raw_path, proc, "InstallAssistant build: 532", timeout=1200)
        print("InstallAssistant spawned successfully!", flush=True)

        # 7. Wait for InstallAssistant to finish network catalog check and create 800x628 window surface
        print("\n--- Waiting for InstallAssistant 800x628 Welcome Window Surface ---", flush=True)
        print("Note: osinstallersetupd will wait for network catalog timeout (~15-16 min on TCG) before creating the window.", flush=True)
        wait_for_serial_pattern(raw_path, proc, "800x628", timeout=1800)
        print("InstallAssistant 800x628 window surface created!", flush=True)

        print("Waiting 15 seconds for Welcome window to settle on screen...", flush=True)
        time.sleep(15)
        shot1 = take_screenshot(qmp, SESSION, f"{SESSION}-01-welcome.png")

        # 8. Click Continue on Welcome Screen (512, 635)
        print("\n--- Clicking Continue Button on Welcome Screen (512, 635) ---", flush=True)
        click_coords(qmp, raw_path, "welcome_continue", 512, 635, delay_after=15)
        shot2 = take_screenshot(qmp, SESSION, f"{SESSION}-02-license.png")

        # 9. License Agreement: Click Agree at (570, 635)
        print("\n--- License Agreement Screen: Clicking Agree (570, 635) ---", flush=True)
        click_coords(qmp, raw_path, "license_agree", 570, 635, delay_after=8)
        shot2b = take_screenshot(qmp, SESSION, f"{SESSION}-02b-sheet.png")

        # 10. Confirmation Sheet: Clicking Agree at (560, 430)
        print("\n--- Confirmation Sheet: Clicking Agree (560, 430) ---", flush=True)
        click_coords(qmp, raw_path, "sheet_agree", 560, 430, delay_after=15)
        shot3 = take_screenshot(qmp, SESSION, f"{SESSION}-03-target-selection.png")

        # 11. Target selection: Click "Macintosh HD" at (512, 380)
        print("\n--- Target Selection: Selecting 'Macintosh HD' (512, 380) ---", flush=True)
        click_coords(qmp, raw_path, "select_target_disk", 512, 380, delay_after=5)
        shot3b = take_screenshot(qmp, SESSION, f"{SESSION}-03b-target-selected.png")

        # 12. Target selection: Click Install button at (570, 635)
        print("\n--- Target Selection: Clicking Install (570, 635) ---", flush=True)
        click_coords(qmp, raw_path, "install_continue", 570, 635, delay_after=15)
        shot3c = take_screenshot(qmp, SESSION, f"{SESSION}-03c-install-started.png")

        # 13. Monitor installation progress
        print("\n--- Monitoring Installation Progress ---", flush=True)
        last_log_snippet = ""

        # Check every 60 seconds for up to 4 hours (240 checks)
        for check in range(360):
            time.sleep(60)

            # Keep awake ping
            if check % 5 == 0:
                try:
                    send_guest_command(SESSION, f"keepawake_{check}", "/usr/bin/caffeinate -u -t 600 &", timeout=10)
                except Exception:
                    pass

            shot_prog = take_screenshot(qmp, SESSION, f"{SESSION}-progress-{check+1:03d}.png", copy_to_artifacts=((check % 2) == 0))

            try:
                out_log = send_guest_command(SESSION, f"install_log_{check+1}", "tail -n 25 /var/log/install.log 2>/dev/null || cat /tmp/install.log 2>/dev/null || true", timeout=15)
            except Exception as e:
                out_log = f"Log check error: {e}"

            log_snippet = out_log.strip()
            if log_snippet != last_log_snippet:
                print(f"[Check {check+1}/240, {check*1.0:.1f}m] Install log tail:\n{log_snippet}", flush=True)
                last_log_snippet = log_snippet
            else:
                print(f"[Check {check+1}/240, {check*1.0:.1f}m] Progressing...", flush=True)

            # Check if install is complete
            if any(term in out_log for term in ["Installation Successful", "Target is now bootable", "OSInstallComplete", "Install phase 1 complete"]):
                print("\n*** INSTALLATION COMPLETED SUCCESSFULLY! ***", flush=True)
                break

        time.sleep(5)
        send_guest_command(SESSION, "sync", "sync; sync", timeout=15)
        shot4 = take_screenshot(qmp, SESSION, f"{SESSION}-04-install-completion.png")
        print(f"Final installer screenshot: {shot4}", flush=True)

    finally:
        quit_vm(qmp, proc)

if __name__ == "__main__":
    sys.exit(main())
