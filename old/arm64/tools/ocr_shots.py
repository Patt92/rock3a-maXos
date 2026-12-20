import glob
import subprocess
import os

shots = [
    "arm-bigsur-install-run-03-00-lang-chooser.png",
    "arm-bigsur-install-run-03-00b-after-lang-arrow.png",
    "arm-bigsur-install-run-03-01-welcome.png",
    "arm-bigsur-install-run-03-02-license.png",
    "arm-bigsur-install-run-03-02b-sheet.png",
    "arm-bigsur-install-run-03-03-target-selection.png",
    "arm-bigsur-install-run-03-03b-target-selected.png",
    "arm-bigsur-install-run-03-03c-install-started.png",
    "arm-bigsur-install-run-03-progress-05.png",
    "arm-bigsur-install-run-03-progress-10.png",
    "arm-bigsur-install-run-03-progress-15.png",
    "arm-bigsur-install-run-03-progress-25.png",
    "arm-bigsur-install-run-03-progress-50.png",
    "arm-bigsur-install-run-03-04-install-completion.png"
]

for name in shots:
    p = os.path.join("/mnt/build/ravynOS/arm64/logs", name)
    if not os.path.exists(p):
        continue
    res = subprocess.run(["tesseract", p, "stdout", "--psm", "6"], capture_output=True, text=True)
    text = " ".join(res.stdout.split())
    print(f"=== {name} ===")
    print(text[:200] if text else "<NO TEXT FOUND>")
