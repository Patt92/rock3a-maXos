from PIL import Image
import glob
import os

for p in sorted(glob.glob("/mnt/build/ravynOS/arm64/logs/arm-bigsur-install-run-03-progress-*.png")):
    if os.path.getsize(p) < 10000:
        continue
    im = Image.open(p)
    # Check menu bar area (x=60..200, y=5..20)
    # Just check if pixel at (100, 10) is bright
    px = im.getpixel((100, 10))
    # Also check center
    ctr = im.getpixel((512, 384))
    print(f"{os.path.basename(p):45s} px(100,10)={px} ctr={ctr}")
