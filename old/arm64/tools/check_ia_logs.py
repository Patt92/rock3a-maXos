with open("/mnt/build/ravynOS/arm64/logs/arm-bigsur-install-run-03-serial.raw", "rb") as f:
    lines = [l.decode("utf-8", errors="replace") for l in f]

for i, l in enumerate(lines):
    if any(k in l for k in ["InstallAssistant", "osinstallersetupd", "WindowServer", "IOMFB", "order", "surface"]):
        if not any(k in l for k in ["mobileactivation", "apsd", "ReportCrash"]):
            print(f"{i:5d}: {l.strip()[:120]}")
