"""Load locally compiled test probes without embedding Mach-O binaries in scripts."""
import base64
import hashlib
from pathlib import Path


def append_local_probe_commands(commands, local_filename, expected_sha256, remote_b64, remote_dest, source_hint):
    repo_root = Path(__file__).resolve().parent.parent
    candidates = [
        repo_root / "build" / local_filename,
        Path(r"C:\Users\Whoever\Documents\ravynOS\build") / local_filename,
    ]
    probe_path = next((p for p in candidates if p.is_file()), None)
    if probe_path is None:
        raise FileNotFoundError(
            f"Missing local probe binary {local_filename!r}; compile from {source_hint} into build/{local_filename}"
        )
    probe_data = probe_path.read_bytes()
    actual_sha = hashlib.sha256(probe_data).hexdigest()
    if actual_sha != expected_sha256:
        raise ValueError(
            f"Unexpected SHA-256 for {probe_path}: got {actual_sha}, expected {expected_sha256}"
        )
    probe_b64 = base64.b64encode(probe_data).decode("ascii")
    commands.append(f": > {remote_b64}")
    for i in range(0, len(probe_b64), 350):
        commands.append(f"printf '%s' '{probe_b64[i:i+350]}' >> {remote_b64}")
    commands.extend([
        f"base64 -D {remote_b64} > {remote_dest}",
        f"chmod 755 {remote_dest}",
        f"shasum -a 256 {remote_dest}",
    ])
