from PIL import Image
import numpy as np

im = Image.open("/mnt/build/ravynOS/arm64/logs/arm-bigsur-install-run-03-00-lang-chooser.png")
arr = np.array(im)
# mask out the common background values
mask = ~((arr[:, :, 0] >= 20) & (arr[:, :, 0] <= 30))
coords = np.argwhere(mask)
print("Non-bg pixels count:", len(coords))
if len(coords) > 0:
    ymin, xmin = coords.min(axis=0)
    ymax, xmax = coords.max(axis=0)
    print(f"Non-bg region: y: {ymin}..{ymax}, x: {xmin}..{xmax}")
    vals = arr[coords[:, 0], coords[:, 1]]
    print("Unique non-bg values (first 10):", np.unique(vals, axis=0)[:10])

