from PIL import Image
import numpy as np

im = Image.open("/mnt/build/ravynOS/arm64/logs/arm-bigsur-install-run-03-00-lang-chooser.png")
arr = np.array(im)
bright = np.argwhere(arr[:, :, 0] > 180)
print(f"Total bright pixels: {len(bright)}")
if len(bright) > 0:
    ymin, xmin = bright.min(axis=0)
    ymax, xmax = bright.max(axis=0)
    print(f"Bright region: y from {ymin} to {ymax}, x from {xmin} to {xmax}")

