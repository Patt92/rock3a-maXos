from PIL import Image
import numpy as np

im = Image.open("/mnt/build/ravynOS/arm64/logs/arm-bigsur-install-run-03-00-lang-chooser.png")
arr = np.array(im)
print("Shape:", arr.shape, "dtype:", arr.dtype)
print("Min:", arr.min(), "Max:", arr.max(), "Mean:", arr.mean())

# Check a slice through the center
print("Center 10x10 slice:\n", arr[380:390, 508:518, :3])
