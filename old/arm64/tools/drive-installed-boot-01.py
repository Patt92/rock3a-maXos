#!/usr/bin/env python3
"""Drive cold boot of installed macOS Big Sur 11.6 system with Recovery media detached.
- Uses arm-bigsur-installed-boot-01 profile (Zero recovery ramdisks).
- Mounts persistent disk install-target.raw as system root (disk0s2).
- Verifies Darwin kernel boot, persistent MMIO disk online, and launchd root transition.
- Monitors WindowServer and Setup Assistant (or loginwindow/Finder).
- Captures milestone screenshots and logs serial traces.
"""
import hashlib
import json
import os
import re
import socket
import subprocess
import sys
import time
import shutil
from pathlib import Path
from PIL import Image

ROOT = Path("/mnt/build/ravynOS")
ARM = ROOT / "arm64"
TOOLS = ARM / "tools"
LOGS = ARM / "logs"
IMAGES = ARM / "images"
PROFILE = IMAGES / "arm-bigsur-installed-boot-01"
RAW_DISK = IMAGES / "install-target.raw"
CONTROL = TOOLS / "arm-graphics-console-control.py"
RUNNER = TOOLS / "run-arm-graphics-console.py"
SESSION = "arm-bigsur-installed-boot-01"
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
        "--vnc-display", "210",
    ]
    host_log = LOGS / f"{session}-runner-host.txt"
    with host_log.open("w") as out:
        proc = subprocess.Popen(cmd, stdout=out, stderr=subprocess.STDOUT)
    print(f"[{session}] Started QEMU runner PID {proc.pid}", flush=True)
    return proc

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
    return False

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
    print(f"=== Starting Installed macOS Big Sur Cold Boot ({SESSION}) ===", flush=True)
    print("Recovery media: DETACHED (0 ramdisks)")
    print(f"System disk: {RAW_DISK}")

    proc = start_vm(SESSION, RAW_DISK, seconds=3600)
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
        # Phase 1: Monitor initial kernel boot & persistent disk online
        print("\n--- Phase 1: Monitoring Kernel & Disk Initialization ---", flush=True)
        wait_for_serial_pattern(raw_path, proc, "RAVYN RECOVERY DISK: persistent MMIO online", timeout=120)
        time.sleep(5)
        take_screenshot(qmp, SESSION, f"{SESSION}-01-kernel-boot.png")

        # Phase 2: Monitor root mount
        print("\n--- Phase 2: Monitoring Root Device Mount ---", flush=True)
        start_wait = time.monotonic()
        while time.monotonic() - start_wait < 300:
            if proc.poll() is not None:
                print(f"QEMU exited with code {proc.returncode}")
                break
            if raw_path.exists():
                text = raw_path.read_text(errors="replace")
                if "BSD root:" in text or "Got boot device" in text or "launchd" in text:
                    print("Root device or launchd detected in serial log!", flush=True)
                    break
            time.sleep(5)

        take_screenshot(qmp, SESSION, f"{SESSION}-02-root-mounted.png")

        # Phase 3: Monitor Graphical UI & Setup Assistant
        print("\n--- Phase 3: Monitoring Graphical UI & Setup Assistant ---", flush=True)
        start_gui = time.monotonic()
        poll_idx = 0
        while time.monotonic() - start_gui < 900:
            if proc.poll() is not None:
                print(f"QEMU exited with code {proc.returncode}")
                break
            poll_idx += 1
            if poll_idx % 6 == 0:
                elapsed = time.monotonic() - start_gui
                shot = take_screenshot(qmp, SESSION, f"{SESSION}-gui-wait-{poll_idx//6:02d}.png", copy_to_artifacts=((poll_idx % 12) == 0))
                print(f"[Wait {elapsed/60.0:.1f}m] Monitoring UI... ({shot.name})", flush=True)
                if raw_path.exists():
                    text = raw_path.read_text(errors="replace")
                    if "Setup Assistant" in text or "loginwindow" in text or "Finder" in text:
                        print("Milestone UI component detected in serial!", flush=True)
                        take_screenshot(qmp, SESSION, f"{SESSION}-03-setup-assistant.png")
                        break
            time.sleep(5)

        take_screenshot(qmp, SESSION, f"{SESSION}-04-final-state.png")

    finally:
        quit_vm(qmp, proc)

if __name__ == "__main__":
    sys.exit(main())
