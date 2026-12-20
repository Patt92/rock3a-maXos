#!/usr/bin/env python3
"""Drive macOS Big Sur 11.6 ARM Recovery installer onto APFS target disk in QEMU with closed-loop hardware mouse.
Run 05:
- Direct Installer UI kickstart at boot (matches verified reference profile 85-by).
- Completely bypasses Language Chooser to avoid bridgeOS/TRBX mobileactivation crashes.
- Keeps display awake for 24h via caffeinate & pmset.
- Closed-loop hardware mouse using PL050 pointing device and dynamic blue button centroid detection.
- Drives Welcome Continue -> License Agree -> Confirmation Sheet Agree -> Target Select ("Macintosh HD") -> Install.
- Extended progress monitor tracking both install.log and host disk blocks allocation.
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
SESSION = "arm-bigsur-install-run-05"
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
        line = json.dumps(req).encode("utf-8") + b"\n"
        self.file.write(line)
        while True:
            resp_line = self.file.readline()
            if not resp_line:
                raise ConnectionError("QMP connection closed unexpectedly")
            resp = json.loads(resp_line.decode("utf-8"))
            if "return" in resp:
                return resp["return"]
            if "error" in resp:
                raise RuntimeError(f"QMP command failed: {resp['error']}")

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

    def close(self):
        try:
            self.sock.close()
        except Exception:
            pass

def cleanup_session_logs(session):
    for f in LOGS.glob(f"{session}*"):
        try:
            if f.is_dir():
                shutil.rmtree(f)
            else:
                f.unlink()
        except Exception:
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

def find_blue_button(img_path, y_range=(600, 660), fallback=None):
    try:
        im = Image.open(img_path).convert("RGB")
        pts = []
        for y in range(max(0, y_range[0]), min(im.height, y_range[1])):
            for x in range(im.width):
                r, g, b = im.getpixel((x, y))
                if b > 180 and r < 70 and b > r + 100:
                    pts.append((x, y))
        if pts and len(pts) > 100:
            cx = int(sum(x for x, y in pts) / len(pts))
            cy = int(sum(y for x, y in pts) / len(pts))
            print(f"[{SESSION}] Dynamic blue button detected at ({cx}, {cy}) (pixel count {len(pts)})", flush=True)
            return (cx, cy)
    except Exception as e:
        print(f"[{SESSION}] Exception in find_blue_button: {e}", flush=True)
    if fallback:
        print(f"[{SESSION}] Using fallback button coordinates {fallback}", flush=True)
    return fallback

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
            proc.wait(timeout=5)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass

def main():
    print(f"=== Starting macOS Big Sur Installation Driver ({SESSION}) ===", flush=True)
    print(f"Target disk: {RAW_DISK} (Current allocated: {RAW_DISK.stat().st_blocks * 512 / (1024*1024):.1f} MB)", flush=True)

    proc = start_vm(SESSION, RAW_DISK, seconds=28800)
    qmp_sock = LOGS / f"{SESSION}.qmp.sock"
    raw_path = LOGS / f"{SESSION}-serial.raw"

    print("Waiting for QMP socket to become available...", flush=True)
    for _ in range(60):
        if qmp_sock.exists():
            break
        time.sleep(0.5)
    assert qmp_sock.exists(), f"QMP socket {qmp_sock} never appeared"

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

        # 4. Kickstart InstallAssistant via recovery-ui LaunchAgent DIRECTLY at boot (matches 85-by)
        print("\n--- Kickstarting InstallAssistant UI directly at boot ---", flush=True)
        send_guest_command(SESSION, "launch_ui", "launchctl kickstart gui/0/org.ravynlab.recovery-ui", timeout=20)
        print("Recovery UI kickstarted!", flush=True)

        take_screenshot(qmp, SESSION, f"{SESSION}-00-kickstarted.png")

        # 5. Wait for InstallAssistant to finish network catalog check and create 800x628 window surface
        print("\n--- Waiting for InstallAssistant 800x628 Welcome Window Surface ---", flush=True)
        print("Note: osinstallersetupd waits for network catalog timeout (~10-15 min on TCG) before creating the window.", flush=True)

        start_wait = time.monotonic()
        poll_count = 0
        surface_created = False
        while time.monotonic() - start_wait < 1800:
            if proc.poll() is not None:
                raise RuntimeError(f"QEMU process died with code {proc.returncode}")
            if raw_path.exists():
                content = raw_path.read_bytes()
                if b"800x628" in content:
                    elapsed = time.monotonic() - start_wait
                    print(f"InstallAssistant 800x628 window surface created after {elapsed:.1f}s!", flush=True)
                    surface_created = True
                    break
            poll_count += 1
            if poll_count % 2 == 0:
                elapsed = time.monotonic() - start_wait
                shot_wait = take_screenshot(qmp, SESSION, f"{SESSION}-boot-wait-{poll_count//2:02d}.png", copy_to_artifacts=((poll_count % 4) == 0))
                print(f"[Wait {elapsed/60.0:.1f}m] Still waiting for 800x628 surface... ({shot_wait.name})", flush=True)
            time.sleep(30)

        if not surface_created:
            raise TimeoutError("InstallAssistant 800x628 surface not created within 1800s")

        print("Waiting 15 seconds for Welcome window to settle on screen...", flush=True)
        time.sleep(15)
        shot1 = take_screenshot(qmp, SESSION, f"{SESSION}-01-welcome.png")

        # 6. Click Continue on Welcome Screen
        print("\n--- Clicking Continue Button on Welcome Screen ---", flush=True)
        continue_coords = find_blue_button(shot1, y_range=(615, 655), fallback=(512, 634))
        click_coords(qmp, raw_path, "welcome_continue", continue_coords[0], continue_coords[1], delay_after=15)
        shot2 = take_screenshot(qmp, SESSION, f"{SESSION}-02-license.png")

        # 7. License Agreement: Click Agree
        print("\n--- License Agreement Screen: Clicking Agree ---", flush=True)
        agree_coords = find_blue_button(shot2, y_range=(615, 655), fallback=(570, 635))
        click_coords(qmp, raw_path, "license_agree", agree_coords[0], agree_coords[1], delay_after=8)
        shot2b = take_screenshot(qmp, SESSION, f"{SESSION}-02b-sheet.png")

        # 8. Confirmation Sheet: Clicking Agree
        print("\n--- Confirmation Sheet: Clicking Agree ---", flush=True)
        sheet_coords = find_blue_button(shot2b, y_range=(410, 455), fallback=(560, 430))
        click_coords(qmp, raw_path, "sheet_agree", sheet_coords[0], sheet_coords[1], delay_after=15)
        shot3 = take_screenshot(qmp, SESSION, f"{SESSION}-03-target-selection.png")

        # 9. Target selection: Click "Macintosh HD" at (512, 380)
        print("\n--- Target Selection: Selecting 'Macintosh HD' (512, 380) ---", flush=True)
        click_coords(qmp, raw_path, "select_target_disk", 512, 380, delay_after=5)
        shot3b = take_screenshot(qmp, SESSION, f"{SESSION}-03b-target-selected.png")

        # 10. Target selection: Click Install button
        print("\n--- Target Selection: Clicking Install ---", flush=True)
        install_coords = find_blue_button(shot3b, y_range=(615, 655), fallback=(570, 635))
        click_coords(qmp, raw_path, "install_continue", install_coords[0], install_coords[1], delay_after=15)
        shot3c = take_screenshot(qmp, SESSION, f"{SESSION}-03c-install-started.png")

        # 11. Monitor installation progress
        print("\n--- Monitoring Installation Progress ---", flush=True)
        last_log_snippet = ""

        # Check every 60 seconds for up to 6 hours (360 checks)
        for check in range(360):
            time.sleep(60)

            # Keep awake ping every 5 minutes
            if check % 5 == 0:
                try:
                    send_guest_command(SESSION, f"keepawake_{check}", "/usr/bin/caffeinate -u -t 600 &", timeout=10)
                except Exception:
                    pass

            shot_prog = take_screenshot(qmp, SESSION, f"{SESSION}-progress-{check+1:03d}.png", copy_to_artifacts=((check % 3) == 0))

            # Query disk allocation growth
            disk_mb = RAW_DISK.stat().st_blocks * 512 / (1024 * 1024)

            try:
                out_log = send_guest_command(SESSION, f"install_log_{check+1}", "tail -n 25 /var/log/install.log 2>/dev/null || cat /tmp/install.log 2>/dev/null || true", timeout=15)
            except Exception as e:
                out_log = f"Log check error: {e}"

            log_snippet = out_log.strip()
            if log_snippet != last_log_snippet:
                print(f"[Check {check+1}/360, {check*1.0:.1f}m, Target Disk: {disk_mb:.1f} MB] Install log tail:\n{log_snippet}", flush=True)
                last_log_snippet = log_snippet
            else:
                print(f"[Check {check+1}/360, {check*1.0:.1f}m, Target Disk: {disk_mb:.1f} MB] Progressing...", flush=True)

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
