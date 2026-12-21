#!/usr/bin/env bash
# Driver-only checks for a local project tree. No Git, Apple files, media writes or sudo.
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
work=$(mktemp -d "${TMPDIR:-/tmp}/rock3a-check.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
for tool in clang clang++ ld.lld llvm-objcopy llvm-nm python3; do
    command -v "$tool" >/dev/null || { echo "Missing $tool" >&2; exit 1; }
done
python3 -I - "$root/tests" <<'PY'
import sys
import unittest
loader = unittest.TestLoader()
patterns = ('rock3a*', 'apple_usb', 'usb_boot', 'platform_fdt', 'kext_layout', 'pack_and_docs',
            'quiesce_policy', 'dwc3_quirks', 'nvme_host_memory', 'nvme_smart_uc', 'pcie2_diag', 'eth_tx',
            'kernel_builds')
suite = unittest.TestSuite()
for pattern in patterns:
    group = loader.discover(sys.argv[1], pattern=f'test_{pattern}.py')
    if not group.countTestCases():
        raise SystemExit(f'No tests for {pattern}')
    suite.addTests(group)
result = unittest.TextTestRunner(verbosity=2).run(suite)
raise SystemExit(not result.wasSuccessful())
PY
for board in rock3a pi5; do
    python3 -I "$root/malum-kext/build_malum_kext.py" --compile-only --synthetic-kpi \
        --board "$board" --build-dir "$work/$board"
done
