"""Machine identity in the Apple DeviceTree: serial numbers, model number, product name, ECID.

Apple Silicon Macs have no SMBIOS. iBoot fills these DeviceTree properties from syscfg instead;
appledt.resolve_placeholders() leaves them as zero bytes, which this module overwrites.

  serial-number            IOPlatformSerialNumber, "Serial Number (system)"
  mlb-serial-number        main logic board serial
  model-number+region-info "Model Number" in System Information (e.g. MGN63 + D/A)
  regulatory-model-number  e.g. A2337
  product/product-name     "Model Name" in System Information and About This Mac
  chosen/unique-chip-id    ECID. XNU derives IOPlatformUUID from it (SHA-1 name UUID over
                           ECID and chip-id), so a UUID from another Mac cannot be copied.

The model identifier (VirtualMac2,1) stays: drivers and the kernelcache match on it.
"""
from __future__ import annotations

import argparse
import hashlib
import re
import struct
import uuid

from appledt import DeviceTree

ROOT = "/device-tree"
# DeviceTree property, argument, allowed characters
TEXT_FIELDS = (
    ("serial-number", "serial_number", r"[A-Z0-9]+"),
    ("mlb-serial-number", "mlb_serial_number", r"[A-Z0-9]+"),
    ("model-number", "model_number", r"[A-Z0-9]+"),
    ("region-info", "region_info", r"[A-Z0-9]+(/[A-Z0-9]+)?"),
    ("regulatory-model-number", "regulatory_model_number", r"[A-Z0-9]+"),
)
PRODUCT_NAME_MAX = 63
# Namespace of XNU's platform UUID (IOPlatformExpert, arm64): UUIDv5 over ECID + chip-id.
UUID_NAMESPACE = bytes.fromhex("a6dd4ccbb5e84af5acddb6dc6a0542b8")


def check_text(name: str, value: str, size: int) -> None:
    pattern = dict((arg, pat) for _, arg, pat in TEXT_FIELDS)[name]
    if not re.fullmatch(pattern, value):
        raise ValueError(f"{name}: only A-Z and 0-9{' (region like D/A)' if name == 'region_info' else ''}")
    if len(value) >= size:
        raise ValueError(f"{name}: at most {size - 1} characters")


def parse_ecid(value: str) -> int:
    if not re.fullmatch(r"(0x)?[0-9A-Fa-f]{1,16}", value):
        raise ValueError("ecid: 1 to 16 hexadecimal digits")
    return int(value, 16)


def platform_uuid(ecid: int, chip_id: int = 0) -> str:
    """IOPlatformUUID as XNU computes it. Checked on the board for ecid 0:
    D6758264-70B5-5D98-A6A0-27FCC55613F9."""
    digest = bytearray(hashlib.sha1(UUID_NAMESPACE + struct.pack("<QI", ecid, chip_id)).digest()[:16])
    digest[6] = (digest[6] & 0x0F) | 0x50
    digest[8] = (digest[8] & 0x3F) | 0x80
    return str(uuid.UUID(bytes=bytes(digest))).upper()


def add_arguments(ap: argparse.ArgumentParser) -> None:
    for _, arg, _ in TEXT_FIELDS:
        ap.add_argument(f"--{arg.replace('_', '-')}", default="", help=f"DeviceTree {arg} (empty: zeros)")
    ap.add_argument("--product-name", default="", help="Model Name shown by macOS (empty: board default)")
    ap.add_argument("--ecid", default="", help="hex ECID; changes the Hardware UUID (empty: 0)")


def apply(dt: DeviceTree, args: argparse.Namespace) -> list[str]:
    """Write the requested identity after resolve_placeholders() and the board patch."""
    log = []
    for prop, arg, _ in TEXT_FIELDS:
        value = getattr(args, arg)
        if not value:
            continue
        size = len(dt.get(ROOT, prop))
        check_text(arg, value, size)
        dt.set(ROOT, prop, value.encode("ascii").ljust(size, b"\0"))
        log.append(f"{prop}={value}")
    if args.product_name:
        if not args.product_name.isprintable() or len(args.product_name.encode()) > PRODUCT_NAME_MAX:
            raise ValueError(f"product_name: printable, at most {PRODUCT_NAME_MAX} bytes")
        dt.set(f"{ROOT}/product", "product-name", args.product_name.encode() + b"\0")
        log.append(f"product-name={args.product_name}")
    if args.ecid:
        ecid = parse_ecid(args.ecid)
        chip_id = struct.unpack("<I", dt.get(f"{ROOT}/chosen", "chip-id"))[0]
        dt.set(f"{ROOT}/chosen", "unique-chip-id", struct.pack("<Q", ecid))
        log.append(f"unique-chip-id={ecid:#x} (Hardware UUID {platform_uuid(ecid, chip_id)})")
    return log
