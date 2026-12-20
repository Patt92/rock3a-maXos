with open("/mnt/build/ravynOS/arm64/logs/arm-bigsur-install-run-03-serial.raw", "rb") as f:
    for line in f:
        l = line.decode("utf-8", errors="replace")
        if "RAVYN-IOMFB" in l and any(k in l for k in ["ticket", "presented", "clear"]):
            print(l.strip()[:100])
