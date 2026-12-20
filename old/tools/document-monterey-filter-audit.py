from pathlib import Path
r=Path("/mnt/build/ravynOS")
with (r/"NOTES.md").open("a") as f:f.write("""
Read-only follow-on audit saved logs/monterey-filter-backport-callsite-audit.json and monterey-filter-backport-design.md. Important next-phase constraints: masklen counts operations, storage is a bit string; fast-allow bit1 vs evaluate bit0; reference mask pointers borrowed, so blindly snapshot-copying mutable policy masks could preserve stale allows. Reference callback registration can partially publish first pointer before second duplicate failure; backport must validate/publish transactionally. Preserve legacy proc/task offsets, handle real MIG ID/index mapping and missing native messages explicitly, distinguish NULL-returning Mach traps from status traps, and preserve fork/exec/corpse transfer and correctly formed denied MIG replies. Actual backend not implemented by this audit; modern driver still withheld.
""")
