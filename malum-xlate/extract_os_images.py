#!/usr/bin/env python3
"""Decrypt the 26B131 OS, SystemOS and AppOS images into build/macos27-rootfs for
build_nvme_image.py. macOS only: it uses /usr/bin/aea (the same path malum-install uses), so no
pip packages are needed. The IPSW is verified against the pinned size, SHA-256 and BuildManifest;
each decrypted image is checked against its pinned SHA-256 (AppOS against the manifest SHA-384).

Usage: extract_os_images.py [--ipsw PATH] [--out DIR] [--cache DIR]
Without --ipsw the IPSW is downloaded into DIR/ipsw (resumable) and verified.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import install_media as media  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Decrypt the 26B131 macOS images for build_nvme_image.py")
    ap.add_argument("--ipsw", type=Path, help="local UniversalMac_27.2.1_26B131_Restore.ipsw")
    ap.add_argument("--out", type=Path, default=Path("build/macos27-rootfs"), help="decrypted images")
    ap.add_argument("--cache", type=Path, default=Path("build/install"), help="download cache")
    ap.add_argument("--build", choices=sorted(media.RELEASES), default=None,
                    help="release to download without --ipsw (default: 26B131)")
    args = ap.parse_args(argv)

    if sys.platform != "darwin" or not Path("/usr/bin/aea").exists():
        sys.exit("extract_os_images.py needs macOS with /usr/bin/aea (use malum-install on a Mac)")
    if args.ipsw:
        release = media.release_for_ipsw(args.ipsw)
        ipsw = media.check_ipsw(args.ipsw, release)
    else:
        release = media.RELEASES[args.build or media.BUILD]
        ipsw = media.download_ipsw(args.cache, release)
    print(f"[IPSW] {ipsw} ({ipsw.stat().st_size:,} B, macOS {release['version']}, SHA-256 verified)", flush=True)
    for name, digest in media.extract_images(ipsw, args.out, release).items():
        print(f"[IMAGE] {args.out / name} {digest}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
