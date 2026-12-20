from PIL import Image
import glob
import os

images_to_check = [
    "arm-bigsur-install-run-03-00-lang-chooser.png",
    "arm-bigsur-install-run-03-00b-after-lang-arrow.png",
    "arm-bigsur-install-run-03-01-welcome.png",
    "arm-bigsur-install-run-03-02-license.png",
    "arm-bigsur-install-run-03-03b-target-selected.png",
    "arm-bigsur-install-run-03-03c-install-started.png",
    "arm-bigsur-install-run-03-progress-05.png",
    "arm-bigsur-install-run-03-progress-10.png",
    "arm-bigsur-install-run-03-progress-20.png",
    "arm-bigsur-install-run-03-progress-50.png",
]

for name in images_to_check:
    path = os.path.join("/mnt/build/ravynOS/arm64/logs", name)
    if not os.path.exists(path):
        continue
    im = Image.open(path)
    # Sample a few key regions: center, button regions
    center = im.getpixel((512, 384))
    btn_welcome = im.getpixel((512, 635))
    corner = im.getpixel((10, 10))
    print(f"{name:50s} size={im.size} center={center} btn_welcome={btn_welcome} corner={corner}")
