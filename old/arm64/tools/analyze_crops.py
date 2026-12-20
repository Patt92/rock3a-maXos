from PIL import Image
import numpy as np
import glob
import os

for name in ["arm-bigsur-install-run-03-00-lang-chooser.png", "arm-bigsur-install-run-03-01-welcome.png", "arm-bigsur-install-run-03-02-license.png", "arm-bigsur-install-run-03-03c-install-started.png", "arm-bigsur-install-run-03-progress-10.png"]:
    p = os.path.join("/mnt/build/ravynOS/arm64/logs", name)
    im = Image.open(p).convert("RGB")
    arr = np.array(im)
    # Check distinct colors and find bounding box of non-background
    bg = arr[0, 0]
    diff = np.sum(np.abs(arr.astype(int) - bg.astype(int)), axis=2)
    non_bg_coords = np.argwhere(diff > 20)
    if len(non_bg_coords) > 0:
        ymin, xmin = non_bg_coords.min(axis=0)
        ymax, xmax = non_bg_coords.max(axis=0)
        print(f"{name}: window/content bbox: ({xmin}, {ymin}) to ({xmax}, {ymax}), distinct_colors={len(np.unique(arr.reshape(-1, 3), axis=0))}")
    else:
        print(f"{name}: blank/uniform screen")
