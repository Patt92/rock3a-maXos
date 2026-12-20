from PIL import Image
import subprocess

im = Image.open("/mnt/build/ravynOS/arm64/logs/arm-bigsur-install-run-03-progress-10.png")
# crop menu bar: y: 0..30, x: 0..400
bar = im.crop((0, 0, 400, 30))
bar.save("/tmp/bar.png")
res = subprocess.run(["tesseract", "/tmp/bar.png", "stdout", "--psm", "7"], capture_output=True, text=True)
print("Menu bar text:", res.stdout.strip())
