"""authorized_keys content for the image builders: OpenSSH public keys only.

Each line is `[options] keytype base64 [comment]` as in sshd(8) AUTHORIZED_KEYS FILE FORMAT, so
restrictions such as `from="192.168.0.0/16",restrict,pty` are kept. Private key material is refused.
"""
from __future__ import annotations

import re

MAX_BYTES = 16384
MAX_KEYS = 16
_KEY = r'(?:ssh-(?:ed25519|rsa|dss)|ecdsa-sha2-nistp(?:256|384|521)|sk-(?:ssh-ed25519|ecdsa-sha2-nistp256)@openssh\.com)'
# options: unquoted characters or "quoted strings" (which may hold commas and spaces), then the key
_LINE = re.compile(r'(?:(?:[^\s"]|"[^"]*")+\s+)?' + _KEY + r'\s+[A-Za-z0-9+/]+={0,2}(?:\s+.*)?')


def authorized_keys(text: str) -> str:
    """The key lines of `text` (comments and blank lines dropped), or ValueError."""
    if len(text.encode()) > MAX_BYTES:
        raise ValueError('authorized_keys file too large')
    if '\0' in text or 'PRIVATE KEY' in text:
        raise ValueError('this looks like a private key; give the public key (.pub) or an authorized_keys file')
    lines = [line.strip() for line in text.splitlines() if line.strip() and not line.lstrip().startswith('#')]
    if not 1 <= len(lines) <= MAX_KEYS:
        raise ValueError(f'expected 1 to {MAX_KEYS} OpenSSH public keys')
    for number, line in enumerate(lines, 1):
        if not line.isprintable() or not _LINE.fullmatch(line):
            raise ValueError(f'line {number} is not an OpenSSH public key (optionally with options)')
    return '\n'.join(lines)
